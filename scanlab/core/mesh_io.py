# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Readers for scan files: STL, OBJ, PLY, 3MF, and point clouds.

Every reader returns a ``ScanData`` with coordinates as written in the
file. ``load`` picks the reader from the file extension; point cloud
formats live in ``pointcloud``.

STL stores each triangle with its own three corners: the corners are
merged ("welded") into shared vertices, which the proxy decimation and
smooth shading need. Polygons with more than three corners (OBJ, PLY) are
split into a fan of triangles.
"""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ElementTree
import zipfile
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from scanlab.core import pointcloud
from scanlab.core.scandata import ScanData
from scanlab.core.units import THREEMF_UNITS


class ScanFormatError(ValueError):
    """A file that can't be read as a scan."""


Reader = Callable[[Path], ScanData]


def load(path: str | Path) -> ScanData:
    """Read a scan file, choosing the reader from its extension."""
    file = Path(path)
    reader = READERS.get(file.suffix.lower())
    if reader is None:
        raise ScanFormatError(f"unsupported file type: {file.suffix}")
    try:
        scan = reader(file)
    except ScanFormatError:
        raise
    except (ValueError, IndexError, KeyError, struct.error) as error:
        raise ScanFormatError(f"{file.name}: {error}") from error
    if scan.point_count == 0:
        raise ScanFormatError(f"{file.name} holds no points")
    return scan


def format_name(path: str | Path) -> str:
    """Short name of a file's format ("STL", "PLY"...), from its extension."""
    return Path(path).suffix.lstrip(".").upper()


def file_filter(all_label: str = "Scans") -> str:
    """Filter string for a Qt file dialog, all formats first."""
    patterns = " ".join("*" + ext for ext in READERS)
    singles = ";;".join(
        f"{name} (*{ext})" for ext, name in FORMAT_LABELS.items()
    )
    return f"{all_label} ({patterns});;{singles}"


# ------------------------------------------------------------------ STL
_STL_RECORD = np.dtype(
    [("normal", "<f4", (3,)), ("corners", "<f4", (3, 3)), ("attr", "<u2")]
)
_STL_HEADER = 84
_STL_VERTEX = re.compile(
    rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", flags=re.IGNORECASE
)


def read_stl(path: Path) -> ScanData:
    """Binary or ASCII STL, corners welded into shared vertices."""
    data = path.read_bytes()
    if _is_binary_stl(data):
        count = struct.unpack_from("<I", data, 80)[0]
        records = np.frombuffer(
            data, dtype=_STL_RECORD, count=count, offset=_STL_HEADER
        )
        corners = records["corners"].reshape(-1, 3)
    else:
        found = _STL_VERTEX.findall(data)
        if len(found) % 3:
            raise ScanFormatError(f"{path.name}: incomplete triangle")
        corners = np.array(found, dtype=np.float64).reshape(-1, 3)
    vertices, faces = weld(corners)
    return ScanData(vertices, faces)


def _is_binary_stl(data: bytes) -> bool:
    if len(data) < _STL_HEADER:
        return False
    count = struct.unpack_from("<I", data, 80)[0]
    if _STL_HEADER + 50 * count == len(data):
        return True
    if data.lstrip()[:5].lower() == b"solid":
        return False
    raise ScanFormatError("binary STL with a wrong triangle count")


def weld(
    corners: npt.ArrayLike,
) -> tuple[npt.NDArray[np.float32], npt.NDArray[np.int32]]:
    """Shared vertices and triangles from a list of corners, 3 per triangle.

    Corners with exactly the same coordinates become one vertex; triangles
    left with two equal corners are dropped.
    """
    # + 0.0 turns -0.0 into 0.0, which compares equal but differs in bits.
    points = np.ascontiguousarray(corners, dtype=np.float32) + np.float32(0)
    keys = points.view(np.dtype((np.void, points.dtype.itemsize * 3)))
    _, first, inverse = np.unique(
        keys.ravel(), return_index=True, return_inverse=True
    )
    faces = inverse.reshape(-1, 3).astype(np.int32)
    return points[first], drop_degenerate(faces)


def drop_degenerate(faces: npt.NDArray[np.int32]) -> npt.NDArray[np.int32]:
    """``faces`` without triangles that use one vertex twice."""
    a, b, c = faces[:, 0], faces[:, 1], faces[:, 2]
    return faces[(a != b) & (b != c) & (a != c)]


def fan(polygons: Iterable[Sequence[int]]) -> npt.NDArray[np.int32]:
    """Triangles from polygons of 3 or more corners, as fans."""
    triangles = [
        (polygon[0], polygon[i], polygon[i + 1])
        for polygon in polygons
        for i in range(1, len(polygon) - 1)
    ]
    return np.array(triangles, dtype=np.int32).reshape(-1, 3)


