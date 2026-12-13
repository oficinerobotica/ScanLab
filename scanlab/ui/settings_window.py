# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""ScanLab's settings, in a window drawn like ShowRoom's preferences.

As in ShowRoom (``dtpanels/prefs_window.py``): the sections on the right
with a badge of the settings changed from their defaults, a search over
every setting, a title bar to drag the window by, and Reset section,
Cancel, Apply and OK at the bottom with a count of the changes not
applied yet. Nothing is saved before Apply or OK.

The window is its own frameless tool window above FreeCAD's main window,
not a widget laid over the 3D view: such an overlay didn't get the
mouse clicks on the maintainer's desktop. It is moved with the window
system's own move (``startSystemMove``), which works on Wayland too.

The settings are those of ``prefs`` (Mod/ScanLab in FreeCAD's parameter
tree). New values reach what is opened afterwards: a panel opened after
Apply uses the new text size, a scan imported after it the new proxy.
The window holds no FreeCAD hook; its lifecycle scope only makes sure it
goes when ScanLab releases everything.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from typing import Any

from scanlab import QML, ROOT, lifecycle, prefs
from scanlab.i18n import translate

SCOPE = "settings"
#: The sponsor's symbol, drawn after "Sponsored by Revopoint" in the
#: colour of the text when the file is there (see resources/sponsor/).
SPONSOR_MARK = "revopoint-mark.svg"
SPONSOR_FOLDER = ROOT / "resources" / "sponsor"


def sponsor_mark() -> dict[str, Any]:
    """The sponsor's symbol as SVG paths and their box, or {} without it.

    The window paints the paths itself, so the symbol takes the colour of
    the text of any FreeCAD theme.
    """
    path = SPONSOR_FOLDER / SPONSOR_MARK
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    box = re.search(r'viewBox="([^"]+)"', text)
    paths = re.findall(r'<path[^>]*\sd="([^"]+)"', text)
    if box is None or not paths:
        return {}
    x, y, width, height = (float(v) for v in box.group(1).split())
    return {"paths": paths, "x": x, "y": y, "width": width, "height": height}


#: Section icons: stroke paths on a 24 px grid, as in ShowRoom.
ICONS = {
    "scans": "M12 3l8 4.5v9L12 21l-8-4.5v-9zM8 9.5l4 2.3 4-2.3M12 11.8V17",
    "panels": "M4 4h16v16H4zM4 9h16M9 9v11",
    "fit": "M7 7v10a5 2 0 0 0 10 0V7M7 7a5 2 0 0 0 10 0 5 2 0 0 0-10 0z"
           "M12 2v20",
    "cut": "M3 15l5-4h13l-5 4zM7 14l2-1.5h3a2 1 0 0 1 4 0h2l-2 1.5z",
    "maintenance": "M14.5 5.5a4 4 0 0 0-5 5L4 16v4h4l5.5-5.5a4 4 0 0 0 5-5"
                   "l-2.5 2.5-2.5-.5-.5-2.5z",
}


@dataclass
class Param:
    """One setting as the window shows it."""

    name: str
    kind: str  #: "bool", "choice" or "number"
    label: str
    hint: str = ""
    options: list[Any] = field(default_factory=list)
    option_labels: list[str] = field(default_factory=list)
    unit: str = ""
    decimals: int = 0
    minimum: float = 0.0
    maximum: float = 0.0
    #: A number on a slider: the slider's ends and its step (a value
    #: typed elsewhere may go past the ends, up to minimum and maximum).
    slider: tuple[float, float, float] | None = None


@dataclass
class Section:
    """A page of settings."""

    key: str
    title: str
    hint: str
    params: list[Param]


