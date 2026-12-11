# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Length units of scan files, and a guess when the file doesn't say.

Only 3MF declares its unit. STL, OBJ, PLY and point clouds are bare
numbers: most scanner software writes millimetres, some writes metres.
A part measured in metres is a few units across at most, so a small
bounding box is taken for metres; anything else for millimetres. The
import panel shows the guess and lets the user change it.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Millimetres in one unit, in the order the import panel offers them.
UNITS: dict[str, float] = {
    "um": 0.001,
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "ft": 304.8,
}

#: How the 3MF specification spells each unit.
THREEMF_UNITS: dict[str, str] = {
    "micron": "um",
    "millimeter": "mm",
    "centimeter": "cm",
    "meter": "m",
    "inch": "in",
    "foot": "ft",
}

DEFAULT_UNIT = "mm"

#: Largest bounding box edge, in file units, still taken for metres.
#: A scanned part of 3 mm is rare; a scanned part of 3 m is a large one.
METRE_GUESS_LIMIT = 3.0


@dataclass(frozen=True)
class UnitGuess:
    """The unit to use, and where it comes from (declared/guessed)."""

    unit: str
    source: str  #: "declared" by the file, or "guessed" from its size


def factor(unit: str) -> float:
    """Millimetres in one ``unit``."""
    try:
        return UNITS[unit]
    except KeyError:
        raise ValueError(f"unknown unit: {unit!r}") from None


def detect(declared: str | None, largest_extent: float) -> UnitGuess:
    """The unit of a file: the one it declares, else a guess from its size."""
    if declared in UNITS:
        return UnitGuess(declared, "declared")
    if 0.0 < largest_extent < METRE_GUESS_LIMIT:
        return UnitGuess("m", "guessed")
    return UnitGuess(DEFAULT_UNIT, "guessed")
