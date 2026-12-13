# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Section of a scan by a plane: ordered chains of points in the plane.

A mesh is cut exactly: every triangle with vertices on both sides of the
plane gives one segment, and segments sharing a mesh edge are linked
into chains. A chain is closed when it comes back to its start; it stays
open at the border of the mesh (a hole, the end of a partial scan). Open
chains whose ends almost touch, across a small hole, are joined.

A point cloud has no triangles to cut: the points within a thin slab
around the plane are projected onto it, thinned to a grid and linked to
their nearest neighbour while the gap stays small.

Chains are returned in the plane's 2D coordinates (``Plane.u``,
``Plane.v``), which become the sketch's X and Y.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from scanlab.core.geometry import unit

Array = npt.NDArray[np.float64]

#: A vertex exactly on the plane counts as just above it, so every crossed
#: triangle has exactly two crossed edges.
ON_PLANE_NUDGE = 1e-9
#: Open chains whose ends are closer than this many tolerances are joined.
JOIN_TOLERANCES = 10.0
#: Chains shorter than this many tolerances are noise and are dropped.
SHORT_TOLERANCES = 15.0
#: Open chains of a cloud are joined across this many linking gaps.
CLOUD_JOIN_GAPS = 4.0
#: Points of a cloud within this many spacings of the plane are used.
SLAB_SPACINGS = 1.0
#: The cloud's spacing is the distance to this neighbour (0: itself).
SPACING_NEIGHBOUR = 4
#: Points this many grid steps beside the walk along a cloud's section
#: are taken with it.
CLOUD_BAND_STEPS = 0.75
#: Neighbours in a cloud section are linked up to this many grid steps.
CLOUD_GAP_STEPS = 3.5


class SectionError(ValueError):
    """The plane doesn't cut the scan, or the scan can't be cut."""


@dataclass(frozen=True)
class Plane:
    """A plane through ``origin``: ``u``, ``v`` in it, ``normal`` across."""

    origin: Array
    u: Array
    v: Array

    @property
    def normal(self) -> Array:
        """Unit normal, ``u`` × ``v``."""
        return np.cross(self.u, self.v)

    @staticmethod
    def from_axes(origin: npt.ArrayLike, u: npt.ArrayLike,
                  v: npt.ArrayLike) -> Plane:
        """A plane with orthonormal axes made from ``u`` and roughly ``v``."""
        u_axis = unit(u)
        v_raw = np.asarray(v, dtype=np.float64)
        v_axis = unit(v_raw - np.dot(v_raw, u_axis) * u_axis)
        if not np.any(u_axis) or not np.any(v_axis):
            raise SectionError("the plane's axes are parallel")
        return Plane(np.asarray(origin, dtype=np.float64), u_axis, v_axis)

    def to_2d(self, points: npt.ArrayLike) -> Array:
        """``points`` (N, 3) in the plane's coordinates (N, 2)."""
        p = np.asarray(points, dtype=np.float64) - self.origin
        return np.column_stack((p @ self.u, p @ self.v))

    def to_3d(self, points: npt.ArrayLike) -> Array:
        """2D points of the plane back in space (N, 3)."""
        p = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        return self.origin + np.outer(p[:, 0], self.u) + np.outer(
            p[:, 1], self.v)


@dataclass(frozen=True)
class Chain:
    """Points (N, 2) in order; closed chains don't repeat the first."""

    points: Array
    closed: bool

    @property
    def length(self) -> float:
        """Length along the points (closing segment included)."""
        p = self.points
        if self.closed:
            p = np.vstack((p, p[:1]))
        return float(np.sum(np.linalg.norm(np.diff(p, axis=0), axis=1)))


def offset_range(vertices: npt.ArrayLike,
                 plane: Plane) -> tuple[float, float]:
    """Smallest and largest distance of the vertices along the normal."""
    d = (np.asarray(vertices, dtype=np.float64) - plane.origin) @ (
        plane.normal)
    return float(d.min()), float(d.max())


