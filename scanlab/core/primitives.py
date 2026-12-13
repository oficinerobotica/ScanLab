# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Planes, cylinders, spheres and cones fitted to scanned points.

A painted region of a scan holds the shape asked for, plus whatever else
the brush touched: an edge, a bit of the next face, noise. So the fit has
two stages:

1. **RANSAC** finds the shape most points agree with: it builds many
   candidate shapes from a few points each (three for a plane, four for a
   sphere, two or three points with their normals for a cylinder or a
   cone) and keeps the one with most points within ``tolerance``.
2. **Least squares** then refines that shape on its inliers only
   (Levenberg-Marquardt on the true distances), and the inliers are
   counted again on the refined shape.

The normals the candidates need are estimated from the points themselves
(the direction of least spread of each point's neighbours), so meshes and
point clouds are fitted the same way.

Every fit is deterministic: the same points give the same shape, which
keeps recomputing a document stable.

Conventions, in the coordinates of the points:

* plane: ``point`` on the plane (the inliers' centre), ``axis`` its normal;
* sphere: ``point`` the centre, ``radius``;
* cylinder: ``point`` on the axis, at the middle of the inliers, ``axis``
  its direction, ``radius``;
* cone: ``point`` the apex, ``axis`` pointing from the apex into the cone,
  ``angle`` the half angle in radians.

``span`` is where the inliers lie along the axis, measured from
``point``: the height of a cylinder or a cone. For a plane, ``extent``
gives the inliers' rectangle in the plane (along ``u`` and ``axis × u``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

from scanlab.core.fitting import FitError
from scanlab.core.geometry import unit

Vector = npt.NDArray[np.float64]
Points = npt.NDArray[np.float64]

PLANE, CYLINDER, SPHERE, CONE = "plane", "cylinder", "sphere", "cone"
KINDS = (PLANE, CYLINDER, SPHERE, CONE)
#: Points a candidate is built from, and the fewest points a fit accepts.
SAMPLE_SIZE = {PLANE: 3, SPHERE: 4, CYLINDER: 2, CONE: 3}
MINIMUM_POINTS = {PLANE: 3, SPHERE: 4, CYLINDER: 8, CONE: 10}

#: Points candidates are built from (with estimated normals).
HYPOTHESIS_POINTS = 2000
#: Points candidates are scored on.
SCORING_POINTS = 20_000
#: Points the least-squares refinement uses.
REFINE_POINTS = 30_000
#: Neighbours used to estimate a normal.
NORMAL_NEIGHBOURS = 12
#: RANSAC stops when this sure that no better candidate is left.
CONFIDENCE = 0.999
MAX_ITERATIONS = 1000
#: Cones narrower or wider than this (half angle) are rejected as
#: candidates: they are a cylinder or a plane.
CONE_ANGLE_RANGE = (np.radians(0.5), np.radians(89.0))
#: Largest radius of a candidate, as a multiple of the region's size: a
#: larger cylinder or sphere is a flat face.
RADIUS_LIMIT = 50.0


@dataclass(frozen=True)
class Primitive:
    """A fitted shape and how well it fits (see the module docstring)."""

    kind: str
    point: Vector
    axis: Vector
    radius: float = 0.0
    angle: float = 0.0
    span: tuple[float, float] = (0.0, 0.0)
    u: Vector = field(default_factory=lambda: np.zeros(3))
    extent: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    rms: float = 0.0  #: root mean square distance of the inliers
    inliers: int = 0
    total: int = 0

    @property
    def inlier_ratio(self) -> float:
        """Share of the points on the shape (0..1)."""
        return self.inliers / self.total if self.total else 0.0

    @property
    def diameter(self) -> float:
        """Twice the radius (cylinder, sphere)."""
        return 2.0 * self.radius

    def distances(self, points: npt.ArrayLike) -> Vector:
        """Distance of each point from the shape's surface."""
        return np.abs(signed_distances(self.kind, self._params(), points))

    def _params(self) -> tuple[Vector, Vector, float, float]:
        return self.point, self.axis, self.radius, self.angle


# ------------------------------------------------------------ distances
def signed_distances(
    kind: str,
    params: tuple[Vector, Vector, float, float],
    points: npt.ArrayLike,
) -> Vector:
    """Signed distance of ``points`` from a shape (outside positive)."""
    point, axis, radius, angle = params
    q = np.asarray(points, dtype=np.float64) - point
    if kind == PLANE:
        return q @ axis
    if kind == SPHERE:
        return np.linalg.norm(q, axis=1) - radius
    h = q @ axis
    rho = np.linalg.norm(q - np.outer(h, axis), axis=1)
    if kind == CYLINDER:
        return rho - radius
    if kind == CONE:
        return rho * np.cos(angle) - h * np.sin(angle)
    raise FitError(f"unknown shape: {kind!r}")


# --------------------------------------------------------------- public
def fit(
    kind: str,
    points: npt.ArrayLike,
    tolerance: float,
    seed: int = 0,
) -> Primitive:
    """The ``kind`` most ``points`` agree with, within ``tolerance``."""
    if kind not in KINDS:
        raise FitError(f"unknown shape: {kind!r}")
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    p = p[np.all(np.isfinite(p), axis=1)]
    if len(p) < MINIMUM_POINTS[kind]:
        raise FitError(f"at least {MINIMUM_POINTS[kind]} points are needed")
    if not tolerance > 0.0:
        raise FitError("the tolerance must be more than zero")
    size = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))
    if size == 0.0:
        raise FitError("the points are all the same")
    rng = np.random.default_rng(seed)

    best = _ransac(kind, p, tolerance, size, rng)
    if best is None:
        raise FitError(f"no {kind} found in the points")
    params = best
    for _ in range(2):
        inside = np.abs(signed_distances(kind, params, p)) <= tolerance
        if inside.sum() < MINIMUM_POINTS[kind]:
            break
        chosen = _sample(np.flatnonzero(inside), REFINE_POINTS, rng)
        params = _refine(kind, params, p[chosen])
    return _result(kind, params, p, tolerance, size)


