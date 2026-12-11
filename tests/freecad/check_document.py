# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Document checks in a real FreeCAD, without a screen.

Run from the repository folder:

    freecadcmd tests/freecad/check_document.py

It imports a scan, saves and reopens the document, aligns the scan both
ways (move, LCS) and checks the results. Exits non-zero on a failure.
"""

import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.getcwd())

import FreeCAD  # noqa: E402
import numpy as np  # noqa: E402

from scanlab.core import geometry, mesh_io  # noqa: E402
from scanlab.features import AlignFrame, ScanObject  # noqa: E402
from tests.conftest import box_mesh, random_rotation  # noqa: E402


def moved_box():
    vertices, faces = box_mesh(divisions=12)
    move = geometry.rigid(random_rotation(3), (120.0, -40.0, 15.0))
    return vertices, geometry.apply(move, vertices), faces


def main():
    true, moved, faces = moved_box()
    corners, welded = mesh_io.weld(moved[faces].reshape(-1, 3))
    scan = mesh_io.ScanData(corners, welded)
    doc = FreeCAD.newDocument("ScanLabCheck")
    obj = ScanObject.make_scan(doc, scan, "box", "/tmp/box.stl", "mm")
    doc.recompute()
    assert obj.Points == scan.point_count, obj.Points
    assert obj.Triangles == scan.triangle_count
    assert obj.Data and os.path.exists(obj.Data), obj.Data

    obj.Unit = "cm"
    doc.recompute()
    assert abs(obj.Size.Length - 10 * np.linalg.norm(scan.size())) < 1e-3
    obj.Unit = "mm"
    doc.recompute()

    path = os.path.join(tempfile.mkdtemp(), "check.FCStd")
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    obj = doc.getObject("Scan")
    assert ScanObject.is_scan(obj), "proxy not restored"
    data = obj.Proxy.scan(obj)
    assert data is not None and data.point_count == scan.point_count

    # The true box's faces, found on the welded vertices by position.
    local = geometry.apply(geometry.invert_rigid(
        geometry.rigid(random_rotation(3), (120.0, -40.0, 15.0))),
        data.vertices)
    x, y, z = local.T
    eps = 1e-3
    inner = (x > 2) & (x < 38)
    settings = AlignFrame.Settings(
        primary=np.flatnonzero((abs(z) < eps) & inner & (y > 2) & (y < 18)),
        secondary=np.flatnonzero((abs(y) < eps) & inner & (z > 2) & (z < 8)),
        tertiary_kind="Plane",
        tertiary=np.flatnonzero((abs(x) < eps) & (y > 2) & (y < 18)
                                & (z > 2) & (z < 8)),
    )
    frame = AlignFrame.make_align_frame(doc, obj, settings)
    doc.recompute()
    assert frame.Status == "", frame.Status
    assert frame.Flatness.Value < 1e-3, frame.Flatness
    frame.Proxy.apply(frame)
    doc.recompute()
    placed = np.array([tuple(obj.Placement.multVec(FreeCAD.Vector(*v)))
                       for v in data.vertices[:50]])
    error = np.abs(placed - local[:50]).max()
    assert error < 1e-3, error

    frame.Result = "Create LCS"
    doc.recompute()
    frame.Proxy.apply(frame)
    doc.recompute()
    lcs = frame.CoordinateSystem
    assert lcs is not None, "no LCS"
    assert lcs.Placement.Base.Length < 1e-3, lcs.Placement  # scan aligned

    stored = AlignFrame.read_settings(frame)
    assert np.array_equal(stored.primary, settings.primary)
    doc.saveAs(path)
    FreeCAD.closeDocument(doc.Name)
    doc = FreeCAD.openDocument(path)
    frame = doc.getObject("AlignFrame")
    assert AlignFrame.is_align_frame(frame)
    doc.recompute()
    assert frame.Status == "", frame.Status
    print("ScanLab document checks: OK", flush=True)


try:
    main()
except Exception:
    traceback.print_exc()
    sys.stderr.flush()
    os._exit(1)
os._exit(0)