def sections() -> list[Section]:
    """The pages of the window, in the user's language."""
    scans = [
        Param("ProxyTriangles", "number",
              translate("ScanLab", "Proxy of a new scan"),
              translate("ScanLab",
                        "Triangles (or points) drawn while the view moves"),
              decimals=0, minimum=1000, maximum=5_000_000),
        Param("ProxyDelayMs", "number",
              translate("ScanLab", "Full scan back after"),
              translate("ScanLab", "Time the view must stay still"),
              unit="ms", decimals=0, minimum=50, maximum=5000),
    ]
    # The same style settings as ShowRoom's "Panels" section.
    panels = [
        Param("FontScale", "number", translate("ScanLab", "Text size"),
              translate("ScanLab", "Applies to the panels opened next"),
              decimals=2, minimum=0.5, maximum=2.0,
              slider=(0.8, 1.4, 0.05)),
        Param("SectionStyle", "choice",
              translate("ScanLab", "Section style"),
              translate("ScanLab", "How the sections of the ScanLab panels "
                        "look; panels opened afterwards use it"),
              options=["Flat", "Inset", "Outset", "Outline"],
              option_labels=[translate("ScanLab", "Flat"),
                             translate("ScanLab", "Inset"),
                             translate("ScanLab", "Outset"),
                             translate("ScanLab", "Outline")]),
    ]
    fit = [
        Param("FitKind", "choice", translate("ScanLab", "Shape"),
              options=["Plane", "Cylinder", "Sphere", "Cone"],
              option_labels=[translate("ScanLab", "Plane"),
                             translate("ScanLab", "Cylinder"),
                             translate("ScanLab", "Sphere"),
                             translate("ScanLab", "Cone")]),
        Param("FitTolerance", "number",
              translate("ScanLab", "RANSAC tolerance"),
              translate("ScanLab",
                        "Largest distance of a point from the shape"),
              unit="mm", decimals=3, minimum=0.005, maximum=2.0),
        Param("FitRound", "bool",
              translate("ScanLab", "Round to a standard value")),
    ]
    cut = [
        Param("CutPlane", "choice", translate("ScanLab", "Plane"),
              options=["XY", "XZ", "YZ"],
              option_labels=["XY", "XZ", "YZ"]),
        Param("CutTolerance", "number", translate("ScanLab", "Tolerance"),
              translate("ScanLab", "Largest distance of the scanned points "
                        "from the sketch"),
              unit="mm", decimals=2, minimum=0.01, maximum=2.0),
        Param("CutAxisLines", "bool",
              translate("ScanLab", "Horizontal and vertical lines"),
              translate("ScanLab", "Lines close to the axes are made "
                        "horizontal and vertical")),
    ]
    return [
        Section("scans", translate("ScanLab", "Scans"),
                translate("ScanLab", "Importing and drawing heavy scans"),
                scans),
        Section("panels", translate("ScanLab", "Panels"),
                translate("ScanLab", "How the ScanLab panels look"), panels),
        Section("fit", translate("ScanLab", "Fit primitive"),
                translate("ScanLab", "What a new fit starts with"), fit),
        Section("cut", translate("ScanLab", "Section to sketch"),
                translate("ScanLab", "What a new section starts with"), cut),
        Section("maintenance", translate("ScanLab", "Maintenance"),
                translate("ScanLab", "Factory defaults"), []),
    ]


def _icon_url(path: str, color: str) -> str:
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
           'width="48" height="48" fill="none" stroke="%s" '
           'stroke-width="1.8" stroke-linecap="round" '
           'stroke-linejoin="round"><path d="%s"/></svg>' % (color, path))
    return "data:image/svg+xml;base64," + base64.b64encode(
        svg.encode()).decode()


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-9
        except (TypeError, ValueError):
            return False
    return bool(a == b)


