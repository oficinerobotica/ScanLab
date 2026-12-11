# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Reading every supported file format, written here by hand."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import numpy as np
import pytest

from scanlab.core import mesh_io
from scanlab.core.mesh_io import ScanFormatError

TETRA_VERTICES = np.array(
    [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)], dtype=np.float32
)
TETRA_FACES = np.array([(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)])


def same_triangles(
    scan: mesh_io.ScanData,
) -> set[frozenset[tuple[float, ...]]]:
    """The triangles of ``scan`` as sets of corner coordinates."""
    assert scan.faces is not None
    return {
        frozenset(tuple(map(float, scan.vertices[i])) for i in face)
        for face in scan.faces
    }


EXPECTED = {
    frozenset(tuple(map(float, TETRA_VERTICES[i])) for i in face)
    for face in TETRA_FACES
}


def write_binary_stl(path: Path) -> None:
    with path.open("wb") as f:
        f.write(b"\0" * 80 + struct.pack("<I", len(TETRA_FACES)))
        for face in TETRA_FACES:
            f.write(struct.pack("<3f", 0, 0, 0))
            for i in face:
                f.write(struct.pack("<3f", *TETRA_VERTICES[i]))
            f.write(b"\0\0")


def test_binary_stl_is_welded(tmp_path: Path) -> None:
    path = tmp_path / "t.stl"
    write_binary_stl(path)
    scan = mesh_io.load(path)
    assert scan.point_count == 4
    assert scan.triangle_count == 4
    assert same_triangles(scan) == EXPECTED


def test_binary_stl_whose_header_starts_with_solid(tmp_path: Path) -> None:
    path = tmp_path / "t.stl"
    write_binary_stl(path)
    data = bytearray(path.read_bytes())
    data[:5] = b"solid"
    path.write_bytes(bytes(data))
    assert mesh_io.load(path).triangle_count == 4


def test_ascii_stl(tmp_path: Path) -> None:
    lines = ["solid t"]
    for face in TETRA_FACES:
        lines += ["facet normal 0 0 0", "outer loop"]
        lines += ["vertex %g %g %g" % tuple(TETRA_VERTICES[i]) for i in face]
        lines += ["endloop", "endfacet"]
    lines.append("endsolid t")
    path = tmp_path / "t.stl"
    path.write_text("\n".join(lines))
    scan = mesh_io.load(path)
    assert scan.point_count == 4
    assert same_triangles(scan) == EXPECTED


def test_truncated_binary_stl_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "t.stl"
    write_binary_stl(path)
    path.write_bytes(path.read_bytes()[:-10])
    with pytest.raises(ScanFormatError):
        mesh_io.load(path)


def test_obj_with_quads_negative_indices_and_colours(tmp_path: Path) -> None:
    path = tmp_path / "t.obj"
    path.write_text(
        "# square and a triangle\n"
        "v 0 0 0 1 0 0\nv 1 0 0 0 1 0\nv 1 1 0 0 0 1\nv 0 1 0 1 1 1\n"
        "vn 0 0 1\n"
        "f 1/1/1 2/2/1 3/3/1 4/4/1\n"
        "f -4 -3 -1\n"
    )
    scan = mesh_io.load(path)
    assert scan.triangle_count == 3
    assert scan.colors is not None
    assert scan.colors[0].tolist() == [255, 0, 0]
    assert scan.faces is not None
    assert scan.faces[2].tolist() == [0, 1, 3]


def ply_header(form: str, faces: bool = True, colors: bool = True) -> str:
    lines = ["ply", f"format {form} 1.0", "comment made by a test",
             "element vertex 4", "property float x", "property float y",
             "property float z"]
    if colors:
        lines += ["property uchar red", "property uchar green",
                  "property uchar blue"]
    if faces:
        lines += ["element face 4", "property list uchar int vertex_indices"]
    lines.append("end_header")
    return "\n".join(lines) + "\n"


