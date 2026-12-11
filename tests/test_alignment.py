# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Plane and line fits, 3-2-1 and PCA alignment.

The scans are a box whose corner is at the origin and whose edges follow
X, Y, Z, moved somewhere at random and noised as a scanner would. A
correct alignment brings it back.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import pytest

from scanlab.core import alignment, geometry
from scanlab.core.alignment import AlignmentError, Options
from scanlab.core.fitting import FitError, fit_line, fit_plane
from tests.conftest import box_mesh, random_rotation

NOISE = 0.01  # mm, a good structured-light scanner


def scanned_box(
    seed: int,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """(the box's vertices moved and noised, the true box vertices)."""
    rng = np.random.default_rng(seed)
    true, _ = box_mesh(divisions=12)
    move = geometry.rigid(random_rotation(seed), rng.uniform(-500, 500, 3))
    noisy = true + rng.normal(scale=NOISE, size=true.shape)
    return geometry.apply(move, noisy), true


def faces_of(
    true: npt.NDArray[np.float64],
) -> dict[str, npt.NDArray[np.int64]]:
    """Vertex indices of some faces of the box, away from their edges."""
    x, y, z = true.T
    inner_xy = (x > 2) & (x < 38) & (y > 2) & (y < 18)
    return {
        "bottom": np.flatnonzero((z == 0) & inner_xy),
        "front": np.flatnonzero((y == 0) & (x > 2) & (x < 38) & (z > 2)
                                & (z < 8)),
        "left": np.flatnonzero((x == 0) & (y > 2) & (y < 18) & (z > 2)
                               & (z < 8)),
        "front_edge": np.flatnonzero((y == 0) & (z == 0) & (x > 2)
                                     & (x < 38)),
    }


class TestFits:
    def test_plane(self) -> None:
        rng = np.random.default_rng(0)
        points = np.column_stack(
            [rng.uniform(0, 10, 500), rng.uniform(0, 10, 500),
             rng.normal(scale=0.01, size=500)]
        )
        plane = fit_plane(points)
        assert abs(abs(plane.normal[2]) - 1.0) < 1e-3
        assert plane.rms == pytest.approx(0.01, rel=0.2)
        assert plane.flatness > plane.rms

    def test_plane_needs_more_than_a_line(self) -> None:
        with pytest.raises(FitError):
            fit_plane([(0, 0, 0), (1, 0, 0), (2, 0, 0)])

    def test_line(self) -> None:
        points = np.outer(np.linspace(0, 10, 20), (1, 1, 0)) + (0, 0, 5)
        line = fit_line(points)
        assert np.allclose(np.abs(line.direction), (2**-0.5, 2**-0.5, 0))
        assert line.rms < 1e-9


class TestThreeTwoOne:
    @pytest.mark.parametrize("seed", [1, 2, 3])
    def test_three_planes_find_the_corner(self, seed: int) -> None:
        scan, true = scanned_box(seed)
        regions = faces_of(true)
        result = alignment.align_regions(
            scan,
            regions["bottom"],
            (alignment.PLANE, regions["front"]),
            (alignment.PLANE, regions["left"]),
        )
        aligned = geometry.apply(result.matrix, scan)
        assert geometry.is_rigid(result.matrix)
        assert np.abs(aligned - true).max() < 10 * NOISE

    def test_edge_line_and_corner_point(self) -> None:
        scan, true = scanned_box(4)
        regions = faces_of(true)
        corner = np.flatnonzero(np.all(true == 0.0, axis=1))
        result = alignment.align_regions(
            scan,
            regions["bottom"],
            (alignment.LINE, regions["front_edge"]),
            (alignment.POINT, corner),
        )
        aligned = geometry.apply(result.matrix, scan)
        assert np.abs(aligned - true).max() < 10 * NOISE

    def test_targets_and_flips(self) -> None:
        scan, true = scanned_box(5)
        regions = faces_of(true)
        result = alignment.align_regions(
            scan,
            regions["bottom"],
            (alignment.PLANE, regions["front"]),
            (alignment.PLANE, regions["left"]),
            Options(primary_axis="Y", secondary_axis="Z", flip_primary=True),
        )
        aligned = geometry.apply(result.matrix, scan)
        # the box's height (its Z) now runs along -Y, its length along +Z
        assert aligned[:, 1].max() < 10 * NOISE
        assert aligned[:, 1].min() == pytest.approx(-10, abs=0.1)
        assert aligned[:, 2].max() == pytest.approx(40, abs=0.1)

    def test_no_secondary_still_gives_a_rigid_transform(self) -> None:
        scan, true = scanned_box(6)
        result = alignment.align_regions(scan, faces_of(true)["bottom"])
        aligned = geometry.apply(result.matrix, scan)
        assert geometry.is_rigid(result.matrix)
        assert aligned[:, 2].min() == pytest.approx(0, abs=0.1)

    def test_parallel_secondary_plane_is_an_error(self) -> None:
        scan, true = scanned_box(7)
        top = np.flatnonzero(true[:, 2] == 10)
        with pytest.raises(AlignmentError):
            alignment.align_regions(
                scan, faces_of(true)["bottom"], (alignment.PLANE, top)
            )

    def test_origin_plane_parallel_to_the_primary_is_an_error(self) -> None:
        scan, true = scanned_box(10)
        regions = faces_of(true)
        top = np.flatnonzero(true[:, 2] == 10)
        with pytest.raises(AlignmentError):
            alignment.align_regions(
                scan, regions["bottom"], (alignment.PLANE, regions["front"]),
                (alignment.PLANE, top),
            )

    def test_same_axis_twice_is_an_error(self) -> None:
        scan, true = scanned_box(8)
        with pytest.raises(AlignmentError):
            alignment.align_regions(
                scan, faces_of(true)["bottom"],
                options=Options(primary_axis="X", secondary_axis="X"),
            )

    def test_empty_primary_is_an_error(self) -> None:
        with pytest.raises(AlignmentError):
            alignment.align_regions(np.zeros((5, 3)), [])

    def test_frame_is_the_inverse(self) -> None:
        scan, true = scanned_box(9)
        result = alignment.align_regions(scan, faces_of(true)["bottom"])
        assert np.allclose(result.frame @ result.matrix, np.eye(4))


class TestPCA:
    @pytest.mark.parametrize("seed", [1, 2])
    def test_box_lands_on_its_principal_axes(self, seed: int) -> None:
        scan, _ = scanned_box(seed)
        result = alignment.align_pca(scan)
        aligned = geometry.apply(result.matrix, scan)
        extent = aligned.max(axis=0) - aligned.min(axis=0)
        assert np.allclose(extent, (40, 20, 10), atol=0.1)
        assert np.allclose(aligned.mean(axis=0), 0, atol=1e-6)
        assert geometry.is_rigid(result.matrix)

    def test_same_part_any_pose_same_result(self) -> None:
        # a wedge (not symmetric) so every axis has a preferred sign
        rng = np.random.default_rng(0)
        x = rng.uniform(0, 40, 4000)
        y = rng.uniform(0, 20, 4000) * (x / 40) ** 2
        z = rng.uniform(0, 5, 4000) * (1 + y / 20)
        part = np.column_stack([x, y, z])
        results = []
        for seed in (1, 2):
            move = geometry.rigid(random_rotation(seed), (seed * 100, 0, 0))
            moved = geometry.apply(move, part)
            results.append(geometry.apply(alignment.align_pca(moved).matrix,
                                          moved))
        assert np.allclose(results[0], results[1], atol=1e-6)
