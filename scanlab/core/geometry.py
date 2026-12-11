# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Small geometric helpers shared by the core: transforms, normals, areas.

Transforms are 4x4 matrices acting on column vectors (``p' = M @ p``), the
convention of FreeCAD's ``Base.Matrix``.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float64]

#: Tolerance on orthonormality when checking that a matrix is rigid.
RIGID_TOLERANCE = 1e-6


def rigid(rotation: npt.ArrayLike, translation: npt.ArrayLike) -> Array:
    """4x4 matrix from a 3x3 rotation and a translation."""
    matrix = np.eye(4)
    matrix[:3, :3] = np.asarray(rotation, dtype=np.float64)
    matrix[:3, 3] = np.asarray(translation, dtype=np.float64)
    return matrix


def apply(matrix: npt.ArrayLike, points: npt.ArrayLike) -> Array:
    """``points`` (N, 3) transformed by the 4x4 ``matrix``."""
    m = np.asarray(matrix, dtype=np.float64)
    p = np.asarray(points, dtype=np.float64)
    return p @ m[:3, :3].T + m[:3, 3]


def invert_rigid(matrix: npt.ArrayLike) -> Array:
    """Inverse of a rotation plus translation, without a general solve."""
    m = np.asarray(matrix, dtype=np.float64)
    rotation = m[:3, :3].T
    return rigid(rotation, -rotation @ m[:3, 3])


def is_rigid(
    matrix: npt.ArrayLike, tolerance: float = RIGID_TOLERANCE
) -> bool:
    """True when ``matrix`` is a proper rotation plus a translation."""
    m = np.asarray(matrix, dtype=np.float64)
    r = m[:3, :3]
    return bool(
        m.shape == (4, 4)
        and np.allclose(m[3], (0, 0, 0, 1), atol=tolerance)
        and np.allclose(r @ r.T, np.eye(3), atol=tolerance)
        and abs(np.linalg.det(r) - 1.0) < tolerance
    )


def unit(vector: npt.ArrayLike) -> Array:
    """``vector`` scaled to length one (zero stays zero)."""
    v = np.asarray(vector, dtype=np.float64)
    length = float(np.linalg.norm(v))
    return v / length if length > 0.0 else v


def triangle_areas(vertices: npt.ArrayLike, faces: npt.ArrayLike) -> Array:
    """Area of each triangle."""
    v = np.asarray(vertices, dtype=np.float64)
    f = np.asarray(faces)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


def vertex_normals(
    vertices: npt.ArrayLike, faces: npt.ArrayLike
) -> npt.NDArray[np.float32]:
    """Per-vertex normals, the area-weighted mean of the faces around."""
    v = np.asarray(vertices, dtype=np.float64)
    f = np.asarray(faces)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    face_normals = np.cross(b - a, c - a)  # length = twice the area
    sums = np.zeros_like(v)
    for corner in range(3):
        for axis in range(3):
            sums[:, axis] += np.bincount(
                f[:, corner], weights=face_normals[:, axis], minlength=len(v)
            )
    lengths = np.linalg.norm(sums, axis=1)
    lengths[lengths == 0.0] = 1.0
    return (sums / lengths[:, None]).astype(np.float32)


def indices_within(
    vertices: npt.ArrayLike, center: npt.ArrayLike, radius: float
) -> npt.NDArray[np.int64]:
    """Indices of the vertices at most ``radius`` from ``center``."""
    v = np.asarray(vertices)
    c = np.asarray(center, dtype=v.dtype)
    # The bounding cube first: cheap, and it leaves few points to measure.
    near = np.flatnonzero(np.all(np.abs(v - c) <= radius, axis=1))
    d2 = np.sum((v[near] - c) ** 2, axis=1)
    return near[d2 <= radius * radius]
