# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Checks in a running FreeCAD with its 3D view, driven by a script.

ScanLab must be installed in FreeCAD's Mod folder (a link to the
repository). Run, on a desktop or under a virtual screen:

    freecad tests/freecad/check_gui.py
    xvfb-run -a freecad tests/freecad/check_gui.py

The script imports a scan through the Import panel, moves the camera
(proxy on, then off), paints the three features in the Align panel,
creates and edits a sketch while that panel is open (the crash seen in
ShowRoom), applies, reopens the panels as a double click does, and closes
the document with a panel open. It writes its log to
scanlab_check_gui.log in the temporary folder and quits FreeCAD: exit
status 0 when every check passed.
"""

import os
import struct
import sys
import tempfile
import time
import traceback

import FreeCAD
import FreeCADGui
import numpy as np
from PySide import QtCore, QtWidgets

LOG_PATH = os.path.join(tempfile.gettempdir(), "scanlab_check_gui.log")
_log = open(LOG_PATH, "w")


def log(*parts):
    _log.write(" ".join(str(p) for p in parts) + "\n")
    _log.flush()


def pump(ms):
    """Let FreeCAD run its event loop for ``ms`` milliseconds."""
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.005)


def write_stl(path, vertices, faces):
    with open(path, "wb") as file:
        file.write(b"\0" * 80 + struct.pack("<I", len(faces)))
        records = np.zeros(len(faces), dtype=[("n", "<f4", 3),
                                               ("v", "<f4", (3, 3)),
                                               ("a", "<u2")])
        records["v"] = vertices[faces]
        file.write(records.tobytes())


def screenshot(name):
    """Save the main window as PNG when SCANLAB_SCREENSHOTS names a folder."""
    folder = os.environ.get("SCANLAB_SCREENSHOTS")
    if folder:
        pump(300)
        FreeCADGui.getMainWindow().grab().save(
            os.path.join(folder, name + ".png"))


def click_task_button(which):
    """Press a button of the task box, as the user does."""
    from PySide6.QtTest import QTest

    main_window = FreeCADGui.getMainWindow()
    for box in main_window.findChildren(QtWidgets.QDialogButtonBox):
        button = box.button(which)
        if button is not None and button.isVisible():
            QTest.mouseClick(button, QtCore.Qt.LeftButton)
            return
    raise AssertionError("no task button to press")


def close_message_box():
    """Close the message box that is open, with its default button."""
    box = QtWidgets.QApplication.activeModalWidget()
    if isinstance(box, QtWidgets.QMessageBox):
        log("message box:", box.text())
        box.done(0)


def check(condition, what):
    if not condition:
        raise AssertionError(what)
    log("ok:", what)


def main():
    from scanlab import lifecycle
    from scanlab.core import geometry
    from scanlab.features.AlignFrame import is_align_frame
    from scanlab.ui import align_panel, import_panel, panel_host
    from tests.shapes import box_mesh, random_rotation

    FreeCADGui.activateWorkbench("ScanLabWorkbench")
    true, faces = box_mesh(divisions=60)
    move = geometry.rigid(random_rotation(3), (120.0, -40.0, 15.0))
    path = os.path.join(tempfile.mkdtemp(), "box.stl")
    write_stl(path, geometry.apply(move, true).astype(np.float32), faces)

    doc = FreeCAD.newDocument("ScanLabGui")
    import_panel.start_import(path)
    pump(300)
    controller = panel_host.current()
    check(controller is not None, "import panel open")
    screenshot("import_panel")
    check(controller.state()["unitIndex"] == 1, "unit guessed as mm")
    check(bool(FreeCADGui.Control.activeDialog()), "import panel in tasks")
    controller.set("budget", 20000)
    # A real click on the page toggles "Place on the origin".
    from PySide6.QtTest import QTest

    quick = panel_host._current["quick"]
    switch = quick.rootObject().findChild(QtCore.QObject, "toOrigin")
    centre = switch.mapToScene(QtCore.QPointF(switch.width() - 10,
                                              switch.height() / 2))
    before = controller.to_origin
    QTest.mouseClick(quick, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                     centre.toPoint())
    pump(200)
    check(controller.to_origin != before, "a click on the page works")
    controller.set("toOrigin", False)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(300)
    check(panel_host.current() is None, "import panel closed by OK")
    check(not FreeCADGui.Control.activeDialog(), "task closed by OK")
    scans = [o for o in doc.Objects if o.TypeId == "App::GeometryPython"]
    check(len(scans) == 1, "one scan in the document")
    scan = scans[0]
    vp = scan.ViewObject.Proxy
    check(vp.full.coords.point.getNum() == scan.Points, "full scan drawn")
    check(vp.has_proxy and vp.light.faces.coordIndex.getNum() > 0,
          "proxy drawn")

    view = FreeCADGui.ActiveDocument.ActiveView
    pump(1200)  # the camera watch looks for views every second
    view.viewIsometric()
    pump(50)
    check(vp.shaded_switch.whichChild.getValue() == 1,
          "proxy shown while the camera moves")
    pump(2000)  # view animations included
    check(vp.shaded_switch.whichChild.getValue() == 0,
          "full scan back when the camera stops")

    # Align: paint the three faces of the box through the brush handler.
    align_panel.start(scan)
    pump(200)
    align = panel_host.current()
    check(isinstance(align, align_panel.AlignController), "align panel open")
    data = scan.Proxy.scan(scan)
    local = geometry.apply(geometry.invert_rigid(move), data.vertices)
    centers = {"primary": (20, 10, 0), "secondary": (20, 0, 5),
               "tertiary": (0, 10, 5)}
    align.set("tertiaryKindIndex", 1)  # a plane
    align.set("radius", 4.0)
    for key, center in centers.items():
        align.set("active", key)
        point = data.vertices[np.argmin(
            np.linalg.norm(local - np.array(center), axis=1))]
        align._paint(point.astype(float), False)
        align._stroke_end()
        pump(100)
    check(align.result is not None, "3-2-1 fitted from painted regions")

    # The same through the mouse: a left drag on the scan paints.
    from PySide6.QtTest import QTest

    align.set("active", "tertiary")
    align.trigger("clear")
    view.viewIsometric()
    view.fitAll()
    pump(1500)
    target = scan.Placement.multVec(FreeCAD.Vector(*data.vertices[np.argmin(
        np.linalg.norm(local - np.array((20, 10, 10)), axis=1))]))
    FreeCADGui.Selection.clearSelection()
    widget = view.graphicsView().viewport()
    x, y = view.getPointOnScreen(target)
    qt_point = QtCore.QPoint(int(x), widget.height() - int(y))
    QTest.mousePress(widget, QtCore.Qt.LeftButton,
                     QtCore.Qt.NoModifier, qt_point)
    pump(50)
    after_press = align._region("tertiary").size
    QTest.mouseMove(widget, qt_point + QtCore.QPoint(12, 6))
    pump(50)
    check(align._region("tertiary").size > after_press,
          "dragging keeps painting")
    QTest.mouseRelease(widget, QtCore.Qt.LeftButton,
                       QtCore.Qt.NoModifier, qt_point + QtCore.QPoint(12, 6))
    pump(200)
    painted = align._region("tertiary").size
    check(painted > 0, f"mouse stroke painted {painted} vertices")
    check(not FreeCADGui.Selection.getSelection(),
          "the stroke selected nothing")
    # That stroke was on the top face: paint the left one again.
    align.trigger("clear")
    point = data.vertices[np.argmin(
        np.linalg.norm(local - np.array(centers["tertiary"]), axis=1))]
    align._paint(point.astype(float), False)
    align._stroke_end()
    pump(100)
    check(vp.regions.getNumChildren() == 3, "three regions drawn")
    screenshot("align_panel")

    # A sketch created while the panel is open. Editing it is refused while
    # the panel holds the task panel (FreeCAD says so, as with any task);
    # after Cancel it works.
    sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
    doc.recompute()
    pump(100)
    check(panel_host.current() is align, "panel open after a new sketch")
    QtCore.QTimer.singleShot(500, close_message_box)
    FreeCADGui.ActiveDocument.setEdit(sketch.Name)
    pump(800)
    check(panel_host.current() is align, "panel still open after refusal")
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    pump(300)
    check(panel_host.current() is None, "panel closed by Cancel")
    check(not any(s.startswith("panel") for s in
                  lifecycle.registry().scopes()), "its hooks released")
    check(vp.regions.getNumChildren() == 0, "regions gone after Cancel")
    FreeCADGui.ActiveDocument.setEdit(sketch.Name)
    pump(300)
    check(lifecycle.editing_other(), "sketch in edit")
    import Part

    sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 0, 0),
                                        FreeCAD.Vector(10, 5, 0)))
    view.viewTop()
    pump(100)
    check(vp.shaded_switch.whichChild.getValue() == 0,
          "no proxy while a sketch is in edit")
    FreeCADGui.ActiveDocument.resetEdit()
    FreeCADGui.Control.closeDialog()
    doc.recompute()
    pump(300)
    check(not FreeCADGui.Control.activeDialog(), "sketch task closed")

    # Paint again in a new panel.
    align_panel.start(scan)
    pump(200)
    align = panel_host.current()
    check(isinstance(align, align_panel.AlignController), "align reopened")
    for key, center in centers.items():
        align.set("active", key)
        point = data.vertices[np.argmin(
            np.linalg.norm(local - np.array(center), axis=1))]
        align._paint(point.astype(float), False)
        align._stroke_end()
        pump(100)

    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(300)
    check(not FreeCADGui.Control.activeDialog(), "align task closed by OK")
    frames = [o for o in doc.Objects if is_align_frame(o)]
    check(len(frames) == 1 and frames[0].Status == "", "alignment created")
    corner = scan.Placement.multVec(FreeCAD.Vector(
        *data.vertices[np.argmin(np.linalg.norm(local, axis=1))]))
    check(corner.Length < 0.05, f"scan corner at the origin ({corner})")
    check(vp.regions.getNumChildren() == 0, "regions gone with the panel")
    check(not any(s.startswith("panel") for s in
                  lifecycle.registry().scopes()), "panel hooks released")

    # Double clicks reopen the panels.
    frames[0].ViewObject.Proxy.doubleClicked(frames[0].ViewObject)
    pump(200)
    check(isinstance(panel_host.current(), align_panel.AlignController),
          "double click reopens the alignment")
    vp.doubleClicked(scan.ViewObject)
    pump(200)
    check(isinstance(panel_host.current(), import_panel.ImportController),
          "double click reopens the scan settings")
    panel_host.current().set("unitIndex", 2)  # cm, then cancel
    panel_host.current().trigger("cancel")
    pump(100)
    check(scan.Unit == "mm", "cancel changes nothing")
    check(not FreeCADGui.Control.activeDialog(), "task closed by cancel")

    # Undo puts the scan back where it was.
    doc.undo()
    doc.recompute()
    pump(100)
    log("after undo:", scan.Placement)

    # Close the document with a panel open.
    align_panel.start(scan)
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
