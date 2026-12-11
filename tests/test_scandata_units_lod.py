# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The scan container and its archive, units, navigation proxies."""

from __future__ import annotations

import io

import numpy as np
import numpy.typing as npt
import pytest

from scanlab.core import lod, units
from scanlab.core.mesh_io import weld
from scanlab.core.scandata import (
    ScanData,
    ScanDataError,
    load_archive,
    save_archive,
)
from tests.conftest import box_mesh


def welded_box(divisions: int) -> ScanData:
    vertices, faces = box_mesh(divisions=divisions)
    v, f = weld(vertices[faces].reshape(-1, 3))
    return ScanData(v, f)


class TestScanData:
    def test_rejects_faces_that_point_nowhere(self) -> None:
        with pytest.raises(ScanDataError):
            ScanData(np.zeros((3, 3)), np.array([[0, 1, 3]]))

    def test_rejects_nan(self) -> None:
        with pytest.raises(ScanDataError):
            ScanData(np.array([[0.0, np.nan, 0.0]]))

    def test_empty_faces_make_a_cloud(self) -> None:
        scan = ScanData(np.zeros((3, 3)), np.zeros((0, 3)))
        assert not scan.is_mesh

    def test_size_and_scale(self) -> None:
        scan = welded_box(2)
        assert np.allclose(scan.size(), (40, 20, 10))
        assert np.allclose(scan.scaled(2.0).size(), (80, 40, 20))

    def test_archive_round_trip(self) -> None:
        scan = welded_box(2)
        scan.colors = np.full((scan.point_count, 3), 7, dtype=np.uint8)
        scan.unit = "in"
        proxy = ScanData(scan.vertices[:3], np.array([[0, 1, 2]]))
        buffer = io.BytesIO()
        save_archive(buffer, scan, proxy, 1234)
        buffer.seek(0)
        loaded, loaded_proxy, budget = load_archive(buffer)
        assert np.array_equal(loaded.vertices, scan.vertices)
        assert loaded.faces is not None and scan.faces is not None
        assert np.array_equal(loaded.faces, scan.faces)
        assert loaded.colors is not None
        assert loaded.unit == "in"
        assert loaded_proxy is not None and loaded_proxy.triangle_count == 1
        assert budget == 1234

    def test_archive_without_proxy(self) -> None:
        buffer = io.BytesIO()
        save_archive(buffer, ScanData(np.ones((2, 3))))
        buffer.seek(0)
        scan, proxy, budget = load_archive(buffer)
        assert scan.point_count == 2 and proxy is None and budget == 0
        assert scan.unit is None


class TestUnits:
    def test_declared_unit_wins(self) -> None:
        assert units.detect("in", 1000.0) == units.UnitGuess("in", "declared")

    def test_small_part_is_metres(self) -> None:
        assert units.detect(None, 0.25).unit == "m"

    def test_ordinary_part_is_millimetres(self) -> None:
        assert units.detect(None, 120.0).unit == "mm"

    def test_factor(self) -> None:
        assert units.factor("in") == 25.4
        with pytest.raises(ValueError):
            units.factor("furlong")


class TestProxy:
    def test_light_scan_needs_none(self) -> None:
        assert lod.make_proxy(welded_box(4), 100_000) is None

    def test_mesh_proxy_respects_budget_and_shape(self) -> None:
        scan = welded_box(60)  # 43 200 triangles
        budget = 4000
        proxy = lod.make_proxy(scan, budget)
        assert proxy is not None and proxy.is_mesh
        assert lod.GOOD_ENOUGH * budget * 0.5 < proxy.triangle_count <= budget
        assert np.allclose(proxy.size(), scan.size(), rtol=0.15)

    def test_proxy_keeps_colours(self) -> None:
        scan = welded_box(40)
        scan.colors = np.tile(
            np.array([[200, 100, 50]], dtype=np.uint8), (scan.point_count, 1)
        )
        proxy = lod.make_proxy(scan, 2000)
        assert proxy is not None and proxy.colors is not None
        assert proxy.colors[0].tolist() == [200, 100, 50]

    def test_cloud_proxy_is_a_sample(self) -> None:
        points = np.random.default_rng(1).normal(size=(50_000, 3))
        proxy = lod.make_proxy(ScanData(points), 10_000)
        assert proxy is not None and proxy.point_count == 10_000

    def test_unique_faces(self) -> None:
        faces: npt.NDArray[np.int32] = np.array(
            [[0, 1, 2], [1, 2, 0], [2, 1, 0], [0, 1, 3]], dtype=np.int32
        )
        assert lod.unique_faces(faces).tolist() == [[0, 1, 2], [0, 1, 3]]
