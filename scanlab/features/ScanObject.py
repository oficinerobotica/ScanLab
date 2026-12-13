# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The scan as a document object: data in the file, drawn with a proxy.

The scan is stored inside the ``.FCStd`` (``App::PropertyFileIncluded``,
an ``.npz`` archive, see ``core.scandata``) in the units of the file it
came from. ``Unit`` and ``Scale`` turn it into millimetres when it is
recomputed, so changing them never needs the original file. The archive
also holds the navigation proxy, so opening a document doesn't simplify
the mesh again.

The view provider draws the full scan and its proxy under a switch, and
asks ``viewport.navigation_lod`` to flip it while a view moves. A double
click in the tree opens the scan's panel. It doesn't use FreeCAD's edit
mode: the panel floats and stays open while other tools (Sketcher) take
the edit mode for themselves.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from scanlab import icon, lifecycle, prefs
from scanlab.core import lod, units
from scanlab.core.scandata import ScanData, load_archive, save_archive
from scanlab.i18n import QT_TRANSLATE_NOOP

GROUP = QT_TRANSLATE_NOOP("App::Property", "Scan")
VIEW_GROUP = QT_TRANSLATE_NOOP("App::Property", "Scan display")
READ_ONLY, HIDDEN = 1, 2  # FreeCAD editor modes

#: (type, name, tooltip, editor mode) of the object's properties.
PROPERTIES = (
    ("App::PropertyFileIncluded", "Data",
     QT_TRANSLATE_NOOP("App::Property", "The scan, stored in the document"),
     HIDDEN),
    ("App::PropertyString", "SourceFile",
     QT_TRANSLATE_NOOP("App::Property", "File the scan was imported from"),
     READ_ONLY),
    ("App::PropertyString", "Format",
     QT_TRANSLATE_NOOP("App::Property", "Format of the source file"),
     READ_ONLY),
    ("App::PropertyEnumeration", "Unit",
     QT_TRANSLATE_NOOP("App::Property", "Unit of the numbers in the file"),
     0),
    ("App::PropertyFloat", "Scale",
     QT_TRANSLATE_NOOP("App::Property", "Extra scale factor"), 0),
    ("App::PropertyInteger", "ProxyTriangles",
     QT_TRANSLATE_NOOP("App::Property",
                       "Triangles (or points) of the proxy shown while the "
                       "view moves"), 0),
    ("App::PropertyInteger", "Points",
     QT_TRANSLATE_NOOP("App::Property", "Number of points"), READ_ONLY),
    ("App::PropertyInteger", "Triangles",
     QT_TRANSLATE_NOOP("App::Property", "Number of triangles"), READ_ONLY),
    ("App::PropertyVectorDistance", "Size",
     QT_TRANSLATE_NOOP("App::Property", "Size of the bounding box"),
     READ_ONLY),
    ("App::PropertyInteger", "Revision",
     QT_TRANSLATE_NOOP("App::Property", "Changes when the scan is rebuilt"),
     HIDDEN),
)


@dataclass
class _Cache:
    """What a scan object keeps in memory and never saves."""

    raw: ScanData | None = None
    raw_proxy: ScanData | None = None
    proxy_budget: int = 0
    scan: ScanData | None = None  # in millimetres
    proxy: ScanData | None = None
    factor: float = 0.0