class SettingsController:
    """State and actions of the settings window (no Qt in here)."""

    qml = "SettingsWindow.qml"
    document = ""

    def __init__(self, theme: dict[str, Any] | None = None,
                 read: Any = prefs.get, write: Any = prefs.put) -> None:
        self._read, self._write = read, write
        self.sections = sections()
        self.params = {p.name: p for s in self.sections for p in s.params}
        self.saved = {name: read(name) for name in self.params}
        self.values = dict(self.saved)
        self.current = self.sections[0].key
        self.query = ""
        theme = theme or {}
        muted = theme.get("muted", "#a3a7b0")
        accent = theme.get("accent", "#39c5bb")
        self.icons = {key: {"normal": _icon_url(path, muted),
                            "active": _icon_url(path, accent)}
                      for key, path in ICONS.items()}
        self.host: Any = None  #: the window, for moving and closing
        self.mark = sponsor_mark()

    # ------------------------------------------------------------- state
    def pending(self) -> int:
        """Settings changed in the window and not applied yet."""
        return sum(not _same(self.values[n], self.saved[n])
                   for n in self.params)

    def _changed(self, name: str) -> bool:
        return not _same(self.values[name], prefs.DEFAULTS[name])

    def _matches(self, param: Param) -> bool:
        words = self.query.strip().lower()
        return not words or words in (param.label + " " +
                                      param.hint).lower()

    def state(self) -> dict[str, Any]:
        """What SettingsWindow.qml shows."""
        searching = bool(self.query.strip())
        pages = []
        for section in self.sections:
            shown = [p for p in section.params if self._matches(p)]
            pages.append({
                "key": section.key,
                "title": section.title,
                "hint": section.hint,
                "icon": self.icons[section.key],
                "changed": sum(self._changed(p.name)
                               for p in section.params),
                "matches": len(shown),
                "shown": (len(shown) > 0) if searching
                else section.key == self.current,
                "params": [self._param(p) for p in shown],
            })
        return {
            "title": translate("ScanLab", "ScanLab settings"),
            "subtitle": translate(
                "ScanLab", "Saved for every document · Esc closes"),
            "sections": pages,
            "current": self.current,
            "currentIndex": [s.key for s in self.sections].index(
                self.current),
            "searching": searching,
            "query": self.query,
            "pending": self.pending(),
            "sponsorMark": self.mark,
        }

    def _param(self, p: Param) -> dict[str, Any]:
        value = self.values[p.name]
        return {
            "name": p.name,
            "kind": p.kind,
            "label": p.label,
            "hint": p.hint,
            "value": value,
            "index": next((i for i, o in enumerate(p.options)
                           if _same(o, value)), -1),
            "optionLabels": p.option_labels,
            "unit": p.unit,
            "decimals": p.decimals,
            "slider": list(p.slider or ()),
            "changed": self._changed(p.name),
        }

    # ----------------------------------------------------------- changes
    def set(self, name: str, value: Any) -> None:
        """A control changed: "section", "query" or a setting's name."""
        if name == "section":
            self.current = str(value)
            self.query = ""
        elif name == "query":
            self.query = str(value)
        elif name in self.params:
            self.values[name] = self._clean(self.params[name], value)

    def choose(self, name: str, index: int) -> None:
        """Option ``index`` of a choice setting."""
        self.values[name] = self.params[name].options[int(index)]

    @staticmethod
    def _clean(p: Param, value: Any) -> Any:
        default = prefs.DEFAULTS[p.name]
        if p.kind == "number":
            number = min(max(float(value), p.minimum), p.maximum)
            return int(round(number)) if isinstance(default, int) \
                else number
        return type(default)(value)

    def trigger(self, action: str) -> None:
        """A button: apply, ok, cancel, reset_section, reset_all, move."""
        if action.startswith("choose:"):
            _, name, index = action.split(":")
            self.choose(name, int(index))
        elif action.startswith("reset:"):
            name = action.split(":", 1)[1]
            self.values[name] = prefs.DEFAULTS[name]
        elif action == "reset_section":
            section = next(s for s in self.sections if s.key == self.current)
            for p in section.params:
                self.values[p.name] = prefs.DEFAULTS[p.name]
        elif action == "reset_all":
            for name in self.params:
                self.values[name] = prefs.DEFAULTS[name]
        elif action == "apply":
            self.apply()
        elif action == "ok":
            self.apply()
            close()
        elif action == "cancel":
            close()
        elif action == "move" and self.host is not None:
            self.host.start_move()

    def apply(self) -> None:
        """Save every setting that changed."""
        for name in self.params:
            if not _same(self.values[name], self.saved[name]):
                self._write(name, self.values[name])
                self.saved[name] = self._read(name)
                self.values[name] = self.saved[name]

    def closed(self) -> None:
        """Nothing to undo: unapplied changes are dropped."""


