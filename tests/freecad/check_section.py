# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Quick check of the Section to sketch panel in a running FreeCAD.

ScanLab must be installed in FreeCAD's Mod folder (a link to the
repository). Run, on a desktop or under a virtual screen:

    freecad tests/freecad/check_section.py
    xvfb-run -a freecad tests/freecad/check_section.py

A rounded block (60 x 30 mm, corners R 6) stands upright in the document
while its scan is stored turned and moved, as after an alignment. The
panel cuts it at Z = 40: four lines and four arcs, tangent. An arc is
made a spline and back, OK writes the sketch (solved, a closed wire, at
Z = 40). A sketch is created while the panel is open, the section is
reopened with a double click and moved, a sketch is made in an active
Part Design body (moved) and padded, an XZ section of the walls gives
two open lines, the steps are undone, and the document is closed with
the panel open. The log goes to scanlab_check_section.log in the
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

LOG_PATH = os.path.join(tempfile.gettempdir(), "scanlab_check_section.log")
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


def block_scan(doc):
    """The block's scan: stored turned and moved, placed back upright."""
    from scanlab.core import geometry
    from scanlab.core.scandata import ScanData
    from scanlab.features.ScanObject import make_scan
    from tests.shapes import prism_mesh, random_rotation, rounded_rectangle

    rng = np.random.default_rng(0)
    vertices, faces = prism_mesh(rounded_rectangle(60.0, 30.0, 6.0),
                                 rows=12)
    vertices = vertices + rng.normal(scale=0.02, size=vertices.shape)
    upright = vertices + (10.0, -5.0, 30.0)  # 30 <= z <= 50
    placement = geometry.rigid(random_rotation(4), (3.0, 7.0, -11.0))
    stored = geometry.apply(geometry.invert_rigid(placement), upright)
    scan = make_scan(doc, ScanData(stored, faces), "Block")
    scan.Placement = FreeCAD.Placement(FreeCAD.Matrix(
        *placement.ravel().tolist()))
    doc.recompute()
    return scan


