# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The panel: one QML page in FreeCAD's task panel, as in Part Design.

* The task box gives the title, the icon and the OK / Cancel buttons; OK
  calls the controller's "apply", Cancel its "cancel". A controller with
  ``has_apply = True`` also gets an Apply button, which calls its
  "apply_keep": the change is made and the panel stays open, for more
  changes on top (Cancel then closes without undoing what was applied,
  as in FreeCAD's own dialogs). The page itself is
  a ``QQuickWidget`` as tall as its content: the task panel scrolls.
* One panel at a time, and none while another task (a sketch, a Part
  Design feature) is open: FreeCAD's task panel holds one dialog.
* Each panel has the lifecycle scope ``panel``, bound to its document.
  Releasing the scope closes the panel, and closing the panel releases
  the scope: whichever happens first (OK, Cancel, the document closing),
  every hook the panel installed goes with it.
* The task dialog is never closed from inside a QML signal handler (that
  deletes the widget the handler runs in and ends FreeCAD with qFatal):
  the widget is hidden at once and the dialog closed by a zero timer.
"""

from __future__ import annotations

from typing import Any

from scanlab import QML, icon, lifecycle
from scanlab.i18n import translate
from scanlab.ui.bridge import Controller, make_bridge, make_theme

SCOPE = "panel"
MIN_WIDTH = 300  # px at 15 px text

_current: dict[str, Any] = {}


def quick_usable() -> bool:
    """True when Qt Quick can draw here (as ShowRoom checks it).

    On Windows Qt 6 defaults to Direct3D, and QML panels inside FreeCAD's
    OpenGL window stay empty: OpenGL is asked for before the first
    QQuickWidget exists.
    """
    try:
        from PySide6 import QtQuickWidgets  # noqa: F401
        from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    except ImportError:
        return False
    api = QSGRendererInterface.GraphicsApi
    if QQuickWindow.graphicsApi() not in (api.OpenGL, api.OpenGLRhi):
        QQuickWindow.setGraphicsApi(api.OpenGL)
    return QQuickWindow.graphicsApi() in (api.OpenGL, api.OpenGLRhi)


def current() -> Controller | None:
    """The controller of the open panel, if any."""
    return _current.get("controller")


def other_task_open() -> bool:
    """True while a task that isn't a ScanLab panel is open."""
    import FreeCADGui

    return bool(FreeCADGui.Control.activeDialog()) and not _current


def open_panel(controller: Controller, icon_name: str) -> bool:
    """Show ``controller``'s panel in the task panel.

    The task box takes its title from the controller's state.

    False when it can't be shown: another task is open (the user is told),
    or Qt Quick is missing.
    """
    import FreeCAD
    import FreeCADGui
    from PySide import QtCore, QtGui

    close_now()
    if FreeCADGui.Control.activeDialog():
        FreeCAD.Console.PrintWarning(translate(
            "ScanLab", "ScanLab: close the open task first.") + "\n")
        return False
    if not quick_usable():
        FreeCAD.Console.PrintWarning(
            "ScanLab: Qt Quick is not available here: the panels can't "
            "be shown. Use the property editor instead.\n")
        return False
    registry = lifecycle.registry()
    registry.open(SCOPE, controller.document)
    theme = make_theme()
    bridge = make_bridge(controller, theme)
    from PySide6 import QtQuickWidgets

    quick = QtQuickWidgets.QQuickWidget()
    quick.setClearColor(QtGui.QColor(theme["window"]))
    quick.setResizeMode(quick.ResizeMode.SizeRootObjectToView)
    quick.setMinimumWidth(int(MIN_WIDTH * theme["s"]))
    quick.setFocusPolicy(QtCore.Qt.StrongFocus)
    quick.rootContext().setContextProperty("bridge", bridge)
    quick.setSource(QtCore.QUrl.fromLocalFile(str(QML / controller.qml)))
    if quick.status() != quick.Status.Ready:
        for error in quick.errors():
            FreeCAD.Console.PrintError(f"ScanLab QML: {error.toString()}\n")
        quick.deleteLater()
        registry.release(SCOPE)
        return False
    # The bridge lives as long as the widget: QML never sees it vanish.
    bridge.setParent(quick)
    quick.setWindowTitle(str(controller.state().get("title", "ScanLab")))
    quick.setWindowIcon(QtGui.QIcon(icon(icon_name)))
    task = TaskPanel(quick, bridge, bool(getattr(controller, "has_apply",
                                                 False)))
    _current.update(controller=controller, quick=quick, bridge=bridge,
                    theme=theme, task=task)
    bridge.heightChanged.connect(registry.guard(SCOPE, _set_height))
    registry.add(SCOPE, _teardown)
    _set_height(float(quick.rootObject().property("wantedHeight") or 0))
    FreeCADGui.Control.showDialog(task)
    return True


def close() -> None:
    """Close the open panel, if any (safe from inside a QML handler)."""
    lifecycle.registry().release(SCOPE)


def close_now() -> None:
    """Close the open panel and its task at once (not from QML)."""
    task = _current.get("task")
    close()
    if task is not None:
        task.close_dialog()


def refresh() -> None:
    """Show the controller's state again (after a change elsewhere)."""
    bridge = _current.get("bridge")
    if bridge is not None:
        bridge.refresh()


def theme() -> dict[str, Any]:
    """The theme of the open panel (empty when none is open)."""
    return dict(_current.get("theme", {}))


class TaskPanel:
    """The task dialog FreeCAD shows: its page and its two buttons."""

    def __init__(self, quick: Any, bridge: Any,
                 with_apply: bool = False) -> None:
        self.form = quick
        self.bridge = bridge
        self.with_apply = with_apply
        self.alive = True

    def getStandardButtons(self) -> int:  # noqa: N802 - FreeCAD API
        """OK and Cancel, as every task; Apply too when asked."""
        from PySide import QtWidgets

        buttons = QtWidgets.QDialogButtonBox.StandardButton
        wanted = buttons.Ok | buttons.Cancel
        if self.with_apply:
            wanted |= buttons.Apply
        return int(wanted.value)

    def clicked(self, button: Any) -> None:
        """A button other than OK and Cancel: Apply, panel stays open."""
        from PySide import QtWidgets

        apply = QtWidgets.QDialogButtonBox.StandardButton.Apply
        # FreeCAD passes the enum (Qt 6) or its number: compare numbers.
        pressed = getattr(button, "value", button)
        if self.alive and self.with_apply and int(pressed) == int(
                apply.value):
            self.bridge.trigger("apply_keep")

    def accept(self) -> bool:
        """OK: apply; the task stays open when applying failed."""
        return self._button("apply")

    def reject(self) -> bool:
        """Cancel."""
        return self._button("cancel")

    def _button(self, action: str) -> bool:
        if self.alive:
            self.bridge.trigger(action)
        if _current.get("task") is self:
            return False  # still open: the page shows what went wrong
        # The panel closed itself: FreeCAD takes the dialog down now.
        self.alive = False
        return True

    def close_dialog(self) -> None:
        """Take this task off the task panel, if it is still there."""
        if not self.alive:
            return
        self.alive = False
        import FreeCADGui

        if FreeCADGui.Control.activeDialog():
            FreeCADGui.Control.closeDialog()


def _teardown() -> None:
    from PySide import QtCore

    state = dict(_current)
    _current.clear()
    quick, controller = state.get("quick"), state.get("controller")
    task = state.get("task")
    if quick is not None:
        try:
            quick.hide()
        except RuntimeError:
            pass  # deleted with its dialog already
    if task is not None and task.alive:
        # Not from OK / Cancel (they let FreeCAD close the dialog): later,
        # out of any QML handler that may be running.
        QtCore.QTimer.singleShot(0, task.close_dialog)
    if controller is not None:
        controller.closed()


def _set_height(height: float) -> None:
    """Ask for the page's height; it is given once QML is done drawing.

    QML reports a new height from inside its layout or its drawing:
    resizing the widget right there makes Qt Quick start a frame inside
    the one it is drawing ("QQuickRenderControl: beginFrame() must be
    followed by a call to endFrame()") and the height binding loop on
    itself. So the height waits for the event loop, and the requests
    that come before it count once.
    """
    from PySide import QtCore

    quick = _current.get("quick")
    if quick is None or height <= 0:
        return
    _current["wanted_height"] = height
    timer = _current.get("height_timer")
    if timer is None:
        timer = QtCore.QTimer(quick)    # goes with the widget
        timer.setSingleShot(True)
        timer.setInterval(0)
        timer.timeout.connect(_apply_height)
        _current["height_timer"] = timer
    timer.start()


def _apply_height() -> None:
    quick = _current.get("quick")
    height = _current.get("wanted_height", 0)
    if quick is None or height <= 0:
        return
    new = round(height) + 2
    heights = _current.setdefault("heights", [])
    if heights and heights[-1] == new:
        return
    # Two heights in turn: a scroll bar that comes with the taller one
    # narrows the page, which then wants the shorter one. Keep the taller.
    if len(heights) >= 2 and heights[-2] == new:
        new = max(new, heights[-1])
        if new == heights[-1]:
            return
    heights.append(new)
    del heights[:-4]
    try:
        quick.setFixedHeight(new)
    except RuntimeError:
        pass  # the widget went with its dialog