class ScanObject:
    """Proxy of a scan document object (App::GeometryPython)."""

    def __init__(self, obj: Any) -> None:
        obj.Proxy = self
        self.add_properties(obj)

    @staticmethod
    def add_properties(obj: Any) -> None:
        """Add the properties a scan needs (missing ones only)."""
        for kind, name, tip, mode in PROPERTIES:
            if name in obj.PropertiesList:
                continue
            obj.addProperty(kind, name, GROUP, tip)
            obj.setEditorMode(name, mode)
            if name == "Unit":
                obj.Unit = list(units.UNITS)
                obj.Unit = units.DEFAULT_UNIT
            elif name == "Scale":
                obj.Scale = 1.0
            elif name == "ProxyTriangles":
                obj.ProxyTriangles = int(prefs.get("ProxyTriangles"))

    def onDocumentRestored(self, obj: Any) -> None:  # noqa: N802
        """Add properties newer versions introduced."""
        self.add_properties(obj)

    def onChanged(self, obj: Any, prop: str) -> None:  # noqa: N802
        """Forget the loaded scan when the stored one is replaced."""
        if prop == "Data":
            self._cache().raw = None

    def execute(self, obj: Any) -> None:
        """Apply unit and scale, refresh the counts, redraw."""
        scan = self.scan(obj)
        if scan is None:
            return
        _set(obj, "Points", scan.point_count)
        _set(obj, "Triangles", scan.triangle_count)
        import FreeCAD

        _set(obj, "Size", FreeCAD.Vector(*map(float, scan.size())))
        obj.Revision = obj.Revision + 1

    def dumps(self) -> None:
        """Nothing to save beyond the properties."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore beyond the properties."""
        del state

    # ---------------------------------------------------------- data
    def _cache(self) -> _Cache:
        # Restored objects skip __init__: the cache appears on first use.
        cache: _Cache | None = self.__dict__.get("_memory")
        if cache is None:
            cache = self.__dict__["_memory"] = _Cache()
        return cache

    def raw(self, obj: Any) -> ScanData | None:
        """The scan as stored, in the units of its file."""
        cache = self._cache()
        if cache.raw is None and obj.Data:
            try:
                cache.raw, cache.raw_proxy, cache.proxy_budget = (
                    load_archive(obj.Data)
                )
            except (OSError, ValueError) as error:
                lifecycle.report_error(f"{obj.Label}: reading the scan",
                                       error)
                return None
            cache.scan = None
        return cache.raw

    def scan(self, obj: Any) -> ScanData | None:
        """The scan in millimetres, in the object's own coordinates."""
        raw = self.raw(obj)
        if raw is None:
            return None
        cache = self._cache()
        factor = units.factor(obj.Unit) * float(obj.Scale)
        if cache.proxy_budget != obj.ProxyTriangles:
            cache.raw_proxy = lod.make_proxy(raw, obj.ProxyTriangles)
            cache.proxy_budget = obj.ProxyTriangles
            cache.scan = None
        if cache.scan is None or cache.factor != factor:
            cache.scan = raw.scaled(factor)
            raw_proxy = cache.raw_proxy
            cache.proxy = None if raw_proxy is None else raw_proxy.scaled(
                factor)
            cache.factor = factor
        return cache.scan

    def proxy(self, obj: Any) -> ScanData | None:
        """The navigation proxy in millimetres, or None for a light scan."""
        self.scan(obj)
        return self._cache().proxy

    def store(self, obj: Any, scan: ScanData) -> None:
        """Keep ``scan`` (in file units) in the document, with its proxy."""
        budget = int(obj.ProxyTriangles)
        proxy = lod.make_proxy(scan, budget)
        folder = Path(tempfile.mkdtemp(prefix="scanlab-"))
        try:
            path = folder / f"{obj.Name}.npz"
            save_archive(path, scan, proxy, budget)
            obj.Data = str(path)  # FreeCAD copies it into the document
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        cache = self._cache()
        cache.raw, cache.raw_proxy, cache.proxy_budget = scan, proxy, budget
        cache.scan = None

    def save_proxy(self, obj: Any) -> None:
        """Store the proxy again after ``ProxyTriangles`` changed."""
        raw = self.raw(obj)
        if raw is not None:
            self.store(obj, raw)


def _set(obj: Any, name: str, value: Any) -> None:
    """Set a property only when it changes (each set notifies)."""
    if getattr(obj, name) != value:
        setattr(obj, name, value)


def is_scan(obj: Any) -> bool:
    """True for a ScanLab scan object."""
    return isinstance(getattr(obj, "Proxy", None), ScanObject)


