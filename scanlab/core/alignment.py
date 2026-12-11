# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Placing a scan in a coordinate system: 3-2-1 from features, or PCA.

**3-2-1**, as on a measuring machine: a *primary* plane fixes one axis
(its normal) and the plane through the origin; a *secondary* feature, a
line or a second plane, fixes the direction of a second axis within that
plane; a *tertiary* feature, a point or a third plane, fixes where the
origin lies along the rest. Features are fitted to regions of the scan
the user paints.

The origin is the point that best satisfies all three features, solved as
one weighted least-squares problem: the primary feature counts most, the
tertiary least, so a feature never pulls the origin off a more important
one. A light pull towards the painted points keeps the problem solvable
when the features leave a direction free (no tertiary feature, say).

The result maps scan coordinates to aligned coordinates (``matrix``). Its
signs follow the part: the primary normal points into the part (a part
resting on its base plane gets +Z up), the secondary axis points towards
the bulk of the part; either can be flipped.

**PCA** (principal component analysis): the centroid becomes the origin,
the directions of most, middle and least spread become X, Y and Z. The
sign of each axis is chosen by the skew of the points along it, so a
scan always lands the same way however it was loaded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

from scanlab.core.fitting import FitError, fit_line, fit_plane
from scanlab.core.geometry import rigid, unit
from scanlab.core.pointcloud import subsample

Vector = npt.NDArray[np.float64]
Matrix = npt.NDArray[np.float64]
Indices = npt.ArrayLike

PLANE, LINE, POINT, NONE = "plane", "line", "point", "none"
AXES: dict[str, Vector] = {
    "X": np.array([1.0, 0.0, 0.0]),
    "Y": np.array([0.0, 1.0, 0.0]),
    "Z": np.array([0.0, 0.0, 1.0]),
}

#: Relative weights of the three features when placing the origin.
WEIGHTS = (1e4, 1e2, 1.0)
#: Weight of the pull towards the painted points (see the docstring).
ANCHOR_WEIGHT = 1e-4
#: |sin| of the angle under which two directions count as parallel (3°):
#: closer than that, the noise of a scan decides the result.
PARALLEL_LIMIT = 0.05
#: Points used for PCA and for the part's centre: plenty for both.
SAMPLE_POINTS = 200_000
#: Skew under which an axis has no preferred sign (a symmetric part).
SKEW_LIMIT = 1e-9


class AlignmentError(ValueError):
    """Features that don't define a coordinate system."""


@dataclass(frozen=True)
class Feature:
    """A fitted plane, line or point, in scan coordinates."""

    kind: str
    point: Vector
    direction: Vector  #: a plane's normal, a line's direction
    rms: float = 0.0
    flatness: float = 0.0  #: planes only
    count: int = 0


def fit_feature(kind: str, points: npt.ArrayLike) -> Feature:
    """The feature of ``kind`` that best fits ``points``."""
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    try:
        if kind == PLANE:
            plane = fit_plane(p)
            return Feature(PLANE, plane.point, plane.normal, plane.rms,
                           plane.flatness, plane.count)
        if kind == LINE:
            line = fit_line(p)
            return Feature(LINE, line.point, line.direction, line.rms,
                           0.0, line.count)
        if kind == POINT:
            if len(p) == 0:
                raise FitError("at least 1 point is needed")
            center = p.mean(axis=0)
            spread = np.sqrt(np.mean(np.sum((p - center) ** 2, axis=1)))
            return Feature(POINT, center, np.zeros(3), float(spread),
                           0.0, len(p))
    except FitError as error:
        raise AlignmentError(f"{kind}: {error}") from error
    raise AlignmentError(f"unknown feature kind: {kind!r}")


@dataclass(frozen=True)
class Options:
    """Where the features go in the aligned coordinate system."""

    primary_axis: str = "Z"  #: the axis the primary normal becomes
    secondary_axis: str = "X"  #: the axis the secondary direction becomes
    flip_primary: bool = False
    flip_secondary: bool = False


@dataclass(frozen=True)
class Alignment:
    """A rigid transform from scan to aligned coordinates."""

    matrix: Matrix
    method: str
    features: dict[str, Feature] = field(default_factory=dict)

    @property
    def frame(self) -> Matrix:
        """The aligned coordinate system as seen from the scan (inverse)."""
        rotation = self.matrix[:3, :3].T
        return rigid(rotation, -rotation @ self.matrix[:3, 3])

    @property
    def origin(self) -> Vector:
        """The new origin, in scan coordinates."""
        return self.frame[:3, 3]


# ------------------------------------------------------------------ 3-2-1
def align_321(
    primary: Feature,
    secondary: Feature | None = None,
    tertiary: Feature | None = None,
    options: Options = Options(),
    reference: npt.ArrayLike | None = None,
) -> Alignment:
    """3-2-1 alignment; ``reference`` is a point inside the part."""
    if primary.kind != PLANE:
        raise AlignmentError("the primary feature must be a plane")
    if options.primary_axis == options.secondary_axis:
        raise AlignmentError("primary and secondary need different axes")
    inside = primary.point if reference is None else np.asarray(
        reference, dtype=np.float64)

    normal = unit(primary.direction)
    if np.dot(inside - primary.point, normal) < 0.0:
        normal = -normal
    if options.flip_primary:
        normal = -normal

    direction = _secondary_direction(normal, secondary)
    if tertiary is not None and tertiary.kind == PLANE:
        # The origin plane fixes the origin along the secondary axis.
        if abs(np.dot(unit(tertiary.direction), direction)) < PARALLEL_LIMIT:
            raise AlignmentError(
                "the origin plane doesn't cross the secondary axis"
            )
    origin = _origin(primary, secondary, tertiary)
    if np.dot(inside - origin, direction) < 0.0:
        direction = -direction
    if options.flip_secondary:
        direction = -direction

    third = np.cross(normal, direction)
    features = np.column_stack([normal, direction, third])
    first, second = AXES[options.primary_axis], AXES[options.secondary_axis]
    targets = np.column_stack([first, second, np.cross(first, second)])
    rotation = targets @ features.T
    named = {"primary": primary}
    if secondary is not None:
        named["secondary"] = secondary
    if tertiary is not None:
        named["tertiary"] = tertiary
    return Alignment(rigid(rotation, -rotation @ origin), "3-2-1", named)