def fit_all(
    kind: str, points: npt.ArrayLike
) -> Primitive:
    """Least squares on all ``points``, with no outliers removed."""
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(p) < MINIMUM_POINTS[kind]:
        raise FitError(f"at least {MINIMUM_POINTS[kind]} points are needed")
    size = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))
    params = _initial_guess(kind, p)
    params = _refine(kind, params, p)
    return _result(kind, params, p, np.inf, size)


# --------------------------------------------------------------- RANSAC
def _sample(
    indices: npt.NDArray[np.int64], target: int, rng: np.random.Generator
) -> npt.NDArray[np.int64]:
    if len(indices) <= target:
        return indices
    return np.sort(rng.choice(indices, size=target, replace=False))


def _ransac(
    kind: str,
    p: Points,
    tolerance: float,
    size: float,
    rng: np.random.Generator,
) -> tuple[Vector, Vector, float, float] | None:
    everything = np.arange(len(p))
    hypo = p[_sample(everything, HYPOTHESIS_POINTS, rng)]
    normals = (estimate_normals(hypo) if kind in (CYLINDER, CONE)
               else np.zeros_like(hypo))
    scoring = p[_sample(everything, SCORING_POINTS, rng)]
    builder = _BUILDERS[kind]
    need = SAMPLE_SIZE[kind]
    best, best_score = None, -1.0
    iterations, limit = 0, MAX_ITERATIONS
    while iterations < limit:
        iterations += 1
        chosen = rng.choice(len(hypo), size=need, replace=False)
        params = builder(hypo[chosen], normals[chosen])
        if params is None or not _plausible(kind, params, size):
            continue
        d = np.abs(signed_distances(kind, params, scoring))
        # MSAC: inliers count 1 minus their squared share of the
        # tolerance, so of two shapes with as many inliers the closer
        # one wins.
        inside = d <= tolerance
        score = float(np.sum(1.0 - (d[inside] / tolerance) ** 2))
        if score > best_score:
            best, best_score = params, score
            ratio = inside.mean()
            if ratio > 0:
                miss = 1.0 - ratio**need
                limit = min(MAX_ITERATIONS, _iterations_for(miss))
    return best