# ------------------------------------------------------------------ OBJ
def read_obj(path: Path) -> ScanData:
    """Wavefront OBJ: vertices (with colours if every one has them), faces."""
    vertices: list[list[float]] = []
    colors: list[list[float]] = []
    polygons: list[list[int]] = []
    with path.open("rb") as file:
        for line in file:
            if line.startswith(b"v "):
                values = [float(v) for v in line.split()[1:7]]
                vertices.append(values[:3])
                if len(values) == 6:
                    colors.append(values[3:])
            elif line.startswith(b"f "):
                count = len(vertices)
                polygons.append(
                    [_obj_index(t, count) for t in line.split()[1:]]
                )
    rgb = None
    if colors and len(colors) == len(vertices):
        rgb = _colors_from_floats(np.array(colors))
    faces = fan(polygons) if polygons else None
    return ScanData(np.array(vertices).reshape(-1, 3), faces, rgb)


def _obj_index(token: bytes, count: int) -> int:
    """Zero-based vertex index of a face corner ("7", "7/2/7", "-1")."""
    index = int(token.split(b"/", 1)[0])
    return index - 1 if index > 0 else count + index


def _colors_from_floats(
    values: npt.NDArray[np.float64],
) -> npt.NDArray[np.uint8]:
    if values.max(initial=0.0) <= 1.0:
        values = values * 255.0
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ PLY
_PLY_TYPES = {
    "char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1",
    "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
    "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
    "float": "f4", "float32": "f4", "double": "f8", "float64": "f8",
}
_PLY_ENDIAN = {"binary_little_endian": "<", "binary_big_endian": ">"}
_PLY_COLORS = (
    ("red", "green", "blue"),
    ("r", "g", "b"),
    ("diffuse_red", "diffuse_green", "diffuse_blue"),
)
_PLY_FACE_LISTS = ("vertex_indices", "vertex_index")


class _PlyProperty:
    def __init__(self, words: list[str]) -> None:
        if words[1] == "list":
            self.name = words[4]
            self.count_type: str | None = _PLY_TYPES[words[2]]
            self.type = _PLY_TYPES[words[3]]
        else:
            self.name = words[2]
            self.count_type = None
            self.type = _PLY_TYPES[words[1]]


class _PlyElement:
    def __init__(self, name: str, count: int) -> None:
        self.name = name
        self.count = count
        self.properties: list[_PlyProperty] = []

    @property
    def has_lists(self) -> bool:
        return any(p.count_type for p in self.properties)


def read_ply(path: Path) -> ScanData:
    """PLY, ASCII or binary: vertices, colours, normals and faces."""
    data = path.read_bytes()
    form, elements, body = _ply_header(data)
    read = _read_ply_ascii if form == "ascii" else _read_ply_binary
    values = read(elements, body, _PLY_ENDIAN.get(form, "<"))
    vertex = values.get("vertex")
    if vertex is None:
        raise ScanFormatError(f"{path.name} has no vertex element")
    fields = vertex.dtype.names or ()
    if not {"x", "y", "z"} <= set(fields):
        raise ScanFormatError(f"{path.name}: vertices without x, y, z")
    vertices = np.column_stack([vertex[k] for k in "xyz"])
    normals = None
    if {"nx", "ny", "nz"} <= set(fields):
        normals = np.column_stack([vertex[k] for k in ("nx", "ny", "nz")])
    colors = None
    for names in _PLY_COLORS:
        if set(names) <= set(fields):
            rgb = np.column_stack([vertex[k] for k in names])
            colors = (
                rgb.astype(np.uint8)
                if rgb.dtype == np.uint8
                else _colors_from_floats(rgb.astype(np.float64))
            )
            break
    faces = values.get("face")
    return ScanData(vertices, faces, colors, normals)


def _ply_header(data: bytes) -> tuple[str, list[_PlyElement], bytes]:
    if not data.startswith(b"ply"):
        raise ScanFormatError("not a PLY file")
    end = re.search(rb"end_header[ \t]*\r?\n", data)
    if end is None:
        raise ScanFormatError("PLY header without end_header")
    form = ""
    elements: list[_PlyElement] = []
    for raw in data[: end.start()].decode("ascii", "replace").splitlines():
        words = raw.split()
        if not words:
            continue
        if words[0] == "format":
            form = words[1]
        elif words[0] == "element":
            elements.append(_PlyElement(words[1], int(words[2])))
        elif words[0] == "property" and elements:
            elements[-1].properties.append(_PlyProperty(words))
    if form != "ascii" and form not in _PLY_ENDIAN:
        raise ScanFormatError(f"unknown PLY format: {form!r}")
    return form, elements, data[end.end():]


