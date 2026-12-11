# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Least-squares fits of simple shapes to points.

Release 0.1 needs the plane and the line, for the 3-2-1 alignment. The
cylinder, sphere and cone (with RANSAC against outliers) join them in 0.2.

Both fits use the singular value decomposition of the centred points: the
direction of least spread is a plane's normal, the direction of most
spread a line's direction. Too few points, or points that don't define the
shape (all on a line, for a plane), raise ``FitError``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

Vector = npt.NDArray[np.float64]

#: Ratio of singular values under which the points are taken as degenerate.
DEGENERATE_RATIO = 1e-6


class FitError(ValueError):
    """Points that don't define the shape asked for."""


@dataclass(frozen=True)
class PlaneFit:
    """A plane through ``point`` with unit ``normal``, and how well it fits."""

    point: Vector
    normal: Vector
    rms: float  #: root mean square distance of the points
    flatness: float  #: distance between the farthest points on each side
    count: int


@dataclass(frozen=True)
class LineFit:
    """A line through ``point`` along unit ``direction``, and its fit."""

    point: Vector
    direction: Vector
    rms: float
    count: int


def _centred(points: npt.ArrayLike, minimum: int) -> tuple[Vector, Vector]:
    p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(p) < minimum:
        raise FitError(f"at least {minimum} points are needed")
    center = p.mean(axis=0)
    return p - center, center


def fit_plane(points: npt.ArrayLike) -> PlaneFit:
    """Best plane through ``points``."""
    centred, center = _centred(points, 3)
    _, singular, axes = np.linalg.svd(centred, full_matrices=False)
    if singular[1] <= singular[0] * DEGENERATE_RATIO:
        raise FitError("the points lie on a line")
    normal = axes[2]
    distances = centred @ normal
    return PlaneFit(
        center,
        normal,
        float(np.sqrt(np.mean(distances**2))),
        float(distances.max() - distances.min()),
        len(centred),
    )


def fit_line(points: npt.ArrayLike) -> LineFit:
    """Best line through ``points``."""
    centred, center = _centred(points, 2)
    _, singular, axes = np.linalg.svd(centred, full_matrices=False)
    if singular[0] == 0.0:
        raise FitError("the points are all the same")
    direction = axes[0]
    off_line = centred - np.outer(centred @ direction, direction)
    return LineFit(
        center,
        direction,
        float(np.sqrt(np.mean(np.sum(off_line**2, axis=1)))),
        len(centred),
    )
