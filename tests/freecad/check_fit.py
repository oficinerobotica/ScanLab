# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Quick check of the Fit primitive panel in a running FreeCAD.

ScanLab must be installed in FreeCAD's Mod folder (a link to the
repository). Run, on a desktop or under a virtual screen:

    freecad tests/freecad/check_fit.py
    xvfb-run -a freecad tests/freecad/check_fit.py

A tube with a 12.04 mm bore, moved somewhere at random, is fitted through
the panel: paint the bore, OK, check the datum and the solid (Ø 12 once
rounded). A sketch is created while the panel is open, the fit is
reopened with a double click, undone, and the document closed with the
panel open. The log goes to scanlab_check_fit.log in the temporary
folder; exit status 0 when every check passed.
"""

import os
import sys
import tempfile
import time
import traceback

import FreeCAD
import FreeCADGui
import numpy as np
from PySide import QtCore, QtWidgets

LOG_PATH = os.path.join(tempfile.gettempdir(), "scanlab_check_fit.log")
_log = open(LOG_PATH, "w")


def log(*parts):
    _log.write(" ".join(str(p) for p in parts) + "\n")
    _log.flush()


def pump(ms):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.005)


def check(condition, what):
    if not condition:
        raise AssertionError(what)
    log("ok:", what)


def click_task_button(which):
    from PySide6.QtTest import QTest

    for box in FreeCADGui.getMainWindow().findChildren(
            QtWidgets.QDialogButtonBox):
        button = box.button(which)
        if button is not None and button.isVisible():
            QTest.mouseClick(button, QtCore.Qt.LeftButton)
            return
    raise AssertionError("no task button to press")


def close_message_box():
    box = QtWidgets.QApplication.activeModalWidget()
    if isinstance(box, QtWidgets.QMessageBox):
        log("message box:", box.text())
        box.done(0)


def screenshot(name):
    """Save the main window as PNG when SCANLAB_SCREENSHOTS names a folder."""
    folder = os.environ.get("SCANLAB_SCREENSHOTS")
    if folder:
        pump(300)
        FreeCADGui.getMainWindow().grab().save(
            os.path.join(folder, name + ".png"))


def tube(inner, outer, length, segments=120, rows=40):
    """Mesh of a tube along Z from 0 to ``length``: (vertices, faces)."""
    t = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    z = np.linspace(0, length, rows + 1)
    vertices, faces = [], []
    for radius in (inner, outer):
        start = sum(len(v) for v in vertices)
        tt, zz = np.meshgrid(t, z, indexing="ij")
        vertices.append(np.column_stack([radius * np.cos(tt.ravel()),
                                         radius * np.sin(tt.ravel()),
                                         zz.ravel()]))
        for i in range(segments):
            for j in range(rows):
                a = start + i * (rows + 1) + j
                b = start + ((i + 1) % segments) * (rows + 1) + j
                faces += [(a, b, b + 1), (a, b + 1, a + 1)]
    return np.vstack(vertices), np.array(faces, dtype=np.int32)


def main():
    from scanlab import lifecycle
    from scanlab.core import geometry
    from scanlab.core.scandata import ScanData
    from scanlab.features.FitPrimitive import is_fit
    from scanlab.features.ScanObject import make_scan
    from scanlab.ui import fit_panel, panel_host

    FreeCADGui.activateWorkbench("ScanLabWorkbench")
    check("ScanLab_FitPrimitive" in FreeCADGui.listCommands(),
          "command registered")
    rng = np.random.default_rng(0)
    vertices, faces = tube(6.02, 15.0, 30.0)
    vertices = vertices + rng.normal(scale=0.02, size=vertices.shape)
    rotation, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    if np.linalg.det(rotation) < 0:
        rotation[:, 0] = -rotation[:, 0]
    move = geometry.rigid(rotation, (60.0, 20.0, -10.0))
    doc = FreeCAD.newDocument("ScanLabFit")
    scan = make_scan(doc, ScanData(geometry.apply(move, vertices), faces),
                     "Tube")
    doc.recompute()
    FreeCADGui.SendMsgToActiveView("ViewFit")
    pump(300)

    fit_panel.start(scan)
    pump(300)
    panel = panel_host.current()
    check(isinstance(panel, fit_panel.FitController), "fit panel open")
    check(bool(FreeCADGui.Control.activeDialog()), "fit panel in tasks")
    panel.set("kindIndex", 1)  # cylinder
    panel.set("tolerance", 0.1)
    panel.set("radius", 5.0)
    data = scan.Proxy.scan(scan)
    local = geometry.apply(geometry.invert_rigid(move), data.vertices)
    for target in ((6.02, 0, 10), (0, 6.02, 15), (-6.02, 0, 20)):
        point = data.vertices[np.argmin(
            np.linalg.norm(local - np.array(target), axis=1))]
        panel._paint(point.astype(float), False)
    panel._stroke_end()
    pump(800)
    result = panel.result
    check(result is not None, "cylinder fitted")
    log("diameter", result.diameter, "rms", result.rms, "inliers",
        result.inliers, "/", result.total)
    check(abs(result.diameter - 12.04) < 0.03, "bore diameter measured")
    check("12" in panel.state()["roundLabel"], "rounding offers 12")
    check(panel.state()["rows"], "values shown")
    check(scan.ViewObject.Proxy.regions.getNumChildren() >= 1,
          "painted region drawn")
    screenshot("fit_panel")

    # A sketch created while the panel is open (crash seen in ShowRoom).
    sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
    doc.recompute()
    pump(200)
    check(panel_host.current() is panel, "panel open after a new sketch")
    QtCore.QTimer.singleShot(500, close_message_box)
    FreeCADGui.ActiveDocument.setEdit(sketch.Name)
    pump(800)
    check(panel_host.current() is panel, "panel still open after refusal")

    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(500)
    check(panel_host.current() is None, "panel closed by OK")
    check(not any(s.startswith("panel") for s in
                  lifecycle.registry().scopes()), "panel hooks released")
    fits = [o for o in doc.Objects if is_fit(o)]
    check(len(fits) == 1 and fits[0].Status == "", "fit object created")
    fit = fits[0]
    check(fit.Datum is not None and fit.Datum.TypeId == "Part::DatumLine",
          "datum line created")
    solid = fit.Solid
    check(solid is not None and solid.TypeId == "Part::Cylinder",
          "Part cylinder created")
    check(abs(solid.Radius.Value - 6.0) < 1e-9, "solid rounded to Ø 12")
    check(abs(fit.Diameter.Value - 12.04) < 0.03, "measured Ø kept")
    axis = solid.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))
    true_axis = FreeCAD.Vector(*move[:3, 2])
    check(abs(abs(axis.dot(true_axis)) - 1) < 1e-4, "solid along the bore")
    check(solid.Shape.isValid(), "solid shape valid")
    check(scan.ViewObject.Proxy.regions.getNumChildren() == 0,
          "region gone with the panel")

    # The sketch can be edited now that the panel is closed.
    FreeCADGui.ActiveDocument.setEdit(sketch.Name)
    pump(300)
    check(lifecycle.editing_other(), "sketch in edit")
    import Part

    sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 0, 0),
                                        FreeCAD.Vector(10, 5, 0)))
    FreeCADGui.ActiveDocument.resetEdit()
    FreeCADGui.Control.closeDialog()
    doc.recompute()
    pump(300)

    # Double click reopens; switch to a sphere and cancel: nothing changes.
    fit.ViewObject.Proxy.doubleClicked(fit.ViewObject)
    pump(300)
    reopened = panel_host.current()
    check(isinstance(reopened, fit_panel.FitController)
          and reopened.result is not None, "double click reopens the fit")
    reopened.set("kindIndex", 2)
    pump(300)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    pump(300)
    check(fit.Kind == "Cylinder" and fit.Solid is not None,
          "cancel changes nothing")

    # Undo removes the fit with its datum and solid.
    log("undo steps:", doc.UndoNames)
    for _ in range(doc.UndoCount):  # the sketch's steps come first
        if not any(is_fit(o) for o in doc.Objects):
            break
        doc.undo()
    doc.recompute()
    pump(200)
    check(not any(is_fit(o) for o in doc.Objects), "undo removes the fit")

    # Close the document with the panel open.
    fit_panel.start(scan)
    pump(200)
    FreeCAD.closeDocument(doc.Name)
    pump(300)
    check(panel_host.current() is None, "panel closed with its document")
    check(lifecycle.registry().scopes() == [],
          f"no hooks left ({lifecycle.registry().scopes()})")
    log("ALL CHECKS PASSED")


def run():
    status = 1
    try:
        main()
        status = 0
    except Exception:
        log(traceback.format_exc())
    finally:
        _log.close()
        os._exit(status)


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
QtCore.QTimer.singleShot(2000, run)
