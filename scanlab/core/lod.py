# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Navigation proxies: a light copy of a heavy scan, for a moving view.

ShowRoom pauses its effects while the camera moves; ScanLab does the same
with the scan itself. A mesh of millions of triangles is drawn whole when
the view is still, and as a proxy of a few hundred thousand while it
orbits, pans or zooms.

Meshes are simplified by vertex clustering: space is cut into cubic
cells, the vertices of a cell merge into their mean, and triangles that
collapse disappear. It is quick, needs nothing beyond numpy and keeps the
shape well at proxy sizes; it is not meant for a mesh to keep. The cell
size is adjusted over a few passes to land near the triangle budget.
Point clouds are thinned by a fixed random sample.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt

from scanlab.core.geometry import triangle_areas
from scanlab.core.mesh_io import drop_degenerate
from scanlab.core.pointcloud import subsample
from scanlab.core.scandata import ScanData

#: Triangles (or points) of a proxy unless the user chooses otherwise.
DEFAULT_BUDGET = 300_000
#: Smallest and largest budgets the import panel offers.
MIN_BUDGET = 20_000
MAX_BUDGET = 2_000_000
#: A scan this much over the budget gets a proxy; just over isn't worth it.
PROXY_MARGIN = 1.25
#: Passes allowed to bring the triangle count under the budget.
MAX_PASSES = 6
#: A result this close below the budget is good enough.
GOOD_ENOUGH = 0.7


def needs_proxy(scan: ScanData, budget: int) -> bool:
    """True when ``scan`` is heavy enough to be drawn by a proxy."""
    size = scan.triangle_count if scan.is_mesh else scan.point_count
    return size > budget * PROXY_MARGIN


def make_proxy(scan: ScanData, budget: int) -> ScanData | None:
    """A lighter copy of ``scan`` within ``budget``, or None if not needed."""
    if not needs_proxy(scan, budget):
        return None
    if scan.faces is None:
        keep = subsample(scan.point_count, budget)
        return ScanData(
            scan.vertices[keep],
            None,
            None if scan.colors is None else scan.colors[keep],
            None if scan.normals is None else scan.normals[keep],
            scan.unit,
        )
    vertices, faces, colors = decimate(
        scan.vertices, scan.faces, budget, scan.colors
    )
    return ScanData(vertices, faces, colors, None, scan.unit)


def decimate(
    vertices: npt.NDArray[np.float32],
    faces: npt.NDArray[np.int32],
    target: int,
    colors: npt.NDArray[np.uint8] | None = None,
) -> tuple[
    npt.NDArray[np.float32],
    npt.NDArray[np.int32],
    npt.NDArray[np.uint8] | None,
]:
    """Vertex clustering to at most about ``target`` triangles."""
    area = float(triangle_areas(vertices, faces).sum())
    # A closed surface has about twice as many triangles as vertices, and
    # each cell it crosses keeps about one vertex.
    cell = float(np.sqrt(area / max(target / 2, 1)))
    best = None
    for _ in range(MAX_PASSES):
        result = cluster(vertices, faces, cell, colors)
        count = len(result[1])
        if count <= target:
            best = result
            if count >= target * GOOD_ENOUGH:
                break
            cell *= float(np.sqrt(max(count, 1) / target))
        else:
            cell *= float(np.sqrt(count / target)) * 1.05
    return best if best is not None else cluster(vertices, faces, cell, colors)


def cluster(
    vertices: npt.NDArray[np.float32],
    faces: npt.NDArray[np.int32],
    cell: float,
    colors: npt.NDArray[np.uint8] | None = None,
) -> tuple[
    npt.NDArray[np.float32],
    npt.NDArray[np.int32],
    npt.NDArray[np.uint8] | None,
]:
    """Merge the vertices of each ``cell``-sized cube into their mean."""
    low = vertices.min(axis=0)
    grid = np.floor((vertices - low) / cell).astype(np.int64)
    dims = grid.max(axis=0) + 1
    keys = (grid[:, 0] * dims[1] + grid[:, 1]) * dims[2] + grid[:, 2]
    _, cluster_of, sizes = np.unique(
        keys, return_inverse=True, return_counts=True
    )
    count = len(sizes)

    def mean(values: npt.NDArray[Any]) -> npt.NDArray[np.float64]:
        return np.column_stack(
            [
                np.bincount(cluster_of, weights=values[:, axis],
                            minlength=count)
                for axis in range(values.shape[1])
            ]
        ) / sizes[:, None]

    merged = mean(vertices).astype(np.float32)
    merged_colors = None
    if colors is not None:
        merged_colors = np.rint(mean(colors)).astype(np.uint8)
    remapped = drop_degenerate(cluster_of[faces].astype(np.int32))
    return merged, unique_faces(remapped), merged_colors


def unique_faces(faces: npt.NDArray[np.int32]) -> npt.NDArray[np.int32]:
    """``faces`` without repeats of the same three vertices."""
    if len(faces) == 0:
        return faces
    ordered = np.ascontiguousarray(np.sort(faces, axis=1))
    keys = ordered.view(np.dtype((np.void, ordered.dtype.itemsize * 3)))
    _, first = np.unique(keys.ravel(), return_index=True)
    return faces[np.sort(first)]
