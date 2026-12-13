# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The theme of the panels, and the bridge between a panel and its QML.

The theme follows the running FreeCAD theme exactly as ShowRoom's panels
do (``dtpanels/bridge.py`` there): colours are read from the palette and
from a probe of FreeCAD's own styled widgets, the accent from the theme's
accent colour. The style settings are ShowRoom's too: Text size
(``FontScale``, 0.8 to 1.4 on its slider) and Section style (Flat, Inset,
Outset, Outline). ScanLab's text is larger: 15 px at a Text size of 1.

A *controller* (``import_panel``, ``align_panel``) holds a panel's state
and logic. The bridge shows its ``state()`` to QML and forwards QML's
calls; an exception in a controller becomes the panel's error line and
never reaches Qt.
"""

from __future__ import annotations

from functools import cache
from typing import Any, Protocol

from scanlab import lifecycle, prefs

BASE_FONT_PX = 15
#: Text size typed out of these bounds is brought back in (as in ShowRoom).
FONT_SCALE_LIMITS = (0.5, 2.0)
SECTION_STYLES = ("Flat", "Inset", "Outset", "Outline")


class Controller(Protocol):
    """What a panel's logic offers to the bridge and the host."""

    qml: str  #: file name in ui/qml
    document: str  #: name of the document the panel works on

    def state(self) -> dict[str, Any]:
        """Everything the QML shows."""

    def set(self, name: str, value: Any) -> None:
        """A control changed."""

    def trigger(self, action: str) -> None:
        """A button was pressed."""

    def closed(self) -> None:
        """The panel has closed, for whatever reason."""


# ------------------------------------------------------------------ theme
def _probe(cls: Any, parent: Any) -> tuple[Any, Any, Any]:
    """(background or None, font, text colour) of a styled FreeCAD widget.

    The background is None when the widget doesn't paint an opaque one.
    """
    from PySide import QtCore, QtGui, QtWidgets

    widget = cls(parent)
    try:
        widget.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
        widget.resize(48, 32)
        widget.ensurePolished()
        font = QtGui.QFontInfo(widget.font())
        image = QtGui.QImage(48, 32, QtGui.QImage.Format_ARGB32)
        image.fill(QtCore.Qt.transparent)
        widget.render(image, QtCore.QPoint(), QtGui.QRegion(),
                      QtWidgets.QWidget.DrawChildren)
        color = image.pixelColor(24, 24)
        text = QtGui.QColor(widget.palette().color(widget.foregroundRole()))
        return (color if color.alpha() == 255 else None), font, text
    finally:
        widget.deleteLater()


def make_theme() -> dict[str, Any]:
    """Colours and sizes matching the running FreeCAD theme."""
    import FreeCAD
    import FreeCADGui
    from PySide import QtGui, QtWidgets

    main = FreeCADGui.getMainWindow()
    palette = main.palette()
    window = QtGui.QColor(palette.color(QtGui.QPalette.Window))
    text = QtGui.QColor(palette.color(QtGui.QPalette.WindowText))
    accent = QtGui.QColor(palette.color(QtGui.QPalette.Highlight))
    family = QtWidgets.QApplication.font().family()
    try:
        background, font, foreground = _probe(QtWidgets.QLabel, main)
        family = font.family()
        if background is not None and abs(
                background.lightness() - foreground.lightness()) >= 80:
            window, text = background, foreground  # a stylesheet theme
    except RuntimeError:
        pass
    if abs(text.lightness() - window.lightness()) < 80:
        text = QtGui.QColor("#f2f2f2" if window.lightness() < 128
                            else "#1a1a1a")
    raw = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Themes"
                           ).GetUnsigned("ThemeAccentColor1", 0)
    if raw:
        accent = QtGui.QColor((raw >> 24) & 255, (raw >> 16) & 255,
                              (raw >> 8) & 255)
    dark = window.lightness() < 128

    def mix(a: Any, b: Any, k: float) -> str:
        return QtGui.QColor(
            int(a.red() + (b.red() - a.red()) * k),
            int(a.green() + (b.green() - a.green()) * k),
            int(a.blue() + (b.blue() - a.blue()) * k),
        ).name()

    card = mix(window, QtGui.QColor("#000000" if dark else "#ffffff"),
               0.30 if dark else 0.80)
    low, high = FONT_SCALE_LIMITS
    scale = min(max(float(prefs.get("FontScale")), low), high)
    style = prefs.get("SectionStyle")
    return {
        "dark": dark,
        "window": window.name(),
        "text": text.name(),
        "card": card,
        "field": mix(QtGui.QColor(card), text, 0.1 if dark else 0.07),
        "line": mix(window, text, 0.22),
        "muted": mix(window, text, 0.6),
        "accent": accent.name(),
        "accentText": "#ffffff" if accent.lightness() < 150 else "#101010",
        "ok": "#4cc38a" if dark else "#2e9e6b",
        "warn": "#e6b043" if dark else "#c98a12",
        "bad": "#f0736b" if dark else "#d6453d",
        "family": family,
        "font": round(BASE_FONT_PX * scale),
        "s": scale,
        "sectionStyle": style if style in SECTION_STYLES else "Flat",
        # the bevel of the Inset and Outset sections, as in ShowRoom
        "bevelLight": mix(window, QtGui.QColor("#ffffff"),
                          0.25 if dark else 0.85),
        "bevelDark": mix(window, QtGui.QColor("#000000"),
                         0.5 if dark else 0.2),
    }


# ----------------------------------------------------------------- bridge
def make_bridge(controller: Controller, theme: dict[str, Any]) -> Any:
    """The QObject QML sees as ``bridge``."""
    return _bridge_class()(controller, theme)


@cache
def _bridge_class() -> type:
    """The bridge's class, made on first use so Qt loads only in FreeCAD."""
    from PySide import QtCore

    class PanelBridge(QtCore.QObject):  # type: ignore[misc]
        stateChanged = QtCore.Signal()  # noqa: N815 - Qt naming
        heightChanged = QtCore.Signal(float)  # noqa: N815 - Qt naming

        def __init__(self, controller: Controller,
                     theme: dict[str, Any]) -> None:
            super().__init__()
            self.controller = controller
            self._theme = theme
            self._state: dict[str, Any] = {}
            self._error = ""
            self.refresh()

        def refresh(self) -> None:
            try:
                state = dict(self.controller.state())
            except Exception as error:  # noqa: BLE001 - Qt boundary
                lifecycle.report_error("panel", error)
                state = dict(self._state)
            state.setdefault("error", "")
            if self._error:
                state["error"] = self._error
            self._state = state
            self.stateChanged.emit()

        def _call(self, function: Any, *args: Any) -> None:
            try:
                function(*args)
                self._error = ""
            except Exception as error:  # noqa: BLE001 - Qt boundary
                lifecycle.report_error("panel", error)
                self._error = str(error)
            self.refresh()

        theme = QtCore.Property("QVariant", lambda self: self._theme,
                                constant=True)
        state = QtCore.Property("QVariant", lambda self: self._state,
                                notify=stateChanged)

        @QtCore.Slot(str, "QVariant")
        def set(self, name: str, value: Any) -> None:
            self._call(self.controller.set, name, value)

        @QtCore.Slot(str)
        def trigger(self, action: str) -> None:
            self._call(self.controller.trigger, action)

        @QtCore.Slot(float)
        def setContentHeight(self, height: float) -> None:  # noqa: N802
            self.heightChanged.emit(height)

    return PanelBridge