def make_scan(
    document: Any,
    scan: ScanData,
    label: str,
    source: str = "",
    unit: str = units.DEFAULT_UNIT,
    scale: float = 1.0,
    budget: int | None = None,
) -> Any:
    """A new scan object in ``document`` holding ``scan``."""
    obj = document.addObject("App::GeometryPython", "Scan")
    ScanObject(obj)
    obj.Label = label
    obj.SourceFile = source
    obj.Format = Path(source).suffix.lstrip(".").upper()
    obj.Unit = unit
    obj.Scale = scale
    if budget is not None:
        obj.ProxyTriangles = budget
    obj.Proxy.store(obj, scan)
    if obj.ViewObject is not None:
        ViewProviderScan(obj.ViewObject)
    return obj


# ------------------------------------------------------------ view provider
VIEW_PROPERTIES = (
    ("App::PropertyColor", "ScanColor",
     QT_TRANSLATE_NOOP("App::Property", "Colour of a scan without colours")),
    ("App::PropertyBool", "UseScanColors",
     QT_TRANSLATE_NOOP("App::Property", "Show the colours of the scan")),
    ("App::PropertyFloatConstraint", "PointSize",
     QT_TRANSLATE_NOOP("App::Property", "Size of points, in pixels")),
    ("App::PropertyEnumeration", "NavigationProxy",
     QT_TRANSLATE_NOOP("App::Property",
                       "When the lighter proxy replaces the scan")),
)
PROXY_MODES = ["Auto", "Always", "Never"]
DEFAULT_COLOR = (0.70, 0.72, 0.76)
#: Painted regions are drawn as points of this size, over the surface.
REGION_POINT_SIZE = 4.0