# ------------------------------------------------------------------ host
_current: dict[str, Any] = {}


def is_open() -> bool:
    """True while the settings window is shown."""
    return bool(_current)


def show() -> bool:
    """Open the settings window, or bring it forward; False if it can't."""
    import FreeCAD
    import FreeCADGui
    from PySide import QtCore, QtWidgets

    from scanlab.ui.bridge import make_bridge, make_theme
    from scanlab.ui.panel_host import quick_usable

    window = _current.get("window")
    if window is not None:
        window.show()
        window.raise_()
        window.activateWindow()
        return True
    if not quick_usable():
        FreeCAD.Console.PrintWarning(
            "ScanLab: Qt Quick is not available here: use Tools > Edit "
            "parameters > Mod/ScanLab instead.\n")
        return False
    from PySide6 import QtQuickWidgets

    theme = make_theme()
    controller = SettingsController(theme)
    bridge = make_bridge(controller, theme)
    main = FreeCADGui.getMainWindow()
    window = QtWidgets.QWidget(
        main, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint)
    window.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
    window.setWindowTitle(str(controller.state()["title"]))
    layout = QtWidgets.QVBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    quick = QtQuickWidgets.QQuickWidget(window)
    quick.setResizeMode(quick.ResizeMode.SizeRootObjectToView)
    quick.setClearColor(QtCore.Qt.transparent)
    quick.setAttribute(QtCore.Qt.WA_AlwaysStackOnTop, True)
    quick.setFocusPolicy(QtCore.Qt.StrongFocus)
    quick.rootContext().setContextProperty("bridge", bridge)
    quick.setSource(QtCore.QUrl.fromLocalFile(str(QML / controller.qml)))
    if quick.status() != quick.Status.Ready:
        for error in quick.errors():
            FreeCAD.Console.PrintError(f"ScanLab QML: {error.toString()}\n")
        window.deleteLater()
        return False
    bridge.setParent(quick)
    layout.addWidget(quick)
    s = float(theme["s"])
    width = min(int(900 * s), int(main.width() * 0.85))
    height = min(int(560 * s), int(main.height() * 0.85))
    window.resize(width, height)
    corner = main.mapToGlobal(QtCore.QPoint(
        (main.width() - width) // 2, max(40, (main.height() - height) // 2)))
    window.move(corner)
    controller.host = _Host(window)
    registry = lifecycle.registry()
    registry.open(SCOPE)
    registry.add(SCOPE, _teardown)
    _current.update(window=window, quick=quick, controller=controller,
                    bridge=bridge)
    window.show()
    window.raise_()
    window.activateWindow()
    quick.setFocus()
    return True


class _Host:
    """What the controller may ask of its window."""

    def __init__(self, window: Any) -> None:
        self.window = window

    def start_move(self) -> None:
        """Let the window system move the window with the mouse."""
        handle = self.window.windowHandle()
        if handle is not None:
            handle.startSystemMove()


def close() -> None:
    """Close the settings window (safe from inside a QML handler)."""
    lifecycle.registry().release(SCOPE)


def _teardown() -> None:
    from PySide import QtCore

    state = dict(_current)
    _current.clear()
    window = state.get("window")
    if window is not None:
        try:
            window.hide()
        except RuntimeError:
            return  # gone with the main window
        # Deleted later, out of the QML handler that may be running.
        QtCore.QTimer.singleShot(0, window.deleteLater)