def main():
    from scanlab import lifecycle
    from scanlab.features.SectionSketch import is_section
    from scanlab.ui import panel_host, section_panel

    FreeCADGui.activateWorkbench("ScanLabWorkbench")
    check("ScanLab_SectionSketch" in FreeCADGui.listCommands(),
          "command registered")
    doc = FreeCAD.newDocument("ScanLabSection")
    scan = block_scan(doc)
    FreeCADGui.SendMsgToActiveView("ViewFit")
    pump(300)

    section_panel.start(scan)
    pump(500)
    panel = panel_host.current()
    check(isinstance(panel, section_panel.SectionController),
          "section panel open")
    check(bool(FreeCADGui.Control.activeDialog()), "panel in tasks")
    low, high = panel.range
    log("offset range", low, high)
    check(abs(low - 30) < 0.1 and abs(high - 50) < 0.1,
          "offset range in document Z")
    panel.set("tolerance", 0.1)
    panel.set("offset", 40.0)
    pump(800)
    state = panel.state()
    log("rows", state["rows"])
    counts = {r["label"]: r["value"] for r in state["rows"]}
    check(counts.get("Lines") == 4 and counts.get("Arcs") == 4,
          "four lines and four arcs")
    check(scan.ViewObject.Proxy.curves.getNumChildren() == 8,
          "section drawn on the scan")
    check(len(state["preview"]["elements"]) == 8, "preview has 8 elements")
    screenshot("section_panel")

    # Pick an arc in the preview and make it a spline, then undo that.
    arc = next(e for e in panel.result.elements if e.kind == "arc")
    middle = arc.sample(9)[4]
    panel.set("pick", [float(middle[0]), float(middle[1]), 0.05])
    check(panel.state()["selected"]["kind"] == "arc", "arc picked")
    panel.set("kindIndex", 2)
    pump(500)
    kinds = [e.kind for e in panel.result.elements]
    check(kinds.count("spline") == 1 and kinds.count("arc") == 3,
          "arc made a spline")
    check(panel.state()["selected"]["kind"] == "spline",
          "spline still picked")
    panel.trigger("reset_edits")
    pump(500)
    check([e.kind for e in panel.result.elements].count("arc") == 4,
          "changes undone")

    # A sketch created while the panel is open (crash seen in ShowRoom).
    other = doc.addObject("Sketcher::SketchObject", "Other")
    doc.recompute()
    pump(200)
    check(panel_host.current() is panel, "panel open after a new sketch")
    QtCore.QTimer.singleShot(500, close_message_box)
    FreeCADGui.ActiveDocument.setEdit(other.Name)
    pump(800)
    check(panel_host.current() is panel, "panel still open after refusal")

    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(800)
    check(panel_host.current() is None, "panel closed by OK")
    check(not any(s.startswith("panel") for s in
                  lifecycle.registry().scopes()), "panel hooks released")
    check(scan.ViewObject.Proxy.curves.getNumChildren() == 0,
          "section gone with the panel")
    sections = [o for o in doc.Objects if is_section(o)]
    check(len(sections) == 1 and sections[0].Status == "",
          "section object created")
    section = sections[0]
    sketch = section.Sketch
    check(sketch is not None and sketch.TypeId == "Sketcher::SketchObject",
          "sketch created")
    log("sketch", sketch.Label, sketch.GeometryCount, "geometries",
        sketch.ConstraintCount, "constraints",
        [c.Type for c in sketch.Constraints])
    check(sketch.GeometryCount == 8, "eight geometries")
    types = [c.Type for c in sketch.Constraints]
    check(types.count("Tangent") == 8, "eight tangent joins")
    check(types.count("Horizontal") == 2 and types.count("Vertical") == 2,
          "horizontal and vertical sides")
    check(not any(t in ("Distance", "DistanceX", "DistanceY", "Radius",
                        "Diameter", "Angle") for t in types),
          "no dimensions")
    check(sketch.solve() == 0, "sketch solves")
    wires = sketch.Shape.Wires
    check(len(wires) == 1 and wires[0].isClosed(), "one closed wire")
    import Part

    face = Part.Face(wires[0])
    # 1 %: the sketch has no dimensions, so each solve may shift its
    # elements by a few hundredths (areas from 1769 to 1776 seen).
    area = 60 * 30 - (4 - 3.14159265) * 36
    check(face.isValid() and abs(face.Area - area) < 0.01 * area,
          f"face area of the block ({face.Area:.1f})")
    box = sketch.Shape.BoundBox
    log("sketch box", box)
    check(abs(box.ZMin - 40) < 1e-6 and abs(box.ZMax - 40) < 1e-6,
          "sketch at Z = 40")
    check(abs(box.XMin + 20) < 0.3 and abs(box.XMax - 40) < 0.3
          and abs(box.YMin + 20) < 0.3 and abs(box.YMax - 10) < 0.3,
          "sketch over the block")

    # The new sketch can be edited now that the panel is closed.
    FreeCADGui.ActiveDocument.setEdit(sketch.Name)
    pump(500)
    check(lifecycle.editing_other(), "section sketch in edit")
    FreeCADGui.ActiveDocument.resetEdit()
    FreeCADGui.Control.closeDialog()
    doc.recompute()
    pump(300)

    # Double click reopens; move to Z = 35 and OK: the same sketch moves.
    section.ViewObject.Proxy.doubleClicked(section.ViewObject)
    pump(500)
    reopened = panel_host.current()
    check(isinstance(reopened, section_panel.SectionController)
          and reopened.result is not None, "double click reopens")
    check(abs(reopened.settings.offset - 40) < 1e-9, "offset kept")
    reopened.set("offset", 35.0)
    pump(600)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(600)
    check(section.Sketch == sketch, "same sketch")
    check(abs(sketch.Shape.BoundBox.ZMin - 35) < 1e-6, "sketch moved")
    check("+35.00" in sketch.Label, f"label follows ({sketch.Label})")

    # In an active Part Design body, the sketch goes into the body.
    body = doc.addObject("PartDesign::Body", "Body")
    body.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, 5),
                                       FreeCAD.Rotation())
    doc.recompute()
    FreeCADGui.ActiveDocument.ActiveView.setActiveObject("pdbody", body)
    section_panel.start(scan)
    pump(500)
    panel = panel_host.current()
    panel.set("offset", 45.0)
    pump(800)
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
    pump(800)
    in_body = [o for o in doc.Objects if is_section(o)][-1].Sketch
    check(in_body in body.Group, "sketch in the active body")
    box = in_body.Shape.BoundBox  # in the body's coordinates
    log("sketch box in the body", box)
    check(abs(box.ZMin - 40) < 1e-6 and abs(box.ZMax - 40) < 1e-6,
          "at Z = 45 in the document despite the body's placement")
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = in_body
    pad.Length = 3
    doc.recompute()
    check(pad.Shape.isValid() and pad.Shape.Volume > 0, "the sketch pads")

    # XZ through the walls (the scan has no top and bottom): two lines.
    section_panel.start(scan)
    pump(500)
    panel = panel_host.current()
    panel.set("planeIndex", 1)
    pump(300)
    panel.set("offset", -5.0)
    pump(800)
    rows = {r["label"]: r["value"] for r in panel.state()["rows"]}
    log("XZ rows", rows)
    check(rows.get("Lines") == 2 and rows.get("Profiles") == 2,
          "XZ: two open lines")
    lines = panel.result.elements
    check(all(abs(abs(e.last[1] - e.first[1]) - 20) < 0.3 for e in lines),
          "XZ lines are the 20 mm walls")
    click_task_button(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    pump(300)

    # Undo removes the sections and their sketches.
    log("undo steps:", doc.UndoNames)
    for _ in range(doc.UndoCount):
        if not any(is_section(o) for o in doc.Objects):
            break
        doc.undo()
    doc.recompute()
    pump(200)
    check(not any(is_section(o) for o in doc.Objects),
          "undo removes the sections")

    # Close the document with the panel open.
    section_panel.start(scan)
    pump(300)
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