def _scalar_dtype(element: _PlyElement, endian: str) -> np.dtype[np.void]:
    return np.dtype(
        [(p.name, endian + p.type) for p in element.properties]
    )


def _read_ply_binary(
    elements: list[_PlyElement], body: bytes, endian: str
) -> dict[str, npt.NDArray[Any]]:
    out: dict[str, npt.NDArray[Any]] = {}
    offset = 0
    for element in elements:
        if not element.has_lists:
            dtype = _scalar_dtype(element, endian)
            out[element.name] = np.frombuffer(
                body, dtype=dtype, count=element.count, offset=offset
            )
            offset += dtype.itemsize * element.count
            continue
        rows, offset = _ply_list_rows(element, body, offset, endian)
        faces = _ply_faces(element, rows)
        if element.name == "face" and faces is not None:
            out["face"] = faces
    return out


def _ply_list_rows(
    element: _PlyElement, body: bytes, offset: int, endian: str
) -> tuple[npt.NDArray[np.void], int]:
    """Rows of an element with list properties.

    Lists of 3 are tried first: the common case (triangles) is read in one
    go, anything else row by row.
    """
    fields = []
    for p in element.properties:
        if p.count_type:
            fields += [
                (p.name + "#", endian + p.count_type),
                (p.name, endian + p.type, (3,)),
            ]
        else:
            fields.append((p.name, endian + p.type))
    dtype = np.dtype(fields)
    end = offset + dtype.itemsize * element.count
    if end <= len(body):
        rows = np.frombuffer(
            body, dtype=dtype, count=element.count, offset=offset
        )
        counts = [rows[p.name + "#"] for p in element.properties
                  if p.count_type]
        if all((c == 3).all() for c in counts):
            return rows, end
    return _ply_list_rows_slow(element, body, offset, endian)


def _ply_list_rows_slow(
    element: _PlyElement, body: bytes, offset: int, endian: str
) -> tuple[npt.NDArray[np.void], int]:
    polygons: list[list[int]] = []
    face_list = _face_list_name(element)
    for _ in range(element.count):
        for p in element.properties:
            if p.count_type is None:
                offset += np.dtype(p.type).itemsize
                continue
            count_dtype = np.dtype(endian + p.count_type)
            count = int(np.frombuffer(body, count_dtype, 1, offset)[0])
            offset += count_dtype.itemsize
            item = np.dtype(endian + p.type)
            items = np.frombuffer(body, item, count, offset)
            offset += item.itemsize * count
            if p.name == face_list:
                polygons.append(items.astype(np.int64).tolist())
    return _polygon_rows(polygons, face_list), offset


def _polygon_rows(
    polygons: list[list[int]], name: str | None
) -> npt.NDArray[np.void]:
    """Faces already split into triangles, shaped like fast-path rows."""
    triangles = fan(polygons)
    rows = np.zeros(
        len(triangles), dtype=[(name or "vertex_indices", "<i4", (3,))]
    )
    rows[name or "vertex_indices"] = triangles
    return rows


def _face_list_name(element: _PlyElement) -> str | None:
    names = [p.name for p in element.properties if p.count_type]
    return next((n for n in _PLY_FACE_LISTS if n in names), None)


def _ply_faces(
    element: _PlyElement, rows: npt.NDArray[np.void]
) -> npt.NDArray[np.int32] | None:
    name = _face_list_name(element)
    if name is None or rows.dtype.names is None:
        return None
    return np.asarray(rows[name], dtype=np.int32).reshape(-1, 3)


def _read_ply_ascii(
    elements: list[_PlyElement], body: bytes, endian: str
) -> dict[str, npt.NDArray[Any]]:
    del endian  # ASCII has none
    lines = body.split(b"\n")
    out: dict[str, npt.NDArray[Any]] = {}
    row = 0
    for element in elements:
        chunk = lines[row: row + element.count]
        row += element.count
        if not element.has_lists:
            table = np.array(b" ".join(chunk).split(), dtype=np.float64)
            columns = len(element.properties)
            table = table.reshape(element.count, columns)
            values = np.zeros(element.count, _scalar_dtype(element, "<"))
            for i, p in enumerate(element.properties):
                values[p.name] = table[:, i]
            out[element.name] = values
        elif element.name == "face":
            faces = _ply_ascii_faces(element, chunk)
            if faces is not None:
                out["face"] = faces
    return out