def _secondary_direction(normal: Vector, secondary: Feature | None) -> Vector:
    """Direction of the secondary axis, in the primary plane."""
    if secondary is None:
        # Nothing chosen: the scan's X axis, or its Y when X is the normal.
        guess = AXES["X"] if abs(normal[0]) < 0.9 else AXES["Y"]
    elif secondary.kind == PLANE:
        guess = np.cross(normal, unit(secondary.direction))
        if np.linalg.norm(guess) < PARALLEL_LIMIT:
            raise AlignmentError(
                "the secondary plane is parallel to the primary plane"
            )
    elif secondary.kind == LINE:
        guess = unit(secondary.direction)
    else:
        raise AlignmentError("the secondary feature must be a line or plane")
    in_plane = guess - np.dot(guess, normal) * normal
    if np.linalg.norm(in_plane) < PARALLEL_LIMIT:
        raise AlignmentError(
            "the secondary line is perpendicular to the primary plane"
        )
    return unit(in_plane)


def _constraint_rows(feature: Feature) -> tuple[Matrix, Vector]:
    """Rows A, b of A @ x = b that hold when x lies on ``feature``."""
    if feature.kind == PLANE:
        n = unit(feature.direction)
        return n[None, :], np.array([n @ feature.point])
    if feature.kind == LINE:
        across = _perpendiculars(unit(feature.direction))
        return across, across @ feature.point
    return np.eye(3), feature.point.copy()


def _perpendiculars(direction: Vector) -> Matrix:
    """Two unit vectors perpendicular to ``direction`` and to each other."""
    helper = AXES["X"] if abs(direction[0]) < 0.9 else AXES["Y"]
    first = unit(np.cross(direction, helper))
    return np.vstack([first, np.cross(direction, first)])


def _origin(
    primary: Feature, secondary: Feature | None, tertiary: Feature | None
) -> Vector:
    """The point that best lies on all features, by importance."""
    rows: list[Matrix] = []
    values: list[Vector] = []
    present = [
        (f, w) for f, w in zip((primary, secondary, tertiary), WEIGHTS)
        if f is not None
    ]
    for feature, weight in present:
        a, b = _constraint_rows(feature)
        rows.append(a * weight)
        values.append(b * weight)
    anchor = np.mean([f.point for f, _ in present], axis=0)
    rows.append(np.eye(3) * ANCHOR_WEIGHT)
    values.append(anchor * ANCHOR_WEIGHT)
    solution, *_ = np.linalg.lstsq(
        np.vstack(rows), np.concatenate(values), rcond=None
    )
    return np.asarray(solution, dtype=np.float64)


def align_regions(
    vertices: npt.ArrayLike,
    primary: Indices,
    secondary: tuple[str, Indices] = (NONE, ()),
    tertiary: tuple[str, Indices] = (NONE, ()),
    options: Options = Options(),
) -> Alignment:
    """3-2-1 alignment from painted regions (vertex indices) of a scan."""
    v = np.asarray(vertices)

    def feature(kind: str, indices: Indices) -> Feature | None:
        chosen = np.asarray(indices, dtype=np.int64)
        if kind == NONE or chosen.size == 0:
            return None
        return fit_feature(kind, v[chosen])

    first = feature(PLANE, primary)
    if first is None:
        raise AlignmentError("paint the primary plane first")
    return align_321(
        first,
        feature(*secondary),
        feature(*tertiary),
        options,
        reference=part_center(v),
    )


def part_center(vertices: npt.ArrayLike) -> Vector:
    """Mean of (a fixed sample of) the vertices: a point inside the part."""
    v = np.asarray(vertices)
    sample = v[subsample(len(v), SAMPLE_POINTS)]
    return np.asarray(sample.mean(axis=0), dtype=np.float64)


# -------------------------------------------------------------------- PCA
def align_pca(vertices: npt.ArrayLike) -> Alignment:
    """Centroid to the origin, principal directions to X, Y, Z."""
    v = np.asarray(vertices, dtype=np.float64).reshape(-1, 3)
    if len(v) < 3:
        raise AlignmentError("at least 3 points are needed")
    sample = v[subsample(len(v), SAMPLE_POINTS)]
    center = sample.mean(axis=0)
    centred = sample - center
    _, vectors = np.linalg.eigh(centred.T @ centred)
    axes = vectors[:, ::-1].T.copy()  # rows: most spread first
    for i in range(3):
        skew = float(np.mean((centred @ axes[i]) ** 3))
        if skew < -SKEW_LIMIT:
            axes[i] = -axes[i]
    if np.linalg.det(axes) < 0.0:
        axes[2] = -axes[2]
    return Alignment(rigid(axes, -axes @ center), "pca")
