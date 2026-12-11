# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Text point clouds: column layouts, headers, separators."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from scanlab.core import mesh_io, pointcloud


def test_xyz_with_header_and_commas(tmp_path: Path) -> None:
    path = tmp_path / "c.xyz"
    path.write_text("X,Y,Z\n# exported\n1,2,3\n4,5,6\n7,8,9\n")
    scan = mesh_io.load(path)
    assert not scan.is_mesh
    assert scan.vertices.tolist() == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]


def test_xyz_with_colours(tmp_path: Path) -> None:
    path = tmp_path / "c.xyz"
    path.write_text("0 0 0 255 128 0\n1 1 1 0 0 255\n")
    scan = mesh_io.load(path)
    assert scan.colors is not None
    assert scan.colors.tolist() == [[255, 128, 0], [0, 0, 255]]
    assert scan.normals is None


def test_xyz_with_normals(tmp_path: Path) -> None:
    path = tmp_path / "c.asc"
    path.write_text("0 0 0 0 0 1\n1 1 1 -1 0 0\n")
    scan = mesh_io.load(path)
    assert scan.normals is not None
    assert scan.colors is None


def test_pts_count_line_intensity_and_colour(tmp_path: Path) -> None:
    path = tmp_path / "c.pts"
    path.write_text("2\n1.5 2.5 3.5 -120 10 20 30\n4 5 6 300 40 50 60\n")
    scan = mesh_io.load(path)
    assert scan.point_count == 2
    assert np.allclose(scan.vertices[0], (1.5, 2.5, 3.5))
    assert scan.colors is not None
    assert scan.colors[1].tolist() == [40, 50, 60]


def test_nine_columns_colour_then_normal() -> None:
    table = np.array([[0, 0, 0, 10, 20, 30, 0, 0, 1]], dtype=float)
    scan = pointcloud.cloud_from_table(table)
    assert scan.colors is not None and scan.normals is not None


def test_subsample_is_stable_and_sorted() -> None:
    first = pointcloud.subsample(1000, 100)
    assert len(first) == 100
    assert np.array_equal(first, pointcloud.subsample(1000, 100))
    assert np.all(np.diff(first) > 0)
    assert len(pointcloud.subsample(10, 100)) == 10