def _iterations_for(miss: float) -> int:
    if miss <= 0.0:
        return 1
    if miss >= 1.0:
        return MAX_ITERATIONS
    return int(np.ceil(np.log(1.0 - CONFIDENCE) / np.log(miss))) + 10


def _plausible(
    kind: str, params: tuple[Vector, Vector, float, float], size: float
) -> bool:
    point, axis, radius, angle = params
    if not (np.all(np.isfinite(point)) and np.all(np.isfinite(axis))):
        return False
    if kind in (CYLINDER, SPHERE):
        return 0.0 < radius < RADIUS_LIMIT * size
    if kind == CONE:
        lo, hi = CONE_ANGLE_RANGE
        return lo < angle < hi
    return True


def _plane_from(
    p: Points, n: Points
) -> tuple[Vector, Vector, float, float] | None:
    del n
    normal = np.cross(p[1] - p[0], p[2] - p[0])
    length = np.linalg.norm(normal)
    if length == 0.0:
        return None
    return p.mean(axis=0), normal / length, 0.0, 0.0


def _sphere_from(
    p: Points, n: Points
) -> tuple[Vector, Vector, float, float] | None:
    del n
    a = np.column_stack([2.0 * p, np.ones(len(p))])
    b = np.sum(p * p, axis=1)
    if abs(np.linalg.det(a)) < 1e-12:
        return None
    x = np.linalg.solve(a, b)
    center = x[:3]
    r2 = x[3] + center @ center
    if r2 <= 0.0:
        return None
    return center, np.zeros(3), float(np.sqrt(r2)), 0.0


def _cylinder_from(
    p: Points, n: Points
) -> tuple[Vector, Vector, float, float] | None:
    axis = np.cross(n[0], n[1])
    length = np.linalg.norm(axis)
    if length < 0.05:  # normals nearly parallel: no axis
        return None
    axis /= length
    # In the plane across the axis, the two normal lines meet on the axis.
    u = unit(np.cross(axis, _helper(axis)))
    v = np.cross(axis, u)
    to2d = np.vstack([u, v])
    p2, n2 = p @ to2d.T, n @ to2d.T
    m = np.column_stack([n2[0], -n2[1]])
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    t = np.linalg.solve(m, p2[1] - p2[0])
    center2 = p2[0] + t[0] * n2[0]
    radius = float(np.mean(np.linalg.norm(p2 - center2, axis=1)))
    center = center2 @ to2d + (p.mean(axis=0) @ axis) * axis
    return center, axis, radius, 0.0


def _cone_from(
    p: Points, n: Points
) -> tuple[Vector, Vector, float, float] | None:
    # The normals of a cone all make the same angle with its axis.
    axis = np.cross(n[0] - n[1], n[0] - n[2])
    length = np.linalg.norm(axis)
    if length < 1e-3:
        return None
    axis /= length
    # The tangent planes at the three points meet at the apex.
    if abs(np.linalg.det(n)) < 1e-6:
        return None
    apex = np.linalg.solve(n, np.sum(n * p, axis=1))
    return _cone_params(apex, axis, p)


def _cone_params(
    apex: Vector, axis: Vector, p: Points
) -> tuple[Vector, Vector, float, float]:
    q = p - apex
    if np.mean(q @ axis) < 0.0:
        axis = -axis
    h = q @ axis
    rho = np.linalg.norm(q - np.outer(h, axis), axis=1)
    angle = float(np.mean(np.arctan2(rho, h)))
    return apex, axis, 0.0, angle


_BUILDERS: dict[
    str,
    Callable[[Points, Points], tuple[Vector, Vector, float, float] | None],
] = {
    PLANE: _plane_from,
    SPHERE: _sphere_from,
    CYLINDER: _cylinder_from,
    CONE: _cone_from,
}