def _ply_ascii_faces(
    element: _PlyElement, lines: list[bytes]
) -> npt.NDArray[np.int32] | None:
    name = _face_list_name(element)
    if name is None:
        return None
    polygons: list[list[int]] = []
    for line in lines:
        words = line.split()
        position = 0
        for p in element.properties:
            if p.count_type is None:
                position += 1
                continue
            count = int(words[position])
            items = [int(w) for w in words[position + 1: position + 1 + count]]
            position += 1 + count
            if p.name == name:
                polygons.append(items)
    return fan(polygons)


# ------------------------------------------------------------------ 3MF
_3MF_CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
_3MF_MODEL_TYPE = (
    "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel")
_3MF_DEFAULT_MODEL = "3D/3dmodel.model"


def read_3mf(path: Path) -> ScanData:
    """3MF: every build item's mesh, with its transform, and the unit."""
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read(_3mf_model_name(archive)))
    objects = {
        obj.get("id", ""): obj
        for obj in root.iter(_3MF_CORE + "object")
    }
    pieces: list[tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]] = []
    build = root.find(_3MF_CORE + "build")
    for item in [] if build is None else build.findall(_3MF_CORE + "item"):
        transform = _3mf_transform(item.get("transform"))
        _3mf_collect(objects, item.get("objectid", ""), transform, pieces, 0)
    if not pieces:
        raise ScanFormatError(f"{path.name}: no mesh in the build")
    vertices, faces = _concatenate(pieces)
    unit = THREEMF_UNITS.get(root.get("unit", "millimeter"), "mm")
    return ScanData(vertices, faces, unit=unit)


def _3mf_model_name(archive: zipfile.ZipFile) -> str:
    try:
        rels = ElementTree.fromstring(archive.read("_rels/.rels"))
    except KeyError:
        return _3MF_DEFAULT_MODEL
    for rel in rels:
        if rel.get("Type") == _3MF_MODEL_TYPE and rel.get("Target"):
            return str(rel.get("Target")).lstrip("/")
    return _3MF_DEFAULT_MODEL


#: Components may nest; a file that nests deeper than this is broken.
_3MF_MAX_DEPTH = 32


def _3mf_collect(
    objects: dict[str, ElementTree.Element],
    object_id: str,
    transform: npt.NDArray[np.float64],
    pieces: list[tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]],
    depth: int,
) -> None:
    obj = objects.get(object_id)
    if obj is None or depth > _3MF_MAX_DEPTH:
        raise ScanFormatError(f"3MF object {object_id!r} missing or cyclic")
    mesh = obj.find(_3MF_CORE + "mesh")
    if mesh is not None:
        vertices = np.array(
            [
                (float(v.get("x", 0)), float(v.get("y", 0)),
                 float(v.get("z", 0)))
                for v in mesh.iter(_3MF_CORE + "vertex")
            ]
        ).reshape(-1, 3)
        faces = np.array(
            [
                (int(t.get("v1", 0)), int(t.get("v2", 0)),
                 int(t.get("v3", 0)))
                for t in mesh.iter(_3MF_CORE + "triangle")
            ],
            dtype=np.int32,
        ).reshape(-1, 3)
        moved = vertices @ transform[:3, :3].T + transform[:3, 3]
        pieces.append((moved, faces))
    for component in obj.iter(_3MF_CORE + "component"):
        inner = transform @ _3mf_transform(component.get("transform"))
        _3mf_collect(
            objects, component.get("objectid", ""), inner, pieces, depth + 1
        )


def _3mf_transform(text: str | None) -> npt.NDArray[np.float64]:
    """4x4 column-vector matrix from 3MF's 12 numbers (row-vector form)."""
    matrix = np.eye(4)
    if text:
        m = np.array(text.split(), dtype=np.float64).reshape(4, 3)
        matrix[:3, :3] = m[:3].T
        matrix[:3, 3] = m[3]
    return matrix


def _concatenate(
    pieces: list[tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]],
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.int32]]:
    offsets = np.cumsum([0] + [len(v) for v, _ in pieces[:-1]])
    vertices = np.concatenate([v for v, _ in pieces])
    faces = np.concatenate([f + o for (_, f), o in zip(pieces, offsets)])
    return vertices, faces.astype(np.int32)


# ---------------------------------------------------------------- tables
READERS: dict[str, Reader] = {
    ".stl": read_stl,
    ".obj": read_obj,
    ".ply": read_ply,
    ".3mf": read_3mf,
    ".xyz": pointcloud.read_xyz,
    ".asc": pointcloud.read_xyz,
    ".pts": pointcloud.read_pts,
}

FORMAT_LABELS: dict[str, str] = {
    ".stl": "STL",
    ".obj": "Wavefront OBJ",
    ".ply": "PLY",
    ".3mf": "3MF",
    ".xyz": "XYZ point cloud",
    ".asc": "ASCII point cloud",
    ".pts": "PTS point cloud",
}
