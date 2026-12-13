# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Sections of meshes and point clouds by a plane."""

from __future__ import annotations

import numpy as np
import pytest

from scanlab.core import section
from scanlab.core.section import Plane, SectionError
from tests.shapes import box_mesh, prism_mesh, rounded_rectangle

TOLERANCE = 0.1


def horizontal(z: float) -> Plane:
    return Plane.from_axes((0.0, 0.0, z), (1, 0, 0), (0, 1, 0))


class TestMeshSection:
    def test_box_gives_one_closed_rectangle(self) -> None:
        vertices, faces = box_mesh((40.0, 20.0, 10.0))
        chains = section.section(vertices, faces, horizontal(3.3), TOLERANCE)
        assert len(chains) == 1
        chain = chains[0]
        assert chain.closed
        assert chain.length == pytest.approx(120.0, rel=1e-6)
        assert np.allclose(chain.points.min(axis=0), (0.0, 0.0), atol=1e-9)
        assert np.allclose(chain.points.max(axis=0), (40.0, 20.0),
                           atol=1e-9)

    def test_points_are_in_the_plane_axes(self) -> None:
        vertices, faces = box_mesh((40.0, 20.0, 10.0))
        plane = Plane.from_axes((0.0, 5.0, 0.0), (1, 0, 0), (0, 0, 1))
        chain = section.section(vertices, faces, plane, TOLERANCE)[0]
        assert np.allclose(plane.to_2d(plane.to_3d(chain.points)),
                           chain.points)
        assert chain.length == pytest.approx(100.0, rel=1e-6)

    def test_cut_through_vertices(self) -> None:
        # Rows at exactly the cut height: vertices on the plane.
        vertices, faces = box_mesh((40.0, 20.0, 10.0), divisions=4)
        chains = section.section(vertices, faces, horizontal(5.0),
                                 TOLERANCE)
        assert len(chains) == 1 and chains[0].closed
        assert chains[0].length == pytest.approx(120.0, rel=1e-6)

    def test_open_mesh_gives_an_open_chain(self) -> None:
        outline = rounded_rectangle()
        vertices, faces = prism_mesh(outline)
        # Take a quarter of the walls away: a partial scan.
        keep = np.all(vertices[faces][:, :, 0] < 15.0, axis=1)
        chains = section.section(vertices, faces[keep], horizontal(7.0),
                                 TOLERANCE)
        assert len(chains) == 1
        assert not chains[0].closed

    def test_small_hole_is_bridged(self) -> None:
        vertices, faces = prism_mesh(rounded_rectangle(step=0.25))
        hole = np.flatnonzero(np.all(vertices[faces][:, :, 0] > 29.9,
                                     axis=1))[:2]
        faces = np.delete(faces, hole, axis=0)
        chains = section.section(vertices, faces, horizontal(19.9),
                                 TOLERANCE)
        assert len(chains) == 1 and chains[0].closed

    def test_plane_missing_the_scan(self) -> None:
        vertices, faces = box_mesh()
        with pytest.raises(SectionError):
            section.section(vertices, faces, horizontal(50.0), TOLERANCE)

    def test_offset_range(self) -> None:
        vertices, _ = box_mesh((40.0, 20.0, 10.0))
        assert section.offset_range(vertices, horizontal(2.0)) == (
            pytest.approx(-2.0), pytest.approx(8.0))


class TestCloudSection:
    def test_cloud_of_walls_gives_the_outline(self) -> None:
        rng = np.random.default_rng(3)
        outline = rounded_rectangle(step=0.5)
        heights = rng.uniform(0.0, 20.0, (len(outline), 40))
        points = np.vstack([np.column_stack((outline, heights[:, k]))
                            for k in range(40)])
        points += rng.normal(scale=0.02, size=points.shape)
        chains = section.section(points, None, horizontal(10.0), TOLERANCE)
        longest = chains[0]
        assert longest.closed
        expected = 2 * 18.0 + 2 * 48.0 + 2 * np.pi * 6.0
        # The walk zigzags a little across the band of points.
        assert expected <= longest.length <= 1.1 * expected
