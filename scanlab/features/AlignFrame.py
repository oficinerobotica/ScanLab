# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""An alignment of a scan: 3-2-1 from painted regions, or PCA.

The object keeps what defines the alignment (painted vertex indices,
feature kinds, target axes, flips), so a double click reopens it for
changes. Regions are indices into the scan's vertices, which live in the
scan's own coordinates: the alignment comes out the same however the scan
is placed, and moving the scan with it changes nothing on the next
recompute.

Recomputing only works out ``Frame`` (scan coordinates to aligned ones)
and the quality figures. Using the result, moving the scan or placing a
local coordinate system, is the panel's Apply, one undo step, and never
happens in ``execute``: an object that changes another while recomputing
makes FreeCAD recompute again.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np
import numpy.typing as npt

from scanlab import icon
from scanlab.core import alignment
from scanlab.core.alignment import Alignment, AlignmentError, Options
from scanlab.i18n import QT_TRANSLATE_NOOP

GROUP = QT_TRANSLATE_NOOP("App::Property", "Alignment")
READ_ONLY, HIDDEN = 1, 2

METHODS = ["3-2-1", "PCA"]
RESULTS = ["Move scan", "Create LCS"]
SECONDARY_KINDS = ["Plane", "Line", "None"]
TERTIARY_KINDS = ["Point", "Plane", "None"]
AXES = ["Z", "Y", "X"]
#: Coordinate system types to try for "Create LCS", newest first.
LCS_TYPES = ("Part::LocalCoordinateSystem", "PartDesign::CoordinateSystem")

Indices = npt.NDArray[np.int64]


def _no_indices() -> Indices:
    return np.zeros(0, dtype=np.int64)


@dataclass
class Settings:
    """Everything that defines an alignment, apart from the scan."""

    method: str = "3-2-1"
    primary: Indices = field(default_factory=_no_indices)
    secondary_kind: str = "Plane"
    secondary: Indices = field(default_factory=_no_indices)
    tertiary_kind: str = "Point"
    tertiary: Indices = field(default_factory=_no_indices)
    primary_axis: str = "Z"
    secondary_axis: str = "X"
    flip_primary: bool = False
    flip_secondary: bool = False
    result: str = "Move scan"

    def options(self) -> Options:
        """The target axes and flips, for ``core.alignment``."""
        return Options(self.primary_axis, self.secondary_axis,
                       self.flip_primary, self.flip_secondary)


def compute(vertices: npt.ArrayLike, settings: Settings) -> Alignment:
    """The alignment ``settings`` describe, on a scan's vertices."""
    if settings.method == "PCA":
        return alignment.align_pca(vertices)
    return alignment.align_regions(
        vertices,
        settings.primary,
        (settings.secondary_kind.lower(), settings.secondary),
        (settings.tertiary_kind.lower(), settings.tertiary),
        settings.options(),
    )


