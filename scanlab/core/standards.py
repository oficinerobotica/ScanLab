# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Rounding fitted sizes to the values a designer would have drawn.

A scanned hole of 12.04 mm was most likely drawn as 12 mm. The rounding
picks the nearest of:

* metric sizes on a step that grows with the size: 0.1 mm under 3 mm,
  0.5 mm under 30 mm, 1 mm under 200 mm, 5 mm above;
* inch sizes in sixteenths (and thirty-seconds under one inch), when one
  is clearly closer than the metric value: parts from the US;
* for cones, the usual included angles (countersinks, centres, tapers),
  else a whole degree.

A value is only rounded when the rounded one is within ``limit`` of it
(by default 2 % of the value): a 12.4 mm hole is not called 12 mm.
"""

from __future__ import annotations

from dataclasses import dataclass

INCH = 25.4
#: Included angles of countersinks, centre holes and common tapers.
STANDARD_ANGLES = (30.0, 45.0, 60.0, 82.0, 90.0, 100.0, 118.0, 120.0)
#: How much closer an inch size must be to win over the metric one.
INCH_PREFERENCE = 0.25
#: Default largest change, as a share of the value.
RELATIVE_LIMIT = 0.02
#: Largest change of a cone's included angle, in degrees.
ANGLE_LIMIT = 1.5


@dataclass(frozen=True)
class Rounded:
    """A value, its rounded form, and whether the rounding was used."""

    measured: float
    value: float
    label: str  #: the rounded value as written ("12", "1/2 in", "90°")
    used: bool


def metric_step(size: float) -> float:
    """The rounding step for a metric size in millimetres."""
    if size < 3.0:
        return 0.1
    if size < 30.0:
        return 0.5
    if size < 200.0:
        return 1.0
    return 5.0


def round_length(
    value: float, limit: float | None = None
) -> Rounded:
    """``value`` (mm) rounded to a standard metric or inch size."""
    limit = RELATIVE_LIMIT * abs(value) if limit is None else limit
    step = metric_step(abs(value))
    metric = round(value / step) * step
    best, label = metric, _mm(metric)
    fraction = 32 if abs(value) < INCH else 16
    inches = round(value / INCH * fraction) / fraction
    imperial = inches * INCH
    if abs(imperial - value) < INCH_PREFERENCE * abs(metric - value):
        best, label = imperial, _inch(inches, fraction)
    used = abs(best - value) <= limit and best != 0.0
    return Rounded(value, best if used else value, label, used)


def round_angle(included: float) -> Rounded:
    """A cone's included angle (degrees) rounded to a standard one."""
    nearest = min(STANDARD_ANGLES, key=lambda a: abs(a - included))
    if abs(nearest - included) > ANGLE_LIMIT:
        nearest = float(round(included))
    used = abs(nearest - included) <= ANGLE_LIMIT
    return Rounded(included, nearest if used else included,
                   f"{nearest:g}°", used)


def _mm(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _inch(inches: float, fraction: int) -> str:
    whole = int(inches)
    rest = round((inches - whole) * fraction)
    denominator = fraction
    while rest and rest % 2 == 0:
        rest //= 2
        denominator //= 2
    if rest == 0:
        return f"{whole} in"
    if whole == 0:
        return f"{rest}/{denominator} in"
    return f"{whole} {rest}/{denominator} in"
