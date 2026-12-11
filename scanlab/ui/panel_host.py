# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The floating panel: one QML card over the 3D view.

Like ShowRoom's in-view light panel, the card is a transparent
``QQuickWidget`` on top of the 3D view's own widget. It is not a FreeCAD
task dialog, on purpose: it stays open while the user creates a sketch,
which needs the task view and the edit mode for itself.

* One panel at a time: opening another closes the current one.
* The card is dragged by its header; its position is remembered and kept
  inside the view when the view is resized.
* Each panel has the lifecycle scope ``panel``, bound to its document.
  Releasing the scope closes the panel, and closing the panel releases
  the scope: whichever happens first (Cancel, Apply, the document or the
  view closing), every hook the panel installed goes with it.
* The widget is never deleted from inside a QML signal handler (that ends
  FreeCAD with qFatal): it is hidden at once and deleted by
  ``deleteLater`` once the handler has returned.
* Mouse events on the card are accepted, so they never reach the 3D view
  underneath (a wheel over a slider would zoom the view too).
"""

from __future__ import annotations

from functools import cache
from typing import Any

from scanlab import QML, lifecycle, prefs
from scanlab.ui.bridge import Controller, make_bridge, make_theme

SCOPE = "panel"
WIDTH = 340  # px at 15 px text
MARGIN = 14  # px from the edges of the view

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


def open_panel(controller: Controller) -> bool:
    """Show ``controller``'s panel over its document's 3D view.

    False when it can't be shown (no view, no Qt Quick).
    """
    close()
    import FreeCAD
    import FreeCADGui
    from PySide import QtCore

    if not quick_usable():
        FreeCAD.Console.PrintWarning(
            "ScanLab: Qt Quick is not available here: the panels can't "
            "be shown. Use the property editor instead.\n")
        return False
    view = _view_widget(FreeCADGui, controller.document)
    if view is None:
        return False
    registry = lifecycle.registry()
    registry.open(SCOPE, controller.document)
    theme = make_theme()
    bridge = make_bridge(controller, theme)
    quick = _quick_class()(view)
    quick.setAttribute(QtCore.Qt.WA_AlwaysStackOnTop, True)
    quick.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
    quick.setClearColor(QtCore.Qt.transparent)
    quick.setResizeMode(quick.ResizeMode.SizeRootObjectToView)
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
    _current.update(controller=controller, quick=quick, bridge=bridge,
                    view=view, theme=theme, height=0)
    bridge.heightChanged.connect(registry.guard(SCOPE, _set_height))
    bridge.dragged.connect(registry.guard(SCOPE, _drag))
    registry.event_filter(SCOPE, view, _view_event)
    registry.add(SCOPE, _teardown)
    token = id(quick)
    quick.destroyed.connect(lambda *_: _view_closed(token))
    _set_height(float(quick.rootObject().property("wantedHeight") or 0))
    quick.show()
    quick.raise_()
    return True


def close() -> None:
    """Close the open panel, if any (safe from inside a QML handler)."""
    lifecycle.registry().release(SCOPE)


def refresh() -> None:
    """Show the controller's state again (after a change elsewhere)."""
    bridge = _current.get("bridge")
    if bridge is not None:
        bridge.refresh()


def theme() -> dict[str, Any]:
    """The theme of the open panel (empty when none is open)."""
    return dict(_current.get("theme", {}))


def _view_closed(token: int) -> None:
    """The card went with its 3D view: release the panel's hooks.

    A card deleted after its panel closed is not the open one any more.
    """
    if id(_current.get("quick")) == token:
        lifecycle.registry().release(SCOPE)


def _teardown() -> None:
    state = dict(_current)
    _current.clear()
    quick, controller = state.get("quick"), state.get("controller")
    if quick is not None:
        try:
            quick.hide()
            quick.deleteLater()
        except RuntimeError:
            pass  # deleted with its view already
    if controller is not None:
        controller.closed()


def _view_widget(gui: Any, document: str) -> Any:
    """The widget of the active 3D view of ``document``."""
    gui_document = gui.getDocument(document)
    if gui_document is None:
        return None
    view = gui_document.ActiveView
    if not hasattr(view, "graphicsView"):
        views = gui_document.mdiViewsOfType("Gui::View3DInventor")
        view = views[0] if views else None
    return None if view is None else view.graphicsView()


def _set_height(height: float) -> None:
    _current["height"] = int(height) + 2
    _place()


def _drag(dx: float, dy: float) -> None:
    quick = _current.get("quick")
    if quick is None:
        return
    _place(quick.x() + int(dx), quick.y() + int(dy))
    prefs.put("PanelX", quick.x())
    prefs.put("PanelY", quick.y())


def _place(x: int | None = None, y: int | None = None) -> None:
    """Size the card to its content and keep it inside the view."""
    quick, view = _current.get("quick"), _current.get("view")
    if quick is None or view is None:
        return
    scale = float(_current.get("theme", {}).get("s", 1.0))
    width = int(WIDTH * scale)
    height = min(_current.get("height") or 400,
                 max(view.height() - 2 * MARGIN, 120))
    if x is None:
        x = int(prefs.get("PanelX"))
        x = MARGIN if x < 0 else x
    if y is None:
        y = int(prefs.get("PanelY"))
        y = MARGIN if y < 0 else y
    x = min(max(x, 0), max(view.width() - width, 0))
    y = min(max(y, 0), max(view.height() - height, 0))
    quick.setGeometry(x, y, width, height)


@cache
def _quick_class() -> type:
    """A QQuickWidget that keeps its mouse events from the 3D view."""
    from PySide6 import QtQuickWidgets

    base = QtQuickWidgets.QQuickWidget

    class PanelWidget(base):  # type: ignore[misc, valid-type]
        def _keep(self, handler: Any, event: Any) -> None:
            handler(self, event)
            event.accept()

        def mousePressEvent(self, event: Any) -> None:  # noqa: N802
            self._keep(base.mousePressEvent, event)

        def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
            self._keep(base.mouseReleaseEvent, event)

        def mouseDoubleClickEvent(self, event: Any) -> None:  # noqa: N802
            self._keep(base.mouseDoubleClickEvent, event)

        def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
            self._keep(base.mouseMoveEvent, event)

        def wheelEvent(self, event: Any) -> None:  # noqa: N802
            self._keep(base.wheelEvent, event)

        def contextMenuEvent(self, event: Any) -> None:  # noqa: N802
            event.accept()

    return PanelWidget


def _view_event(event: Any) -> bool:
    """Keep the card inside the 3D view when the view is resized."""
    from PySide import QtCore

    if event.type() == QtCore.QEvent.Resize:
        lifecycle.registry().later(SCOPE, _place)
    return False
