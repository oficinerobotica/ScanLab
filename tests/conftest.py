# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Shared test data: small synthetic scans, built in code."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

# The tests import ``scanlab`` from the repository, not an installed copy.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def box_mesh(
    size: tuple[float, float, float] = (40.0, 20.0, 10.0),
    divisions: int = 8,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]:
    """Closed box with corner at the origin, each face a grid of triangles."""
    vertices: list[npt.NDArray[np.float64]] = []
    faces: list[npt.NDArray[np.int32]] = []
    sx, sy, sz = size
    t = np.linspace(0.0, 1.0, divisions + 1)
    u, v = np.meshgrid(t, t, indexing="ij")
    u, v = u.ravel(), v.ravel()
    n = divisions + 1
    quads = np.array(
        [
            (i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1)
            for i in range(divisions)
            for j in range(divisions)
        ]
    )
    sides = [
        np.column_stack([u * sx, v * sy, np.zeros_like(u)]),
        np.column_stack([u * sx, v * sy, np.full_like(u, sz)]),
        np.column_stack([u * sx, np.zeros_like(u), v * sz]),
        np.column_stack([u * sx, np.full_like(u, sy), v * sz]),
        np.column_stack([np.zeros_like(u), u * sy, v * sz]),
        np.column_stack([np.full_like(u, sx), u * sy, v * sz]),
    ]
    offset = 0
    for points in sides:
        vertices.append(points)
        faces.append(quads[:, [0, 1, 2]] + offset)
        faces.append(quads[:, [0, 2, 3]] + offset)
        offset += len(points)
    return np.vstack(vertices), np.vstack(faces).astype(np.int32)


@pytest.fixture
def box() -> tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]:
    """A 40 x 20 x 10 box mesh (duplicate vertices along its edges)."""
    return box_mesh()


def random_rotation(seed: int) -> npt.NDArray[np.float64]:
    """A proper rotation matrix, the same for the same seed."""
    rng = np.random.default_rng(seed)
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q = q @ np.diag(np.sign(np.diag(r)))
    if np.linalg.det(q) < 0:
        q[:, 0] = -q[:, 0]
    return q