def section(vertices: npt.ArrayLike, faces: npt.ArrayLike | None,
            plane: Plane, tolerance: float) -> list[Chain]:
    """Chains where ``plane`` cuts the scan, longest first."""
    v = np.asarray(vertices, dtype=np.float64)
    join = JOIN_TOLERANCES * tolerance
    if faces is None:
        chains, gap = _cloud_section(v, plane, tolerance)
        join = max(join, CLOUD_JOIN_GAPS * gap)
    else:
        chains = _mesh_section(v, np.asarray(faces), plane)
    chains = _join_open(chains, join)
    chains = [c for c in (_without_duplicates(c, tolerance * 0.05)
                          for c in chains)
              if len(c.points) >= 3 and c.length >= SHORT_TOLERANCES
              * tolerance]
    if not chains:
        raise SectionError("the plane doesn't cut the scan")
    return sorted(chains, key=lambda c: -c.length)


# ------------------------------------------------------------------ mesh
def _mesh_section(vertices: Array, faces: npt.NDArray[np.int64],
                  plane: Plane) -> list[Chain]:
    d = (vertices - plane.origin) @ plane.normal
    d[np.abs(d) < ON_PLANE_NUDGE] = ON_PLANE_NUDGE
    above = d > 0
    side = above[faces]
    crossed = np.flatnonzero(side.any(axis=1) & ~side.all(axis=1))
    if crossed.size == 0:
        return []
    tri = faces[crossed].astype(np.int64)
    # The vertex alone on its side, and the two edges from it.
    alone = np.where(side[crossed].sum(axis=1) == 1,
                     np.argmax(side[crossed], axis=1),
                     np.argmin(side[crossed], axis=1))
    rows = np.arange(len(tri))
    a = tri[rows, alone]
    b = tri[rows, (alone + 1) % 3]
    c = tri[rows, (alone + 2) % 3]
    count = len(vertices)
    key_ab = np.minimum(a, b) * count + np.maximum(a, b)
    key_ac = np.minimum(a, c) * count + np.maximum(a, c)

    def crossing(p: npt.NDArray[np.int64],
                 q: npt.NDArray[np.int64]) -> Array:
        t = d[p] / (d[p] - d[q])
        return vertices[p] + t[:, None] * (vertices[q] - vertices[p])

    flat_ab = plane.to_2d(crossing(a, b))
    flat_ac = plane.to_2d(crossing(a, c))
    points: dict[int, Array] = {}
    for keys, flat in ((key_ab, flat_ab), (key_ac, flat_ac)):
        for key, point in zip(keys.tolist(), flat):
            points.setdefault(key, point)
    links: dict[int, list[int]] = {}
    for p, q in zip(key_ab.tolist(), key_ac.tolist()):
        links.setdefault(p, []).append(q)
        links.setdefault(q, []).append(p)
    return [Chain(np.array([points[k] for k in keys]), closed)
            for keys, closed in _walk(links)]


def _walk(links: dict[int, list[int]]) -> list[tuple[list[int], bool]]:
    """Paths through a graph of degree <= 2; a path stops where it forks."""
    unused = {k: list(v) for k, v in links.items()}

    def follow(path: list[int]) -> None:
        while True:
            current = path[-1]
            nxt = unused[current].pop(0)
            unused[nxt].remove(current)
            path.append(nxt)
            if nxt == path[0] or len(links[nxt]) != 2 or not unused[nxt]:
                return

    paths: list[tuple[list[int], bool]] = []
    # Open paths first, from their ends (or from where they fork)...
    for start in [k for k, v in links.items() if len(v) != 2]:
        while unused[start]:
            path = [start]
            follow(path)
            paths.append((path, False))
    # ...then what is left are loops.
    for start in links:
        if unused[start]:
            path = [start]
            follow(path)
            closed = len(path) > 3 and path[-1] == path[0]
            if closed:
                path.pop()
            paths.append((path, closed))
    return paths


