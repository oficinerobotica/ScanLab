# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Point clouds written as text: XYZ (and ASC) and PTS.

These files are tables of numbers, one point per line. What the columns
after x, y, z mean depends on the program that wrote them, so it is
read from the values:

* 3 columns: x y z
* 4: x y z intensity (intensity is not kept)
* 6: x y z and either a normal (unit length, may be negative) or a colour
* 7: x y z intensity r g b (PTS from Leica and most scanner software)
* 9: x y z, a colour and a normal, in either order

A PTS file starts with the number of points; header and comment lines
in any file are skipped.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import numpy.typing as npt

from scanlab.core.scandata import ScanData

Table = npt.NDArray[np.float64]

#: First characters of a line that holds numbers.
_NUMERIC_START = frozenset("0123456789+-.")
#: How far a normal's length may be from 1 and still be taken for one.
_NORMAL_TOLERANCE = 0.02


def read_xyz(path: Path) -> ScanData:
    """XYZ or ASC text point cloud."""
    return cloud_from_table(read_table(path))


def read_pts(path: Path) -> ScanData:
    """PTS point cloud (count on the first line, then x y z i r g b)."""
    return cloud_from_table(read_table(path))


def read_table(path: Path) -> Table:
    """The rows of numbers in a text file, as one 2D array.

    Commas, semicolons and tabs separate values as spaces do. The column
    count is the one most lines have; lines with another count (headers,
    the point count of PTS) are skipped.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    for separator in (",", ";", "\t"):
        text = text.replace(separator, " ")
    lines = [
        line for line in text.splitlines()
        if line.lstrip()[:1] in _NUMERIC_START and line.strip()
    ]
    if not lines:
        return np.zeros((0, 3))
    columns = _usual_column_count(lines)
    if any(len(line.split()) != columns for line in (lines[0], lines[-1])):
        lines = [line for line in lines if len(line.split()) == columns]
    values = np.array(" ".join(lines).split(), dtype=np.float64)
    if values.size % columns:
        lines = [line for line in lines if len(line.split()) == columns]
        values = np.array(" ".join(lines).split(), dtype=np.float64)
    return values.reshape(-1, columns)


def _usual_column_count(lines: list[str], sample: int = 50) -> int:
    counts = [len(line.split()) for line in lines[:sample]]
    return max(set(counts), key=counts.count)


def cloud_from_table(table: Table) -> ScanData:
    """A point cloud from a table of numbers (see the module docstring)."""
    if table.ndim != 2 or table.shape[1] < 3:
        raise ValueError("a point cloud needs at least x, y and z columns")
    points = table[:, :3]
    extra = table[:, 3:]
    colors = normals = None
    if extra.shape[1] == 3:
        if _looks_like_normals(extra):
            normals = extra
        else:
            colors = _to_colors(extra)
    elif extra.shape[1] == 4:
        colors = _to_colors(extra[:, 1:])
    elif extra.shape[1] == 6:
        first, second = extra[:, :3], extra[:, 3:]
        if _looks_like_normals(second):
            colors, normals = _to_colors(first), second
        elif _looks_like_normals(first):
            normals, colors = first, _to_colors(second)
    return ScanData(points, None, colors, normals)


def _looks_like_normals(values: Table) -> bool:
    lengths = np.linalg.norm(values, axis=1)
    return bool(np.all(np.abs(lengths - 1.0) < _NORMAL_TOLERANCE))


def _to_colors(values: Table) -> npt.NDArray[np.uint8] | None:
    if values.min(initial=0.0) < 0.0 or values.max(initial=0.0) > 255.0:
        return None
    if values.max(initial=0.0) <= 1.0:
        values = values * 255.0
    return np.rint(values).astype(np.uint8)


def subsample(count: int, target: int, seed: int = 0) -> npt.NDArray[np.int64]:
    """Sorted indices of ``target`` of ``count`` points, always the same."""
    if count <= target:
        return np.arange(count)
    rng = np.random.default_rng(seed)
    return np.sort(rng.choice(count, size=target, replace=False))
