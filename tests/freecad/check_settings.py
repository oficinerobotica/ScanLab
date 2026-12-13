# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Quick check of the settings window in a running FreeCAD.

ScanLab must be installed in FreeCAD's Mod folder (a link to the
repository). Run, on a desktop or under a virtual screen:

    freecad tests/freecad/check_settings.py
    xvfb-run -a freecad tests/freecad/check_settings.py

The window is opened by its command and used with real mouse clicks: a
section, a switch, Apply, OK; Escape closes it too. The settings it
changed are put back at the end. The log goes to
scanlab_check_settings.log in the temporary folder; exit status 0 when
every check passed.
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

LOG_PATH = os.path.join(tempfile.gettempdir(), "scanlab_check_settings.log")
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
    """Save the screen as PNG when SCANLAB_SCREENSHOTS names a folder."""
    folder = os.environ.get("SCANLAB_SCREENSHOTS")
    if folder:
        pump(300)
        screen = QtWidgets.QApplication.primaryScreen()
        screen.grabWindow(0).save(os.path.join(folder, name + ".png"))


def find(item, name):
    """The item called ``name`` under ``item`` (Repeater delegates too)."""
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find(child, name)
        if found is not None:
            return found
    return None


def click(quick, name, dx=None, dy=None):
    """A real left click on the QML item called ``name``."""
    from PySide6.QtTest import QTest

    item = find(quick.rootObject(), name)
    if item is None:
        raise AssertionError(f"no item {name}")
    x = item.width() / 2 if dx is None else (
        item.width() + dx if dx < 0 else dx)
    y = item.height() / 2 if dy is None else dy
    point = item.mapToScene(QtCore.QPointF(x, y)).toPoint()
    QTest.mouseClick(quick, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                     point)
    pump(150)


def main():
    from scanlab import lifecycle, prefs
    from scanlab.ui import settings_window

    original = {name: prefs.get(name) for name in prefs.DEFAULTS}
    try:
        FreeCADGui.activateWorkbench("ScanLabWorkbench")
        check("ScanLab_Settings" in FreeCADGui.listCommands(),
              "command registered")
        prefs.put("FitRound", True)
        FreeCADGui.runCommand("ScanLab_Settings")
        pump(500)
        check(settings_window.is_open(), "window open, no document needed")
        state = settings_window._current
        window, quick = state["window"], state["quick"]
        controller = state["controller"]
        check(window.isVisible() and window.isWindow(),
              "a window of its own")
        sponsor = find(quick.rootObject(), "sponsor")
        check(sponsor is not None and sponsor.isVisible()
              and sponsor.x() < window.width() / 3, "sponsor bottom left")
        mark = find(quick.rootObject(), "sponsorMark")
        check(mark is not None and mark.isVisible() and mark.width() > 5,
              "Revopoint's symbol after the text")
        screenshot("settings_scans")

        click(quick, "section_fit")
        check(controller.current == "fit", "a click picks the section")
        click(quick, "row_FitRound", dx=-20, dy=16)
        check(controller.values["FitRound"] is False,
              "a click flips the switch")
        check(controller.pending() == 1, "one change not applied")
        check(prefs.get("FitRound") is True, "nothing saved yet")
        screenshot("settings_fit")
        click(quick, "applyButton")
        check(prefs.get("FitRound") is False, "Apply saves")
        check(settings_window.is_open(), "Apply keeps the window open")

        bridge = state["bridge"]
        bridge.set("query", "tolerance")
        pump(200)
        shown = [x["key"] for x in bridge.state["sections"] if x["shown"]]
        check(shown == ["fit", "cut"], "search finds both tolerances")
        bridge.set("query", "ransac")
        pump(200)
        shown = [x["key"] for x in bridge.state["sections"] if x["shown"]]
        check(shown == ["fit"], "search finds the RANSAC tolerance")
        screenshot("settings_search")
        bridge.set("query", "")
        controller.set("FitTolerance", 0.05)
        click(quick, "okButton")
        pump(200)
        check(not settings_window.is_open(), "OK closes")
        check(abs(prefs.get("FitTolerance") - 0.05) < 1e-12, "OK saves")
        check(SCOPE_GONE(lifecycle), "its scope released")

        FreeCADGui.runCommand("ScanLab_Settings")
        pump(400)
        quick = settings_window._current["quick"]
        settings_window._current["controller"].set("FitTolerance", 0.5)
        from PySide6.QtTest import QTest

        QTest.keyClick(quick, QtCore.Qt.Key_Escape)
        pump(300)
        check(not settings_window.is_open(), "Escape closes")
        check(abs(prefs.get("FitTolerance") - 0.05) < 1e-12,
              "Escape saves nothing")

        # The style settings, as in ShowRoom: a slider and four looks.
        FreeCADGui.runCommand("ScanLab_Settings")
        pump(400)
        state = settings_window._current
        quick, controller = state["quick"], state["controller"]
        click(quick, "section_panels")
        check(find(quick.rootObject(), "row_FontScale") is not None
              and find(quick.rootObject(), "row_SectionStyle") is not None,
              "Text size and Section style in Panels")
        controller.set("FontScale", 1.2)
        controller.trigger("choose:SectionStyle:1")
        click(quick, "okButton")
        pump(300)
        check(prefs.get("SectionStyle") == "Inset"
              and abs(prefs.get("FontScale") - 1.2) < 1e-9, "styles saved")
        from scanlab.ui.bridge import make_theme

        theme = make_theme()
        check(theme["sectionStyle"] == "Inset" and theme["font"] == 18,
              "the theme uses them")
        for look in ("Inset", "Outset", "Outline"):
            prefs.put("SectionStyle", look)
            FreeCADGui.runCommand("ScanLab_Settings")
            pump(400)
            click(settings_window._current["quick"], "section_panels")
            screenshot("settings_style_" + look.lower())
            settings_window.close()
            pump(300)

        # Open again, then a document with a panel: independent.
        FreeCADGui.runCommand("ScanLab_Settings")
        pump(300)
        doc = FreeCAD.newDocument("ScanLabSettings")
        doc.addObject("Sketcher::SketchObject", "Sketch")
        doc.recompute()
        FreeCAD.closeDocument(doc.Name)
        pump(300)
        check(settings_window.is_open(), "closing a document leaves it")
        settings_window.close()
        pump(300)
        check(lifecycle.registry().scopes() == [],
              f"no hooks left ({lifecycle.registry().scopes()})")
        log("ALL CHECKS PASSED")
    finally:
        for name, value in original.items():
            prefs.put(name, value)


def SCOPE_GONE(lifecycle):  # noqa: N802
    from scanlab.ui.settings_window import SCOPE

    return SCOPE not in lifecycle.registry().scopes()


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