def test_ascii_ply(tmp_path: Path) -> None:
    body = "".join(
        "%g %g %g 10 20 30\n" % tuple(v) for v in TETRA_VERTICES
    ) + "".join("3 %d %d %d\n" % tuple(f) for f in TETRA_FACES)
    path = tmp_path / "t.ply"
    path.write_text(ply_header("ascii") + body)
    scan = mesh_io.load(path)
    assert same_triangles(scan) == EXPECTED
    assert scan.colors is not None
    assert scan.colors[3].tolist() == [10, 20, 30]


@pytest.mark.parametrize(
    "form,endian",
    [("binary_little_endian", "<"), ("binary_big_endian", ">")],
)
def test_binary_ply(tmp_path: Path, form: str, endian: str) -> None:
    body = b"".join(
        struct.pack(endian + "3f3B", *v, 1, 2, 3) for v in TETRA_VERTICES
    ) + b"".join(struct.pack(endian + "B3i", 3, *f) for f in TETRA_FACES)
    path = tmp_path / "t.ply"
    path.write_bytes(ply_header(form).encode() + body)
    scan = mesh_io.load(path)
    assert same_triangles(scan) == EXPECTED
    assert scan.colors is not None


def test_binary_ply_with_a_quad_takes_the_slow_path(tmp_path: Path) -> None:
    header = ply_header("binary_little_endian", colors=False).replace(
        "element face 4", "element face 1"
    )
    body = b"".join(struct.pack("<3f", *v) for v in TETRA_VERTICES)
    body += struct.pack("<B4i", 4, 0, 1, 2, 3)
    path = tmp_path / "q.ply"
    path.write_bytes(header.encode() + body)
    scan = mesh_io.load(path)
    assert scan.faces is not None
    assert scan.faces.tolist() == [[0, 1, 2], [0, 2, 3]]


def test_ply_point_cloud_with_normals(tmp_path: Path) -> None:
    header = (
        "ply\nformat ascii 1.0\nelement vertex 2\nproperty double x\n"
        "property double y\nproperty double z\nproperty float nx\n"
        "property float ny\nproperty float nz\nend_header\n"
    )
    path = tmp_path / "c.ply"
    path.write_text(header + "0 0 0 0 0 1\n1 2 3 1 0 0\n")
    scan = mesh_io.load(path)
    assert not scan.is_mesh
    assert scan.normals is not None
    assert scan.vertices[1].tolist() == [1, 2, 3]


def write_3mf(path: Path, unit: str, transform: str | None) -> None:
    vertices = "".join(
        f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in TETRA_VERTICES
    )
    triangles = "".join(
        f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in TETRA_FACES
    )
    item = f' transform="{transform}"' if transform else ""
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<model unit="{unit}" xmlns='
        '"http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        '<resources><object id="1" type="model"><mesh>'
        f"<vertices>{vertices}</vertices><triangles>{triangles}</triangles>"
        '</mesh></object><object id="2" type="model"><components>'
        '<component objectid="1"/></components></object></resources>'
        f'<build><item objectid="2"{item}/></build></model>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns='
        '"http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/scan.model" Id="rel0" Type='
        '"http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("_rels/.rels", rels)
        archive.writestr("3D/scan.model", model)


def test_3mf_with_components_transform_and_unit(tmp_path: Path) -> None:
    path = tmp_path / "t.3mf"
    write_3mf(path, "inch", "1 0 0 0 1 0 0 0 1 5 6 7")
    scan = mesh_io.load(path)
    assert scan.unit == "in"
    assert scan.triangle_count == 4
    assert np.allclose(scan.vertices.min(axis=0), (5, 6, 7))


def test_unknown_extension(tmp_path: Path) -> None:
    path = tmp_path / "t.dwg"
    path.write_text("x")
    with pytest.raises(ScanFormatError):
        mesh_io.load(path)


def test_file_filter_lists_every_format() -> None:
    text = mesh_io.file_filter()
    for ext in mesh_io.READERS:
        assert "*" + ext in text


def test_weld_drops_degenerate_triangles() -> None:
    corners = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (-0.0, 0, 0), (1, 0, 0),
               (1, 0, 0)]
    vertices, faces = mesh_io.weld(corners)
    assert len(vertices) == 3
    assert len(faces) == 1
