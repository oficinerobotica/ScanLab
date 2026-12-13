# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Quick check of Apply in the Align 3-2-1 panel, in a running FreeCAD.

ScanLab must be installed in FreeCAD's Mod folder (a link to the
repository). Run, on a desktop or under a virtual screen:

    freecad tests/freecad/check_align_apply.py
    xvfb-run -a freecad tests/freecad/check_align_apply.py

A box scan is aligned through the panel with Apply, twice, and the panel
stays open; a sketch is created in between; OK closes it with a single
alignment object. The log goes to scanlab_check_align_apply.log in the
temporary folder; exit status 0 when every check passed.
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

LOG_PATH = os.path.join(tempfile.gettempdir(), "scanlab_check_align_apply.log")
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


def main():
    from scanlab import lifecycle
    from scanlab.core import geometry
    from scanlab.core.scandata import ScanData
    from scanlab.features.AlignFrame import is_align_frame
    from scanlab.features.ScanObject import make_scan
    from scanlab.ui import align_panel, panel_host
    from tests.shapes import box_mesh, random_rotation

    FreeCADGui.activateWorkbench("ScanLabWorkbench")
    true, faces = box_mesh(divisions=40)
    move = geometry.rigid(random_rotation(3), (120.0, -40.0, 15.0))
    doc = FreeCAD.newDocument("ScanLabApply")
    scan = make_scan(doc, ScanData(geometry.apply(move, true), faces), "Box")
    doc.recompute()
    pump(300)

    align_panel.start(scan)
    pump(300)
    align = panel_host.current()
    check(isinstance(align, align_panel.AlignController), "align panel open")
    data = scan.Proxy.scan(scan)
    centers = {"primary": (20, 10, 0), "secondary": (20, 0, 5),
               "tertiary": (0, 10, 5)}
    align.set("tertiaryKindIndex", 1)  # a plane
    align.set("radius", 4.0)
    for key, center in centers.items():
        align.set("active", key)
        point = data.vertices[np.argmin(
            np.linalg.norm(true - np.array(center), axis=1))]
        align._paint(point.astype(float), False)
        align._stroke_end()
        pump(100)
    check(align.result is not None, "3-2-1 fitted")

    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Apply)
    pump(400)
    check(panel_host.current() is align, "panel still open after Apply")
    frames = [o for o in doc.Objects if is_align_frame(o)]
    check(len(frames) == 1, "alignment created by Apply")
    corner = scan.Placement.multVec(FreeCAD.Vector(*data.vertices[
        np.argmin(np.linalg.norm(true, axis=1))]))
    check(corner.Length < 0.05, f"scan moved by Apply ({corner})")
    check(align.state()["applied"] == 1, "panel tells it was applied")
    up = scan.Placement.Rotation.multVec(FreeCAD.Vector(*move[:3, 2]))
    check(up.z > 0.99, "box base on XY")

    # A sketch with the panel open, then a second, different Apply.
    doc.addObject("Sketcher::SketchObject", "Sketch")
    doc.recompute()
    pump(200)
    check(panel_host.current() is align, "panel open after a new sketch")
    align.set("active", "primary")
    align.set("flipPrimary", True)
    pump(200)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Apply)
    pump(400)
    up = scan.Placement.Rotation.multVec(FreeCAD.Vector(*move[:3, 2]))
    check(up.z < -0.99, "second Apply flips the scan")
    check(len([o for o in doc.Objects if is_align_frame(o)]) == 1,
          "still one alignment")
    check(frames[0].FlipPrimary, "the same alignment updated")
    check(vpregions(scan) == 3, "painted regions still drawn")

    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(400)
    check(panel_host.current() is None, "panel closed by OK")
    check(not FreeCADGui.Control.activeDialog(), "task closed")
    check(lifecycle.registry().scopes() == [] or not any(
        s.startswith("panel") for s in lifecycle.registry().scopes()),
        "panel hooks released")
    log("undo steps:", doc.UndoNames)
    check(doc.UndoNames.count("Align scan") >= 2, "each Apply is an undo step")

    # Apply, then Cancel: what was applied stays.
    align_panel.edit(frames[0])
    pump(300)
    reopened = panel_host.current()
    reopened.set("flipPrimary", False)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Apply)
    pump(300)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    pump(300)
    check(panel_host.current() is None, "Cancel closes after Apply")
    check(not frames[0].FlipPrimary, "Cancel keeps what was applied")

    # Close the document with the panel open.
    align_panel.edit(frames[0])
    pump(300)
    FreeCAD.closeDocument(doc.Name)
    pump(300)
    check(panel_host.current() is None, "panel closed with its document")
    check(lifecycle.registry().scopes() == [],
          f"no hooks left ({lifecycle.registry().scopes()})")
    log("ALL CHECKS PASSED")


def vpregions(scan):
    return scan.ViewObject.Proxy.regions.getNumChildren()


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