# ------------------------------------------------------------ properties
#: (type, name, tooltip, editor mode); Settings fields are by snake name.
PROPERTIES = (
    ("App::PropertyLink", "Scan",
     QT_TRANSLATE_NOOP("App::Property", "The scan to align"), READ_ONLY),
    ("App::PropertyEnumeration", "Method",
     QT_TRANSLATE_NOOP("App::Property", "3-2-1 from painted regions, or "
                       "principal axes (PCA)"), 0),
    ("App::PropertyEnumeration", "Result",
     QT_TRANSLATE_NOOP("App::Property", "Move the scan, or only place a "
                       "local coordinate system"), 0),
    ("App::PropertyLink", "CoordinateSystem",
     QT_TRANSLATE_NOOP("App::Property", "The coordinate system placed by "
                       "'Create LCS'"), READ_ONLY),
    ("App::PropertyIntegerList", "Primary",
     QT_TRANSLATE_NOOP("App::Property", "Painted vertices of the primary "
                       "plane"), HIDDEN),
    ("App::PropertyEnumeration", "SecondaryKind",
     QT_TRANSLATE_NOOP("App::Property", "Shape fitted to the secondary "
                       "region"), 0),
    ("App::PropertyIntegerList", "Secondary",
     QT_TRANSLATE_NOOP("App::Property", "Painted vertices of the secondary "
                       "feature"), HIDDEN),
    ("App::PropertyEnumeration", "TertiaryKind",
     QT_TRANSLATE_NOOP("App::Property", "Shape fitted to the origin "
                       "region"), 0),
    ("App::PropertyIntegerList", "Tertiary",
     QT_TRANSLATE_NOOP("App::Property", "Painted vertices of the origin "
                       "feature"), HIDDEN),
    ("App::PropertyEnumeration", "PrimaryAxis",
     QT_TRANSLATE_NOOP("App::Property", "Axis the primary plane's normal "
                       "becomes"), 0),
    ("App::PropertyEnumeration", "SecondaryAxis",
     QT_TRANSLATE_NOOP("App::Property", "Axis the secondary direction "
                       "becomes"), 0),
    ("App::PropertyBool", "FlipPrimary",
     QT_TRANSLATE_NOOP("App::Property", "Reverse the primary axis"), 0),
    ("App::PropertyBool", "FlipSecondary",
     QT_TRANSLATE_NOOP("App::Property", "Reverse the secondary axis"), 0),
    ("App::PropertyPlacement", "Frame",
     QT_TRANSLATE_NOOP("App::Property", "Transform from scan coordinates "
                       "to aligned coordinates"), READ_ONLY),
    ("App::PropertyLength", "Flatness",
     QT_TRANSLATE_NOOP("App::Property", "Flatness of the primary plane"),
     READ_ONLY),
    ("App::PropertyString", "Status",
     QT_TRANSLATE_NOOP("App::Property", "Why the last recompute failed"),
     READ_ONLY),
)
ENUMERATIONS = {
    "Method": METHODS,
    "Result": RESULTS,
    "SecondaryKind": SECONDARY_KINDS,
    "TertiaryKind": TERTIARY_KINDS,
    "PrimaryAxis": AXES,
    "SecondaryAxis": ["X", "Y", "Z"],
}
#: Settings field -> property, for the fields stored as properties.
FIELD_PROPERTY = {
    "method": "Method",
    "primary": "Primary",
    "secondary_kind": "SecondaryKind",
    "secondary": "Secondary",
    "tertiary_kind": "TertiaryKind",
    "tertiary": "Tertiary",
    "primary_axis": "PrimaryAxis",
    "secondary_axis": "SecondaryAxis",
    "flip_primary": "FlipPrimary",
    "flip_secondary": "FlipSecondary",
    "result": "Result",
}
_INDEX_FIELDS = ("primary", "secondary", "tertiary")


def read_settings(obj: Any) -> Settings:
    """The Settings stored in an AlignFrame object."""
    values: dict[str, Any] = {}
    for f in fields(Settings):
        value = getattr(obj, FIELD_PROPERTY[f.name])
        values[f.name] = (
            np.asarray(value, dtype=np.int64) if f.name in _INDEX_FIELDS
            else value
        )
    return Settings(**values)


def write_settings(obj: Any, settings: Settings) -> None:
    """Store ``settings`` in an AlignFrame object."""
    for name, prop in FIELD_PROPERTY.items():
        value = getattr(settings, name)
        if name in _INDEX_FIELDS:
            value = [int(i) for i in value]
        if getattr(obj, prop) != value:
            setattr(obj, prop, value)


def to_placement(matrix: npt.ArrayLike) -> Any:
    """FreeCAD Placement of a rigid 4x4 matrix."""
    import FreeCAD

    m = np.asarray(matrix, dtype=np.float64)
    return FreeCAD.Placement(FreeCAD.Matrix(*m.ravel().tolist()))


