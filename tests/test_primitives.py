# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Fits of planes, cylinders, spheres and cones, and standard values.

Every shape is sampled in its own coordinates, noised as a scanner
would, mixed with points of a neighbouring flat face (what a brush
catches past an edge), and moved somewhere at random. The fit must find
the shape and ignore the face.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import pytest

from scanlab.core import geometry, primitives, standards
from scanlab.core.fitting import FitError
from tests.shapes import random_rotation

NOISE = 0.02  # mm
TOLERANCE = 0.08  # mm
Points = npt.NDArray[np.float64]


def placed(points: Points, seed: int) -> tuple[Points, Points]:
    """``points`` noised and moved; the move as a 4x4 matrix."""
    rng = np.random.default_rng(seed)
    move = geometry.rigid(random_rotation(seed), rng.uniform(-200, 200, 3))
    noisy = points + rng.normal(scale=NOISE, size=points.shape)
    return geometry.apply(move, noisy), move


def flat_patch(count: int, seed: int, z: float = 0.0) -> Points:
    rng = np.random.default_rng(seed + 100)
    return np.column_stack([rng.uniform(-15, 15, count),
                            rng.uniform(-15, 15, count),
                            np.full(count, z)])


def cylinder(radius: float, height: float, sweep: float, count: int,
             seed: int) -> Points:
    rng = np.random.default_rng(seed)
    t = rng.uniform(0.0, np.radians(sweep), count)
    z = rng.uniform(0.0, height, count)
    return np.column_stack([radius * np.cos(t), radius * np.sin(t), z])


def same_direction(a: Points, b: Points, degrees: float = 0.2) -> bool:
    return bool(abs(np.dot(geometry.unit(a), geometry.unit(b)))
                > np.cos(np.radians(degrees)))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_plane_ignores_the_wall_next_to_it(seed: int) -> None:
    wall = cylinder(30.0, 8.0, 40.0, 1500, seed)  # a curved wall...
    wall[:, 2] += 0.5  # ...past a small fillet
    points, move = placed(np.vstack([flat_patch(6000, seed), wall]), seed)
    fit = primitives.fit("plane", points, TOLERANCE, seed=seed)
    assert same_direction(fit.axis, move[:3, 2])
    assert fit.inliers >= 6000 * 0.97
    assert fit.rms == pytest.approx(NOISE, rel=0.3)
    # The rectangle of the patch, about 30 x 30 mm.
    a0, a1, b0, b1 = fit.extent
    assert 25.0 < a1 - a0 < 45.0 and 25.0 < b1 - b0 < 45.0


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_cylinder_from_a_partial_hole(seed: int) -> None:
    shape = cylinder(6.0, 12.0, 160.0, 8000, seed)  # less than half
    points, move = placed(np.vstack([shape, flat_patch(3000, seed)]), seed)
    fit = primitives.fit("cylinder", points, TOLERANCE, seed=seed)
    assert fit.radius == pytest.approx(6.0, abs=0.02)
    assert same_direction(fit.axis, move[:3, 2])
    off_axis = (move[:3, 3] - fit.point) - (
        (move[:3, 3] - fit.point) @ fit.axis) * fit.axis
    assert np.linalg.norm(off_axis) < 0.05
    assert fit.span[1] - fit.span[0] == pytest.approx(12.0, abs=0.5)
    assert fit.inliers >= 8000 * 0.97


@pytest.mark.parametrize("seed", [1, 2])
def test_sphere_from_a_cap(seed: int) -> None:
    rng = np.random.default_rng(seed)
    u = rng.normal(size=(9000, 3))
    u /= np.linalg.norm(u, axis=1)[:, None]
    cap = 8.0 * u[u[:, 2] > 0.5]
    points, move = placed(np.vstack([cap, flat_patch(1500, seed, 4.0)]),
                          seed)
    fit = primitives.fit("sphere", points, TOLERANCE, seed=seed)
    assert fit.radius == pytest.approx(8.0, abs=0.03)
    assert np.allclose(fit.point, move[:3, 3], atol=0.05)


