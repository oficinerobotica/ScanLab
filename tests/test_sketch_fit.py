# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Lines, arcs, circles and splines fitted along section chains."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import pytest

from scanlab.core import sketch_fit
from scanlab.core.section import Chain
from scanlab.core.sketch_fit import Profile, ProfileError
from tests.shapes import rounded_rectangle

NOISE = 0.02  # mm, as a good scanner
TOLERANCE = 0.1  # mm
Points = npt.NDArray[np.float64]


def noisy(points: Points, seed: int = 0) -> Points:
    rng = np.random.default_rng(seed)
    return points + rng.normal(scale=NOISE, size=points.shape)


def rotated(points: Points, degrees: float) -> Points:
    a = np.radians(degrees)
    rotation = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return points @ rotation.T


def polyline(corners: list[tuple[float, float]], step: float = 0.25,
             closed: bool = False) -> Points:
    ring = corners + corners[:1] if closed else corners
    parts = []
    for a, b in zip(ring, ring[1:]):
        a_, b_ = np.array(a, float), np.array(b, float)
        count = max(2, int(np.linalg.norm(b_ - a_) / step))
        t = np.linspace(0.0, 1.0, count, endpoint=False)[:, None]
        parts.append(a_ + t * (b_ - a_))
    if not closed:
        parts.append(np.array([ring[-1]], float))
    return np.vstack(parts)


def kinds(profile: Profile) -> list[str]:
    return [e.kind for e in profile.elements]


def assert_ends_meet(profile: Profile) -> None:
    elements = profile.elements
    pairs = list(zip(elements, elements[1:]))
    if profile.closed and len(elements) > 1:
        pairs.append((elements[-1], elements[0]))
    for a, b in pairs:
        assert np.allclose(a.last, b.first, atol=1e-9)
    for e in elements:
        if e.kind == "arc":  # Sketcher's solver closes what is left
            for end in (e.first, e.last):
                assert np.linalg.norm(end - e.center) == pytest.approx(
                    e.radius, abs=3 * TOLERANCE)


class TestShapes:
    def test_rounded_rectangle(self) -> None:
        outline = noisy(rounded_rectangle(60.0, 30.0, 6.0))
        profile = sketch_fit.fit_profile(Chain(outline, True), TOLERANCE)
        assert sorted(kinds(profile)) == ["arc"] * 4 + ["line"] * 4
        for e in profile.elements:
            if e.kind == "arc":
                assert e.radius == pytest.approx(6.0, abs=0.15)
                assert abs(e.angles()[1]) == pytest.approx(np.pi / 2,
                                                           abs=0.05)
        assert profile.deviation <= 2 * TOLERANCE
        assert_ends_meet(profile)

    def test_rounded_rectangle_constraints(self) -> None:
        outline = noisy(rounded_rectangle(60.0, 30.0, 6.0), seed=1)
        profile = sketch_fit.fit_profile(Chain(outline, True), TOLERANCE)
        made = sketch_fit.constraints([profile])
        by_kind = [c.kind for c in made]
        assert by_kind.count("Tangent") == 8
        assert by_kind.count("Coincident") == 0
        assert by_kind.count("Horizontal") == 2
        assert by_kind.count("Vertical") == 2
        without_axes = sketch_fit.constraints([profile], axis_lines=False)
        assert {c.kind for c in without_axes} == {"Tangent"}

    def test_rotated_square_has_sharp_corners(self) -> None:
        square = rotated(polyline([(0, 0), (40, 0), (40, 40), (0, 40)],
                                  closed=True), 20.0)
        profile = sketch_fit.fit_profile(Chain(noisy(square), True),
                                         TOLERANCE)
        assert kinds(profile) == ["line"] * 4
        corners = {tuple(np.round(e.first, 1)) for e in profile.elements}
        expected = rotated(np.array([(0, 0), (40, 0), (40, 40), (0, 40)],
                                    float), 20.0)
        for corner in expected:
            assert min(np.linalg.norm(np.array(c) - corner)
                       for c in corners) < 0.1
        made = sketch_fit.constraints([profile])
        assert [c.kind for c in made] == ["Coincident"] * 4

    def test_circle(self) -> None:
        t = np.linspace(0.0, 2 * np.pi, 300, endpoint=False)
        ring = noisy(np.column_stack((5 + 10 * np.cos(t),
                                      -3 + 10 * np.sin(t))))
        profile = sketch_fit.fit_profile(Chain(ring, True), TOLERANCE)
        assert kinds(profile) == ["circle"]
        circle = profile.elements[0]
        assert circle.radius == pytest.approx(10.0, abs=0.01)
        assert np.allclose(circle.center, (5, -3), atol=0.01)
        assert sketch_fit.constraints([profile]) == []

    def test_open_l_shape(self) -> None:
        shape = polyline([(0, 30), (0, 0), (50, 0)])
        profile = sketch_fit.fit_profile(Chain(noisy(shape), False),
                                         TOLERANCE)
        assert kinds(profile) == ["line", "line"]
        assert np.allclose(profile.elements[0].last, (0, 0), atol=0.05)
        made = sketch_fit.constraints([profile])
        assert [c.kind for c in made] == ["Coincident", "Vertical",
                                          "Horizontal"]

    def test_free_form(self) -> None:
        # Arcs, a spline or both: within the tolerance, and few of them.
        x = np.linspace(0.0, 60.0, 400)
        wave = np.column_stack((x, 4 * np.sin(x / 6) + 2 * np.sin(x / 2.3)))
        profile = sketch_fit.fit_profile(Chain(noisy(wave), False),
                                         TOLERANCE)
        assert len(profile.elements) <= 16
        assert profile.deviation <= 2 * TOLERANCE
        assert profile.deviation <= 2 * TOLERANCE
        assert_ends_meet(profile)

    def test_line_then_tangent_arc(self) -> None:
        t = np.linspace(-np.pi / 2, np.pi / 2, 120)
        arc = np.column_stack((40 + 10 * np.cos(t), 10 + 10 * np.sin(t)))
        line = np.column_stack((np.linspace(0, 40, 160, endpoint=False),
                                np.zeros(160)))
        profile = sketch_fit.fit_profile(
            Chain(noisy(np.vstack((line, arc))), False), TOLERANCE)
        assert kinds(profile) == ["line", "arc"]
        made = sketch_fit.constraints([profile])
        assert [c.kind for c in made] == ["Tangent", "Horizontal"]
        assert profile.elements[1].ccw