class ViewProviderScan:
    """Draws a scan: shaded or as points, full or proxy."""

    def __init__(self, vobj: Any) -> None:
        vobj.Proxy = self
        self.add_properties(vobj)

    @staticmethod
    def add_properties(vobj: Any) -> None:
        """Add the view properties (missing ones only)."""
        for kind, name, tip in VIEW_PROPERTIES:
            if name in vobj.PropertiesList:
                continue
            vobj.addProperty(kind, name, VIEW_GROUP, tip)
            if name == "ScanColor":
                vobj.ScanColor = DEFAULT_COLOR
            elif name == "UseScanColors":
                vobj.UseScanColors = True
            elif name == "PointSize":
                vobj.PointSize = (2.0, 1.0, 20.0, 0.5)
            elif name == "NavigationProxy":
                vobj.NavigationProxy = PROXY_MODES

    def attach(self, vobj: Any) -> None:
        """Build the nodes (data comes later, in ``rebuild``)."""
        from pivy import coin

        from scanlab.viewport.scan_nodes import ScanNodes

        self.add_properties(vobj)
        self.vobj = vobj
        self.document = vobj.Object.Document.Name
        self.has_proxy = False
        self.navigating = False
        self.full, self.light = ScanNodes(), ScanNodes()
        self.material = coin.SoMaterial()
        self.style = coin.SoDrawStyle()
        offset = coin.SoPolygonOffset()  # painted points stay in front
        self.shaded_switch = coin.SoSwitch()
        self.points_switch = coin.SoSwitch()
        self.shaded_switch.addChild(self.full.shaded)
        self.shaded_switch.addChild(self.light.shaded)
        self.points_switch.addChild(self.full.point_view)
        self.points_switch.addChild(self.light.point_view)
        self.regions = coin.SoSeparator()
        self.curves = coin.SoSeparator()
        shaded, points = coin.SoSeparator(), coin.SoSeparator()
        for node in (self.material, self.style, offset, self.shaded_switch,
                     self.regions, self.curves):
            shaded.addChild(node)
        for node in (self.material, self.style, self.points_switch,
                     self.regions, self.curves):
            points.addChild(node)
        vobj.addDisplayMode(shaded, "Shaded")
        vobj.addDisplayMode(points, "Points")
        self._apply_look(vobj)
        self.scope = lifecycle.registry().open(
            f"scan:{self.document}:{vobj.Object.Name}", self.document)
        lifecycle.registry().add(self.scope, self._stop_following)
        # A restored document may not call updateData: draw on the next
        # turn of the event loop in any case.
        lifecycle.registry().later(self.scope, self.rebuild)

    def getDisplayModes(self, vobj: Any) -> list[str]:  # noqa: N802
        """Display modes offered in the View properties."""
        del vobj
        return ["Shaded", "Points"]

    def getDefaultDisplayMode(self) -> str:  # noqa: N802
        """Display mode of a new scan."""
        return "Shaded"

    def setDisplayMode(self, mode: str) -> str:  # noqa: N802
        """Display modes map one to one to our nodes."""
        return mode

    def updateData(self, obj: Any, prop: str) -> None:  # noqa: N802
        """Redraw after the scan was recomputed."""
        del obj
        if prop == "Revision" and hasattr(self, "full"):
            self.rebuild()

    def onChanged(self, vobj: Any, prop: str) -> None:  # noqa: N802
        """Follow the view properties."""
        if not hasattr(self, "full"):
            return
        if prop in ("ScanColor", "PointSize", "UseScanColors"):
            self._apply_look(vobj)
        elif prop == "NavigationProxy":
            self._follow_navigation()

    def _apply_look(self, vobj: Any) -> None:
        if "ScanColor" in vobj.PropertiesList:
            self.material.diffuseColor = vobj.ScanColor[:3]
        if "PointSize" in vobj.PropertiesList:
            self.style.pointSize = vobj.PointSize
        if "UseScanColors" in vobj.PropertiesList:
            for nodes in (self.full, self.light):
                nodes.show_colors(
                    vobj.UseScanColors and self._has_colors())

    def _has_colors(self) -> bool:
        obj = self.vobj.Object
        scan = obj.Proxy.raw(obj) if is_scan(obj) else None
        return scan is not None and scan.colors is not None

    def rebuild(self) -> None:
        """Fill the nodes from the object's scan and proxy."""
        obj = self.vobj.Object
        if not is_scan(obj):
            return
        use_colors = bool(self.vobj.UseScanColors)
        self.full.show(obj.Proxy.scan(obj), use_colors)
        proxy = obj.Proxy.proxy(obj)
        self.light.show(proxy, use_colors)
        self.has_proxy = proxy is not None
        self._follow_navigation()

    # --------------------------------------------------------- navigation
    def _follow_navigation(self) -> None:
        from scanlab.viewport import navigation_lod

        if self.has_proxy and self.vobj.NavigationProxy == "Auto":
            navigation_lod.register(self.document, self)
        else:
            navigation_lod.unregister(self.document, self)
        self._show_switches()

    def _stop_following(self) -> None:
        from scanlab.viewport import navigation_lod

        navigation_lod.unregister(self.document, self)

    def set_navigating(self, moving: bool) -> None:
        """Show the proxy while a view moves (navigation_lod calls it)."""
        self.navigating = moving
        self._show_switches()

    def _show_switches(self) -> None:
        mode = self.vobj.NavigationProxy
        light = self.has_proxy and (
            mode == "Always" or (mode == "Auto" and self.navigating))
        which = 1 if light else 0
        for switch in (self.shaded_switch, self.points_switch):
            if switch.whichChild.getValue() != which:
                switch.whichChild = which

    # ------------------------------------------------------------ regions
    def show_regions(
        self, regions: list[tuple[Any, tuple[float, float, float]]]
    ) -> None:
        """Draw painted regions: (points (N, 3) in mm, colour) pairs."""
        from pivy import coin

        from scanlab.viewport.scan_nodes import _fill

        self.regions.removeAllChildren()
        for points, color in regions:
            if len(points) == 0:
                continue
            group = coin.SoSeparator()
            unlit = coin.SoLightModel()
            unlit.model = coin.SoLightModel.BASE_COLOR
            material = coin.SoMaterial()
            material.diffuseColor = color
            style = coin.SoDrawStyle()
            style.pointSize = REGION_POINT_SIZE
            coords = coin.SoCoordinate3()
            _fill(coords.point, points)
            dots = coin.SoPointSet()
            dots.numPoints = len(points)
            for node in (unlit, material, style, coords, dots):
                group.addChild(node)
            self.regions.addChild(group)

    def show_curves(
        self, curves: list[tuple[Any, tuple[float, float, float], float]]
    ) -> None:
        """Draw polylines on the scan: (points (N, 3) in mm, colour, width).

        A section lies on the scan's surface: the shaded scan is pushed
        back (its polygon offset), so the lines stay in front.
        """
        from pivy import coin

        from scanlab.viewport.scan_nodes import _fill

        if not hasattr(self, "curves"):
            return
        self.curves.removeAllChildren()
        for points, color, width in curves:
            if len(points) < 2:
                continue
            group = coin.SoSeparator()
            unlit = coin.SoLightModel()
            unlit.model = coin.SoLightModel.BASE_COLOR
            material = coin.SoMaterial()
            material.diffuseColor = color
            style = coin.SoDrawStyle()
            style.lineWidth = width
            coords = coin.SoCoordinate3()
            _fill(coords.point, np.asarray(points, dtype=np.float32))
            line = coin.SoLineSet()
            line.numVertices = len(points)
            for node in (unlit, material, style, coords, line):
                group.addChild(node)
            self.curves.addChild(group)

    # --------------------------------------------------------------- tree
    def claimChildren(self) -> list[Any]:  # noqa: N802
        """Alignments, fits and sections of this scan sit under it."""
        from scanlab.features.AlignFrame import is_align_frame
        from scanlab.features.FitPrimitive import is_fit
        from scanlab.features.SectionSketch import is_section

        obj = self.vobj.Object
        return [
            o for o in obj.InList
            if (is_align_frame(o) or is_fit(o) or is_section(o))
            and getattr(o, "Scan", None) == obj
        ]

    def doubleClicked(self, vobj: Any) -> bool:  # noqa: N802
        """Open the scan's panel, as Part Design opens a feature's task."""
        from scanlab.ui import import_panel

        import_panel.edit(vobj.Object)
        return True

    def setupContextMenu(self, vobj: Any, menu: Any) -> None:  # noqa: N802
        """Entries of the right-click menu in the tree."""
        from scanlab.i18n import translate

        settings = menu.addAction(translate("ScanLab", "Scan settings…"))
        settings.triggered.connect(lambda: self.doubleClicked(vobj))
        align = menu.addAction(translate("ScanLab", "Align 3-2-1…"))
        align.triggered.connect(lambda: self._align(vobj))
        fit = menu.addAction(translate("ScanLab", "Fit primitive…"))
        fit.triggered.connect(lambda: self._fit(vobj))
        cut = menu.addAction(translate("ScanLab", "Section to sketch…"))
        cut.triggered.connect(lambda: self._section(vobj))

    @staticmethod
    def _align(vobj: Any) -> None:
        from scanlab.ui import align_panel

        try:
            align_panel.start(vobj.Object)
        except Exception as error:  # noqa: BLE001 - Qt slot
            lifecycle.report_error("Align 3-2-1", error)

    @staticmethod
    def _fit(vobj: Any) -> None:
        from scanlab.ui import fit_panel

        try:
            fit_panel.start(vobj.Object)
        except Exception as error:  # noqa: BLE001 - Qt slot
            lifecycle.report_error("Fit primitive", error)

    @staticmethod
    def _section(vobj: Any) -> None:
        from scanlab.ui import section_panel

        try:
            section_panel.start(vobj.Object)
        except Exception as error:  # noqa: BLE001 - Qt slot
            lifecycle.report_error("Section to sketch", error)

    def onDelete(self, vobj: Any, subelements: Any) -> bool:  # noqa: N802
        """Remove the hooks of a scan that is deleted."""
        del vobj, subelements
        lifecycle.registry().release(self.scope)
        return True

    def getIcon(self) -> str:  # noqa: N802
        """Icon in the tree."""
        return icon("ScanObject.svg")

    def dumps(self) -> None:
        """Nothing to save beyond the properties."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore beyond the properties."""
        del state
