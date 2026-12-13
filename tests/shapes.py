# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Small synthetic scans, built in code.

numpy only (no pytest), so the checks inside FreeCAD use them too.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt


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


def random_rotation(seed: int) -> npt.NDArray[np.float64]:
    """A proper rotation matrix, the same for the same seed."""
    rng = np.random.default_rng(seed)
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q = q @ np.diag(np.sign(np.diag(r)))
    if np.linalg.det(q) < 0:
        q[:, 0] = -q[:, 0]
    return q


def rounded_rectangle(
    width: float = 60.0,
    height: float = 30.0,
    radius: float = 6.0,
    step: float = 0.25,
) -> npt.NDArray[np.float64]:
    """Outline (N, 2) of a rectangle with rounded corners, centred, CCW.

    Points about ``step`` apart; the straight sides start and end where
    the corner arcs are tangent to them.
    """
    hx, hy = width / 2.0 - radius, height / 2.0 - radius
    corners = ((hx, hy, 0.0), (-hx, hy, 0.5), (-hx, -hy, 1.0),
               (hx, -hy, 1.5))
    points: list[npt.NDArray[np.float64]] = []
    for k, (cx, cy, turn) in enumerate(corners):
        a = np.pi * turn + np.linspace(0.0, np.pi / 2.0, max(
            4, int(np.pi / 2.0 * radius / step)), endpoint=False)
        points.append(np.column_stack((cx + radius * np.cos(a),
                                       cy + radius * np.sin(a))))
        nx, ny, _ = corners[(k + 1) % 4]
        start = np.array([cx, cy]) + radius * np.array(
            [np.cos(np.pi * (turn + 0.5)), np.sin(np.pi * (turn + 0.5))])
        end = start + np.array([nx - cx, ny - cy])
        count = max(2, int(np.linalg.norm(end - start) / step))
        t = np.linspace(0.0, 1.0, count, endpoint=False)[:, None]
        points.append(start + t * (end - start))
    return np.vstack(points)


def prism_mesh(
    outline: npt.ArrayLike, depth: float = 20.0, rows: int = 6
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]:
    """Side walls of ``outline`` (N, 2, closed) from z = 0 to ``depth``.

    The rows are not evenly spaced, so a cut at any height crosses
    triangles at a slant, as on a scan.
    """
    ring = np.asarray(outline, dtype=np.float64)
    count = len(ring)
    heights = depth * np.sqrt(np.linspace(0.0, 1.0, rows + 1))
    vertices = np.vstack([np.column_stack((ring, np.full(count, z)))
                          for z in heights])
    faces = []
    for r in range(rows):
        for i in range(count):
            a, b = r * count + i, r * count + (i + 1) % count
            c, d = a + count, b + count
            faces += [(a, b, d), (a, d, c)]
    return vertices, np.array(faces, dtype=np.int32)