# ----------------------------------------------------------------- cloud
def _cloud_section(vertices: Array, plane: Plane,
                   tolerance: float) -> tuple[list[Chain], float]:
    """Chains of a cloud's section, and the largest gap they bridge."""
    spacing = _spacing(vertices)
    d = (vertices - plane.origin) @ plane.normal
    near = np.abs(d) <= max(SLAB_SPACINGS * spacing, tolerance)
    if np.count_nonzero(near) < 3:
        return [], 0.0
    flat = plane.to_2d(vertices[near])
    step = max(spacing * 0.5, tolerance * 0.5)
    cells = np.floor(flat / step).astype(np.int64)
    _, first, inverse = np.unique(cells, axis=0, return_index=True,
                                  return_inverse=True)
    sums = np.zeros((len(first), 2))
    np.add.at(sums, inverse.ravel(), flat)
    thinned = sums / np.bincount(inverse.ravel())[:, None]
    gap = CLOUD_GAP_STEPS * step
    return _nearest_chains(thinned, gap, CLOUD_BAND_STEPS * step), gap


def _spacing(vertices: Array, sample: int = 400) -> float:
    """Typical distance between neighbouring points of a cloud.

    The distance to the fourth nearest point: the nearest one is often
    much closer than the spacing where a scanner's passes overlap.
    """
    rng = np.random.default_rng(0)
    picks = rng.choice(len(vertices), min(sample, len(vertices)),
                       replace=False)
    neighbour = min(SPACING_NEIGHBOUR, len(vertices) - 1)
    distances = []
    for i in picks:
        d2 = np.sum((vertices - vertices[i]) ** 2, axis=1)
        distances.append(np.sqrt(np.partition(d2, neighbour)[neighbour]))
    return float(np.median(distances)) or 1.0


def _nearest_chains(points: Array, gap: float, band: float) -> list[Chain]:
    """Link 2D points into chains, each to its nearest unused neighbour.

    The points within ``band`` of each point reached are used up with
    it: a section of a cloud is a band a few points wide, and what the
    walk left beside it would become chains of their own.
    """
    left = np.ones(len(points), dtype=bool)
    chains: list[Chain] = []

    def use_band(index: int) -> None:
        near = np.sum((points - points[index]) ** 2, axis=1) <= band * band
        left[near] = False

    while left.any():
        start = int(np.flatnonzero(left)[0])
        use_band(start)
        halves = []
        for _ in range(2):  # grow one way, then the other
            path, current = [], start
            while True:
                candidates = np.flatnonzero(left)
                if candidates.size == 0:
                    break
                d2 = np.sum((points[candidates] - points[current]) ** 2,
                            axis=1)
                best = int(np.argmin(d2))
                if d2[best] > gap * gap:
                    break
                current = int(candidates[best])
                use_band(current)
                path.append(current)
            halves.append(path)
        order = halves[1][::-1] + [start] + halves[0]
        ring = points[order]
        closed = len(order) > 3 and float(
            np.linalg.norm(ring[0] - ring[-1])) <= gap
        chains.append(Chain(ring, closed))
    return chains


# --------------------------------------------------------------- tidying
def _join_open(chains: list[Chain], distance: float) -> list[Chain]:
    """Join open chains whose ends are within ``distance``; close loops."""
    closed = [c for c in chains if c.closed]
    open_ = [c.points for c in chains if not c.closed]
    joined = True
    while joined:
        joined = False
        for i, a in enumerate(open_):
            for j in range(i + 1, len(open_)):
                b = open_[j]
                pairs = ((a[-1], b[0], a, b), (a[-1], b[-1], a, b[::-1]),
                         (a[0], b[-1], b, a), (a[0], b[0], b[::-1], a))
                for p, q, first, second in pairs:
                    if np.linalg.norm(p - q) <= distance:
                        open_[i] = np.vstack((first, second))
                        del open_[j]
                        joined = True
                        break
                if joined:
                    break
            if joined:
                break
    result = list(closed)
    for p in open_:
        ends_meet = len(p) > 3 and np.linalg.norm(p[0] - p[-1]) <= distance
        result.append(Chain(p, bool(ends_meet)))
    return result


def _without_duplicates(chain: Chain, distance: float) -> Chain:
    """``chain`` without points closer than ``distance`` to the previous."""
    p = chain.points
    keep = [0]
    for i in range(1, len(p)):
        if np.linalg.norm(p[i] - p[keep[-1]]) > distance:
            keep.append(i)
    points = p[keep]
    if chain.closed and len(points) > 1 and np.linalg.norm(
            points[-1] - points[0]) <= distance:
        points = points[:-1]
    return Chain(points, chain.closed)