class TestEdits:
    def profile(self) -> Profile:
        outline = noisy(rounded_rectangle(60.0, 30.0, 6.0), seed=2)
        return sketch_fit.fit_profile(Chain(outline, True), TOLERANCE)

    def test_arc_to_spline(self) -> None:
        profile = self.profile()
        arc = next(e for e in profile.elements if e.kind == "arc")
        sketch_fit.edit_kind(profile, arc.start, "spline", TOLERANCE)
        assert kinds(profile).count("spline") == 1
        assert_ends_meet(profile)
        made = sketch_fit.constraints([profile])
        assert [c.kind for c in made].count("Coincident") == 2

    def test_merge_with_next(self) -> None:
        profile = self.profile()
        first = profile.elements[0]
        before = len(profile.elements)
        sketch_fit.merge(profile, first.start, TOLERANCE)
        assert len(profile.elements) == before - 1
        assert profile.elements[0].start == first.start
        assert_ends_meet(profile)

    def test_bad_edits(self) -> None:
        profile = self.profile()
        with pytest.raises(ProfileError):
            sketch_fit.edit_kind(profile, 99999, "line", TOLERANCE)
        with pytest.raises(ProfileError):
            sketch_fit.merge(profile, profile.elements[-1].start, TOLERANCE)

    def test_copy_is_independent(self) -> None:
        profile = self.profile()
        copy = sketch_fit.copy_profile(profile)
        sketch_fit.merge(copy, copy.elements[0].start, TOLERANCE)
        assert len(copy.elements) == len(profile.elements) - 1


class TestFits:
    def test_circle_fit(self) -> None:
        t = np.linspace(0.3, 1.4, 40)
        points = np.column_stack((2 + 7 * np.cos(t), 1 + 7 * np.sin(t)))
        center, radius = sketch_fit.fit_circle(points)
        assert np.allclose(center, (2, 1))
        assert radius == pytest.approx(7.0)

    def test_circle_fit_of_a_line(self) -> None:
        with pytest.raises(ValueError):
            sketch_fit.fit_circle(np.column_stack((np.arange(10.0),
                                                   np.zeros(10))))

    def test_spline_ends_and_tolerance(self) -> None:
        x = np.linspace(0.0, 10.0, 100)
        points = np.column_stack((x, np.sin(x)))
        poles, knots = sketch_fit.fit_spline(points, 0.01)
        assert np.allclose(poles[0], points[0])
        assert np.allclose(poles[-1], points[-1])
        fitted = sketch_fit.bspline_points(poles, knots,
                                           np.linspace(0, 1, 7))
        assert np.allclose(fitted[0], points[0])
        assert np.allclose(fitted[-1], points[-1])
        assert len(poles) < 40