@pytest.mark.parametrize("seed", [1, 2])
def test_cone_countersink(seed: int) -> None:
    rng = np.random.default_rng(seed)
    h = rng.uniform(4.0, 10.0, 8000)
    t = rng.uniform(0.0, 2 * np.pi, 8000)
    r = h * np.tan(np.radians(45.0))  # a 90° countersink
    cone = np.column_stack([r * np.cos(t), r * np.sin(t), h])
    points, move = placed(np.vstack([cone, flat_patch(2000, seed, 10.0)]),
                          seed)
    fit = primitives.fit("cone", points, TOLERANCE, seed=seed)
    assert np.degrees(fit.angle) == pytest.approx(45.0, abs=0.2)
    assert np.allclose(fit.point, move[:3, 3], atol=0.1)
    assert same_direction(fit.axis, move[:3, 2])
    assert fit.axis @ move[:3, 2] > 0  # from the apex into the cone
    assert fit.span[0] == pytest.approx(4.0, abs=0.3)
    assert fit.span[1] == pytest.approx(10.0, abs=0.3)


def test_fit_is_repeatable() -> None:
    points, _ = placed(cylinder(5.0, 10.0, 200.0, 4000, 7), 7)
    first = primitives.fit("cylinder", points, TOLERANCE)
    second = primitives.fit("cylinder", points, TOLERANCE)
    assert first.radius == second.radius
    assert np.array_equal(first.axis, second.axis)


def test_least_squares_without_outliers() -> None:
    points, _ = placed(cylinder(5.0, 10.0, 270.0, 3000, 4), 4)
    fit = primitives.fit_all("cylinder", points)
    assert fit.radius == pytest.approx(5.0, abs=0.01)
    assert fit.inliers == fit.total


def test_distances_match_the_shape() -> None:
    fit = primitives.Primitive("cylinder", np.zeros(3),
                               np.array([0.0, 0.0, 1.0]), radius=2.0)
    d = fit.distances([[2.0, 0.0, 5.0], [0.0, 3.0, -1.0], [0.0, 0.0, 0.0]])
    assert np.allclose(d, [0.0, 1.0, 2.0])


def test_errors() -> None:
    with pytest.raises(FitError):
        primitives.fit("cylinder", np.zeros((3, 3)), TOLERANCE)
    with pytest.raises(FitError):
        primitives.fit("torus", np.zeros((30, 3)), TOLERANCE)
    with pytest.raises(FitError):
        primitives.fit("plane", np.random.default_rng(0).normal(
            size=(30, 3)), 0.0)


def test_estimated_normals() -> None:
    points = flat_patch(500, 0)
    normals = primitives.estimate_normals(points)
    assert np.allclose(np.abs(normals[:, 2]), 1.0, atol=1e-6)


# ------------------------------------------------------------ standards
@pytest.mark.parametrize("measured, expected, label", [
    (12.04, 12.0, "12"),
    (5.97, 6.0, "6"),
    (2.52, 2.5, "2.5"),
    (47.8, 48.0, "48"),
    (12.70, 12.7, "1/2 in"),
    (19.05, 19.05, "3/4 in"),
    (31.77, 31.75, "1 1/4 in"),
])
def test_round_length(measured: float, expected: float, label: str) -> None:
    rounded = standards.round_length(measured)
    assert rounded.used
    assert rounded.value == pytest.approx(expected)
    assert rounded.label == label


def test_round_length_keeps_odd_sizes() -> None:
    rounded = standards.round_length(12.3)
    assert rounded.value == pytest.approx(12.5)
    far = standards.round_length(12.3, limit=0.1)
    assert not far.used and far.value == 12.3


@pytest.mark.parametrize("measured, expected", [
    (89.4, 90.0), (81.2, 82.0), (117.5, 118.0), (73.4, 73.0)])
def test_round_angle(measured: float, expected: float) -> None:
    rounded = standards.round_angle(measured)
    assert rounded.used and rounded.value == expected