def _helper(direction: Vector) -> Vector:
    """An axis not parallel to ``direction``."""
    return (np.array([1.0, 0.0, 0.0]) if abs(direction[0]) < 0.9
            else np.array([0.0, 1.0, 0.0]))


def estimate_normals(
    points: npt.ArrayLike, neighbours: int = NORMAL_NEIGHBOURS
) -> Points:
    """Unit normal at each point from its nearest neighbours (no sign).

    Brute force: meant for the few thousand points of a RANSAC sample.
    """
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    k = min(neighbours, len(p))
    normals = np.zeros_like(p)
    for start in range(0, len(p), 512):
        block = p[start:start + 512]
        d2 = np.sum((block[:, None, :] - p[None, :, :]) ** 2, axis=2)
        near = np.argpartition(d2, k - 1, axis=1)[:, :k]
        groups = p[near]
        centred = groups - groups.mean(axis=1, keepdims=True)
        cov = np.einsum("nki,nkj->nij", centred, centred)
        _, vectors = np.linalg.eigh(cov)
        normals[start:start + len(block)] = vectors[:, :, 0]
    return normals


# ------------------------------------------------------- least squares
def _initial_guess(
    kind: str, p: Points
) -> tuple[Vector, Vector, float, float]:
    """A starting shape from all points (no RANSAC)."""
    center = p.mean(axis=0)
    if kind == PLANE:
        _, _, axes = np.linalg.svd(p - center, full_matrices=False)
        return center, axes[2], 0.0, 0.0
    if kind == SPHERE:
        a = np.column_stack([2.0 * p, np.ones(len(p))])
        x, *_ = np.linalg.lstsq(a, np.sum(p * p, axis=1), rcond=None)
        r2 = max(float(x[3] + x[:3] @ x[:3]), 1e-12)
        return x[:3], np.zeros(3), float(np.sqrt(r2)), 0.0
    normals = estimate_normals(p[:HYPOTHESIS_POINTS])
    _, vectors = np.linalg.eigh(
        np.cov((normals - normals.mean(axis=0)).T)
        if kind == CONE else normals.T @ normals)
    axis = vectors[:, 0]
    if kind == CYLINDER:
        u = unit(np.cross(axis, _helper(axis)))
        v = np.cross(axis, u)
        xy = (p - center) @ np.vstack([u, v]).T
        a = np.column_stack([2.0 * xy, np.ones(len(xy))])
        x, *_ = np.linalg.lstsq(a, np.sum(xy * xy, axis=1), rcond=None)
        r = float(np.sqrt(max(x[2] + x[:2] @ x[:2], 1e-12)))
        return center + x[0] * u + x[1] * v, axis, r, 0.0
    sub = p[:HYPOTHESIS_POINTS]
    apex, *_ = np.linalg.lstsq(normals, np.sum(normals * sub, axis=1),
                               rcond=None)
    return _cone_params(apex, axis, p)


def _refine(
    kind: str,
    params: tuple[Vector, Vector, float, float],
    p: Points,
    iterations: int = 30,
) -> tuple[Vector, Vector, float, float]:
    """Levenberg-Marquardt on the distances, from ``params``."""
    if kind == PLANE:
        center = p.mean(axis=0)
        _, singular, axes = np.linalg.svd(p - center, full_matrices=False)
        normal = axes[2] if singular[1] > 0 else params[1]
        return center, normal, 0.0, 0.0
    current = params
    damping = 1e-3
    cost = _cost(kind, current, p)
    for _ in range(iterations):
        jac, residual = _jacobian(kind, current, p)
        jtj = jac.T @ jac
        grad = jac.T @ residual
        improved = False
        for _ in range(10):
            step = np.linalg.solve(
                jtj + damping * np.diag(np.diag(jtj) + 1e-12), -grad)
            candidate = _move(kind, current, step)
            new_cost = _cost(kind, candidate, p)
            if new_cost < cost:
                current, cost = candidate, new_cost
                damping = max(damping / 3.0, 1e-9)
                improved = True
                break
            damping *= 4.0
        if not improved or np.linalg.norm(step) < 1e-10:
            break
    return current