class AlignFrame:
    """Proxy of an alignment document object (App::FeaturePython)."""

    def __init__(self, obj: Any) -> None:
        obj.Proxy = self
        self.add_properties(obj)

    @staticmethod
    def add_properties(obj: Any) -> None:
        """Add the properties an alignment needs (missing ones only)."""
        for kind, name, tip, mode in PROPERTIES:
            if name in obj.PropertiesList:
                continue
            obj.addProperty(kind, name, GROUP, tip)
            obj.setEditorMode(name, mode)
            if name in ENUMERATIONS:
                setattr(obj, name, ENUMERATIONS[name])

    def onDocumentRestored(self, obj: Any) -> None:  # noqa: N802
        """Add properties newer versions introduced."""
        self.add_properties(obj)

    def execute(self, obj: Any) -> None:
        """Work out Frame and Flatness from the scan and the settings."""
        from scanlab.features.ScanObject import is_scan

        scan_obj = obj.Scan
        scan = scan_obj.Proxy.scan(scan_obj) if is_scan(scan_obj) else None
        if scan is None:
            obj.Status = "No scan"
            return
        try:
            result = compute(scan.vertices, read_settings(obj))
        except AlignmentError as error:
            obj.Status = str(error)
            return
        obj.Status = ""
        obj.Frame = to_placement(result.matrix)
        primary = result.features.get("primary")
        obj.Flatness = 0.0 if primary is None else primary.flatness

    def apply(self, obj: Any) -> None:
        """Move the scan, or place the coordinate system, as Result says.

        Called inside the caller's transaction.
        """
        scan = obj.Scan
        if scan is None or obj.Status:
            return
        if obj.Result == "Move scan":
            scan.Placement = obj.Frame
            return
        lcs = obj.CoordinateSystem
        if lcs is None:
            lcs = _new_lcs(obj.Document)
            lcs.Label = f"{scan.Label} frame"
            obj.CoordinateSystem = lcs
        lcs.Placement = scan.Placement.multiply(obj.Frame.inverse())

    def dumps(self) -> None:
        """Nothing to save beyond the properties."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore beyond the properties."""
        del state


def _new_lcs(document: Any) -> Any:
    for type_name in LCS_TYPES:
        try:
            return document.addObject(type_name, "AlignedLCS")
        except (ValueError, RuntimeError):
            continue
    raise RuntimeError("this FreeCAD has no local coordinate system")


def is_align_frame(obj: Any) -> bool:
    """True for a ScanLab alignment object."""
    return isinstance(getattr(obj, "Proxy", None), AlignFrame)


def make_align_frame(document: Any, scan: Any, settings: Settings) -> Any:
    """A new alignment of ``scan`` in ``document``."""
    obj = document.addObject("App::FeaturePython", "AlignFrame")
    AlignFrame(obj)
    obj.Label = f"{scan.Label} alignment"
    obj.Scan = scan
    write_settings(obj, settings)
    if obj.ViewObject is not None:
        ViewProviderAlignFrame(obj.ViewObject)
    return obj


class ViewProviderAlignFrame:
    """Tree entry of an alignment: nothing in the 3D view."""

    def __init__(self, vobj: Any) -> None:
        vobj.Proxy = self

    def attach(self, vobj: Any) -> None:
        """An empty display mode: FreeCAD needs one."""
        from pivy import coin

        self.vobj = vobj
        vobj.addDisplayMode(coin.SoGroup(), "Default")

    def getDisplayModes(self, vobj: Any) -> list[str]:  # noqa: N802
        """The only display mode."""
        del vobj
        return ["Default"]

    def getDefaultDisplayMode(self) -> str:  # noqa: N802
        """The only display mode."""
        return "Default"

    def claimChildren(self) -> list[Any]:  # noqa: N802
        """The coordinate system it placed sits under it."""
        lcs = getattr(self.vobj.Object, "CoordinateSystem", None)
        return [] if lcs is None else [lcs]

    def doubleClicked(self, vobj: Any) -> bool:  # noqa: N802
        """Reopen the alignment panel."""
        from scanlab.ui import align_panel

        align_panel.edit(vobj.Object)
        return True

    def getIcon(self) -> str:  # noqa: N802
        """Icon in the tree."""
        return icon("AlignFrame.svg")

    def dumps(self) -> None:
        """Nothing to save."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore."""
        del state
