# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Sections placed in the document, and the user's edits replayed."""

from __future__ import annotations

import numpy as np
import pytest

from scanlab.core import geometry
from scanlab.features import SectionSketch as ss  # noqa: N813
from scanlab.features.SectionSketch import SectionSketchError, Settings
from tests.shapes import prism_mesh, random_rotation, rounded_rectangle

TOLERANCE = 0.1


def placed_prism() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A rounded-rectangle prism standing in the document at (10, -5),
    30 <= z <= 50, stored in scan coordinates that its placement (a
    rotation and a move) brings back there."""
    vertices, faces = prism_mesh(rounded_rectangle(60.0, 30.0, 6.0))
    in_document = vertices + (10.0, -5.0, 30.0)
    placement = geometry.rigid(random_rotation(4), (3.0, 7.0, -11.0))
    local = geometry.apply(geometry.invert_rigid(placement), in_document)
    return local, faces, placement


class TestPlanes:
    @pytest.mark.parametrize("plane, axis", [("XY", 2), ("XZ", 1),
                                             ("YZ", 0)])
    def test_offset_is_the_left_out_coordinate(self, plane: str,
                                               axis: int) -> None:
        frame = ss.frame_at(Settings(plane=plane, offset=7.5))
        assert frame[axis, 3] == pytest.approx(7.5)
        assert np.allclose(np.delete(frame[:3, 3], axis), 0.0)
        assert geometry.is_rigid(frame)

    def test_datum_needs_a_datum(self) -> None:
        with pytest.raises(SectionSketchError):
            ss.frame_at(Settings(plane="Datum"))

    def test_datum_offset_along_its_normal(self) -> None:
        datum = geometry.rigid(random_rotation(2), (1.0, 2.0, 3.0))
        frame = ss.frame_at(Settings(plane="Datum", offset=4.0), datum)
        assert np.allclose(frame[:3, 3], datum[:3, 3] + 4.0 * datum[:3, 2])

    def test_offset_range_in_document_coordinates(self) -> None:
        local, _, placement = placed_prism()
        low, high = ss.offset_range(local, Settings(plane="XY"), placement)
        assert low == pytest.approx(30.0, abs=1e-6)
        assert high == pytest.approx(50.0, abs=1e-6)
        low, high = ss.offset_range(local, Settings(plane="XZ"), placement)
        assert (low, high) == (pytest.approx(-20.0), pytest.approx(10.0))


class TestCompute:
    def test_section_in_sketch_coordinates(self) -> None:
        local, faces, placement = placed_prism()
        settings = Settings(plane="XY", offset=40.0, tolerance=TOLERANCE)
        result = ss.compute(local, faces, settings, placement)
        assert ss.counts_text(result) == {"line": 4, "arc": 4, "circle": 0,
                                          "spline": 0, "profiles": 1}
        # Sketch X and Y are the document's: the outline is centred on
        # the scan's (10, -5).
        ends = np.array([e.first for e in result.elements])
        assert np.allclose(ends.min(axis=0), (-20.0, -20.0), atol=0.2)
        assert np.allclose(ends.max(axis=0), (40.0, 10.0), atol=0.2)

    def test_edits_are_replayed(self) -> None:
        local, faces, placement = placed_prism()
        settings = Settings(plane="XY", offset=40.0, tolerance=TOLERANCE)
        first = ss.compute(local, faces, settings, placement)
        arc = next(e for e in first.elements if e.kind == "arc")
        settings.edits = [
            {"op": "kind", "profile": 0, "start": arc.start,
             "kind": "spline"},
            {"op": "merge", "profile": 0, "start": 99999},
        ]
        again = ss.compute(local, faces, settings, placement)
        assert ss.counts_text(again)["spline"] == 1
        assert again.skipped_edits == 1

    def test_plane_off_the_scan(self) -> None:
        local, faces, placement = placed_prism()
        with pytest.raises(SectionSketchError):
            ss.compute(local, faces, Settings(offset=100.0), placement)

    def test_point_positions_of_a_clockwise_arc(self) -> None:
        local, faces, placement = placed_prism()
        result = ss.compute(local, faces, Settings(
            plane="XY", offset=40.0, tolerance=TOLERANCE), placement)
        arc = next(e for e in result.elements if e.kind == "arc")
        assert ss.point_pos(arc, True) == (ss.END if arc.ccw else ss.START)
        arc.ccw = not arc.ccw
        assert ss.point_pos(arc, True) == (ss.END if arc.ccw else ss.START)

    def test_label(self) -> None:
        assert ss.label_for(Settings(plane="XZ", offset=-3.0)) == (
            "Section XZ -3.00")
        assert ss.label_for(Settings(plane="Datum", offset=1.0),
                            "Fit datum") == "Section Fit datum +1.00"