def _cost(
    kind: str, params: tuple[Vector, Vector, float, float], p: Points
) -> float:
    r = signed_distances(kind, params, p)
    return float(r @ r)


def _move(
    kind: str,
    params: tuple[Vector, Vector, float, float],
    step: Vector,
) -> tuple[Vector, Vector, float, float]:
    """``params`` moved by ``step`` in the local parameters of ``kind``.

    Sphere: centre (3), radius. Cylinder: the axis turned by two angles,
    moved across itself (2), radius. Cone: apex (3), the axis turned (2),
    half angle.
    """
    point, axis, radius, angle = params
    if kind == SPHERE:
        return point + step[:3], axis, radius + step[3], angle
    u = unit(np.cross(axis, _helper(axis)))
    v = np.cross(axis, u)
    if kind == CYLINDER:
        new_axis = unit(axis + step[0] * u + step[1] * v)
        new_point = point + step[2] * u + step[3] * v
        return new_point, new_axis, radius + step[4], angle
    new_axis = unit(axis + step[3] * u + step[4] * v)
    return point + step[:3], new_axis, radius, angle + step[5]


_PARAMETER_COUNT = {SPHERE: 4, CYLINDER: 5, CONE: 6}


def _jacobian(
    kind: str, params: tuple[Vector, Vector, float, float], p: Points
) -> tuple[npt.NDArray[np.float64], Vector]:
    """Forward-difference Jacobian of the distances and the distances."""
    residual = signed_distances(kind, params, p)
    count = _PARAMETER_COUNT[kind]
    jac = np.empty((len(p), count))
    scale = max(float(np.ptp(p, axis=0).max()), 1e-6)
    for i in range(count):
        delta = np.zeros(count)
        angular = (kind == CYLINDER and i < 2) or (
            kind == CONE and i >= 3)
        delta[i] = 1e-7 if angular else 1e-7 * scale
        moved = signed_distances(kind, _move(kind, params, delta), p)
        jac[:, i] = (moved - residual) / delta[i]
    return jac, residual


# --------------------------------------------------------------- result
def _result(
    kind: str,
    params: tuple[Vector, Vector, float, float],
    p: Points,
    tolerance: float,
    size: float,
) -> Primitive:
    point, axis, radius, angle = params
    d = np.abs(signed_distances(kind, params, p))
    inside = d <= tolerance
    if inside.sum() < MINIMUM_POINTS[kind]:
        raise FitError(f"too few points on the {kind}")
    on = p[inside]
    rms = float(np.sqrt(np.mean(d[inside] ** 2)))
    span = (0.0, 0.0)
    u = np.zeros(3)
    extent = (0.0, 0.0, 0.0, 0.0)
    if kind == PLANE:
        point = on.mean(axis=0)
        point = point - ((point - params[0]) @ axis) * axis
        # The rectangle of the inliers, along their direction of most
        # spread in the plane.
        flat = on - point
        flat = flat - np.outer(flat @ axis, axis)
        _, _, axes = np.linalg.svd(flat, full_matrices=False)
        u = unit(axes[0] - (axes[0] @ axis) * axis)
        v = np.cross(axis, u)
        a, b = flat @ u, flat @ v
        extent = (float(a.min()), float(a.max()), float(b.min()),
                  float(b.max()))
    elif kind in (CYLINDER, CONE):
        h = (on - point) @ axis
        if kind == CYLINDER:
            middle = 0.5 * (h.min() + h.max())
            point = point + middle * axis
            h = h - middle
        span = (float(h.min()), float(h.max()))
    if kind == CYLINDER or kind == CONE:
        u = unit(np.cross(axis, _helper(axis)))
    del size
    return Primitive(kind, np.asarray(point, dtype=np.float64),
                     np.asarray(axis, dtype=np.float64), float(radius),
                     float(angle), span, u, extent, rms, int(inside.sum()),
                     len(p))
