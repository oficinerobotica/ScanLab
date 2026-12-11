# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""A scan in memory, and how it is kept inside a FreeCAD document.

A scan is a set of vertices, with triangles when it is a mesh and without
them when it is a point cloud. Colours and normals come along when the file
has them. Coordinates are kept in the units of the file: the document
object applies units and scale on top (see ``units``), so changing them
never needs the file again.

The archive is a plain ``.npz`` file (numpy's own format, no pickle) that
the document object stores with ``App::PropertyFileIncluded``. It is not
compressed: FreeCAD compresses the whole ``.FCStd`` already.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import numpy as np
import numpy.typing as npt

# Any array is accepted; ScanData stores float32 vertices and normals,
# int32 faces and uint8 colours.
Vertices = npt.NDArray[Any]
Faces = npt.NDArray[Any]
Colors = npt.NDArray[Any]

#: Bumped when the archive layout changes in a way old readers can't read.
ARCHIVE_VERSION = 1


class ScanDataError(ValueError):
    """Arrays that don't make a valid scan."""


@dataclass(eq=False)
class ScanData:
    """Vertices (N, 3), and triangles (M, 3) when the scan is a mesh."""

    vertices: Vertices
    faces: Faces | None = None
    colors: Colors | None = None
    normals: Vertices | None = None
    unit: str | None = None  #: unit the file declares (3MF), else None

    def __post_init__(self) -> None:
        self.vertices = _as_points(self.vertices, "vertices")
        count = len(self.vertices)
        if self.faces is not None:
            self.faces = np.ascontiguousarray(self.faces, dtype=np.int32)
            if self.faces.ndim != 2 or self.faces.shape[1] != 3:
                raise ScanDataError("faces must be an (M, 3) array")
            if len(self.faces) == 0:
                self.faces = None
            elif self.faces.min() < 0 or self.faces.max() >= count:
                raise ScanDataError("a face refers to a missing vertex")
        if self.colors is not None:
            self.colors = np.ascontiguousarray(self.colors, dtype=np.uint8)
            if self.colors.shape != (count, 3):
                raise ScanDataError("colors must be an (N, 3) array")
        if self.normals is not None:
            self.normals = _as_points(self.normals, "normals")
            if len(self.normals) != count:
                raise ScanDataError("normals must be an (N, 3) array")

    @property
    def is_mesh(self) -> bool:
        """True for a triangle mesh, False for a point cloud."""
        return self.faces is not None

    @property
    def point_count(self) -> int:
        """Number of vertices."""
        return int(len(self.vertices))

    @property
    def triangle_count(self) -> int:
        """Number of triangles (0 for a point cloud)."""
        return 0 if self.faces is None else int(len(self.faces))

    def bounds(
        self,
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """(minimum corner, maximum corner) of the vertices."""
        if self.point_count == 0:
            zero = np.zeros(3)
            return zero, zero.copy()
        v = self.vertices
        return v.min(axis=0).astype(np.float64), v.max(axis=0).astype(
            np.float64
        )

    def size(self) -> npt.NDArray[np.float64]:
        """Edge lengths of the bounding box."""
        low, high = self.bounds()
        return high - low

    def scaled(self, factor: float) -> ScanData:
        """A copy with every coordinate multiplied by ``factor``."""
        if factor == 1.0:
            return self
        return ScanData(
            (self.vertices * np.float32(factor)).astype(np.float32),
            self.faces,
            self.colors,
            self.normals,
            self.unit,
        )


def _as_points(array: npt.ArrayLike, name: str) -> Vertices:
    points = np.ascontiguousarray(array, dtype=np.float32)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ScanDataError(f"{name} must be an (N, 3) array")
    if not np.isfinite(points).all():
        raise ScanDataError(f"{name} contain NaN or infinite values")
    return points


# --------------------------------------------------------------- archive
_FIELDS = ("vertices", "faces", "colors", "normals")


def save_archive(
    target: str | Path | IO[bytes],
    scan: ScanData,
    proxy: ScanData | None = None,
    proxy_budget: int = 0,
) -> None:
    """Write ``scan`` (and its navigation proxy) to an ``.npz`` archive."""
    arrays: dict[str, npt.NDArray[np.generic]] = {
        "version": np.array(ARCHIVE_VERSION),
        "unit": np.array(scan.unit or ""),
        "proxy_budget": np.array(proxy_budget),
    }
    for name in _FIELDS:
        value = getattr(scan, name)
        if value is not None:
            arrays[name] = value
        if proxy is not None and getattr(proxy, name) is not None:
            arrays["proxy_" + name] = getattr(proxy, name)
    np.savez(target, **arrays)  # type: ignore[arg-type]


def load_archive(
    source: str | Path | IO[bytes],
) -> tuple[ScanData, ScanData | None, int]:
    """(scan, proxy or None, budget the proxy was made for) from an archive."""
    with np.load(source, allow_pickle=False) as data:
        version = int(data["version"]) if "version" in data else 1
        if version > ARCHIVE_VERSION:
            raise ScanDataError(
                f"archive version {version} is newer than this ScanLab"
            )

        def part(prefix: str) -> ScanData | None:
            if prefix + "vertices" not in data:
                return None
            fields = {
                name: data[prefix + name] if prefix + name in data else None
                for name in _FIELDS
            }
            return ScanData(**fields)  # type: ignore[arg-type]

        scan = part("")
        if scan is None:
            raise ScanDataError("the archive holds no vertices")
        if "unit" in data:
            scan.unit = str(data["unit"]) or None
        budget = int(data["proxy_budget"]) if "proxy_budget" in data else 0
        return scan, part("proxy_"), budget
