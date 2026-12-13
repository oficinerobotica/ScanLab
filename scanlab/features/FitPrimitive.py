# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""A primitive fitted to a painted region of a scan.

The object keeps what defines the fit (the painted vertex indices, the
shape, the RANSAC tolerance, the rounding), so a double click reopens it
for changes. Like an alignment, the region is in the scan's own
coordinates: the fit is the same however the scan is placed.

Recomputing only fits the shape and fills in the measured values
(diameter, angle, height, RMS, inliers) and ``Frame``, the shape's
placement in scan coordinates. Making the datum and the Part solid, or
updating them, is the panel's Apply, one undo step, never ``execute``
(see ``AlignFrame``). They are placed with the scan as it is then.

The solid takes the rounded sizes when ``RoundToStandard`` is on; the
measured ones stay in the properties.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np
import numpy.typing as npt

from scanlab import icon
from scanlab.core import primitives, standards
from scanlab.core.fitting import FitError
from scanlab.core.geometry import unit
from scanlab.core.primitives import Primitive
from scanlab.i18n import QT_TRANSLATE_NOOP

GROUP = QT_TRANSLATE_NOOP("App::Property", "Fit")
RESULT_GROUP = QT_TRANSLATE_NOOP("App::Property", "Fit result")
READ_ONLY, HIDDEN = 1, 2

KINDS = ["Plane", "Cylinder", "Sphere", "Cone"]
OUTPUTS = ["Datum and solid", "Datum only", "Solid only"]
DEFAULT_TOLERANCE = 0.1  # mm
#: Document object types of the datum and the solid of each shape.
DATUM_TYPES = {"Plane": "Part::DatumPlane", "Cylinder": "Part::DatumLine",
               "Sphere": "Part::DatumPoint", "Cone": "Part::DatumLine"}
SOLID_TYPES = {"Plane": "Part::Plane", "Cylinder": "Part::Cylinder",
               "Sphere": "Part::Sphere", "Cone": "Part::Cone"}

Indices = npt.NDArray[np.int64]


def _no_indices() -> Indices:
    return np.zeros(0, dtype=np.int64)


@dataclass
class Settings:
    """Everything that defines a fit, apart from the scan."""

    kind: str = "Cylinder"
    region: Indices = field(default_factory=_no_indices)
    tolerance: float = DEFAULT_TOLERANCE
    round_values: bool = True
    output: str = "Datum and solid"


@dataclass(frozen=True)
class Sizes:
    """The sizes the solid is built with, measured or rounded."""

    diameter: float = 0.0  #: cylinder, sphere
    angle: float = 0.0  #: cone, included angle in degrees
    diameter_label: str = ""  #: the standard size, when rounded
    angle_label: str = ""
    rounded: bool = False  #: True when a value was changed


def compute(vertices: npt.ArrayLike, settings: Settings) -> Primitive:
    """The shape ``settings`` describe, on a scan's vertices."""
    region = np.asarray(settings.region, dtype=np.int64)
    if region.size == 0:
        raise FitError("paint the region to fit first")
    points = np.asarray(vertices)[region]
    return primitives.fit(settings.kind.lower(), points,
                          float(settings.tolerance))


def sizes(fit: Primitive, round_values: bool) -> Sizes:
    """Diameter and angle of ``fit``, rounded when asked and sensible."""
    diameter = fit.diameter
    angle = float(np.degrees(2.0 * fit.angle))
    if not round_values:
        return Sizes(diameter, angle)
    length = standards.round_length(diameter)
    cone = standards.round_angle(angle)
    if fit.kind in ("cylinder", "sphere"):
        return Sizes(length.value, angle, length.label, "", length.used)
    if fit.kind == "cone":
        return Sizes(diameter, cone.value, "", cone.label, cone.used)
    return Sizes(diameter, angle)


def height(fit: Primitive) -> float:
    """Height of a cylinder or a cone, size of a plane's longer side."""
    if fit.kind == "plane":
        a0, a1, b0, b1 = fit.extent
        return max(a1 - a0, b1 - b0)
    return fit.span[1] - fit.span[0]


# ------------------------------------------------------------ placements
def _matrix(origin: npt.ArrayLike, z: npt.ArrayLike,
            x: npt.ArrayLike) -> npt.NDArray[np.float64]:
    """4x4 matrix of a frame with origin, Z and (roughly) X directions."""
    z_axis = unit(z)
    x_axis = unit(np.asarray(x, dtype=np.float64)
                  - np.dot(x, z_axis) * z_axis)
    y_axis = np.cross(z_axis, x_axis)
    matrix = np.eye(4)
    matrix[:3, 0], matrix[:3, 1], matrix[:3, 2] = x_axis, y_axis, z_axis
    matrix[:3, 3] = np.asarray(origin, dtype=np.float64)
    return matrix


def frame_matrix(fit: Primitive) -> npt.NDArray[np.float64]:
    """Where the datum goes, in scan coordinates.

    Plane: on the plane, Z its normal, X along its longer side. Cylinder:
    on the axis at mid height, Z along it. Cone: at the apex, Z into the
    cone. Sphere: at the centre.
    """
    if fit.kind == "sphere":
        return _matrix(fit.point, (0, 0, 1), (1, 0, 0))
    return _matrix(fit.point, fit.axis, fit.u)


def solid_matrix(fit: Primitive) -> npt.NDArray[np.float64]:
    """Placement of the Part primitive (its own origin), scan coordinates.

    Part's plane starts at a corner, its cylinder and cone at the base.
    """
    if fit.kind == "plane":
        a0, _, b0, _ = fit.extent
        v = np.cross(fit.axis, fit.u)
        return _matrix(fit.point + a0 * fit.u + b0 * v, fit.axis, fit.u)
    if fit.kind in ("cylinder", "cone"):
        # A cone's solid can't start before its apex.
        start = max(fit.span[0], 0.0) if fit.kind == "cone" else fit.span[0]
        base = fit.point + start * fit.axis
        return _matrix(base, fit.axis, fit.u)
    return frame_matrix(fit)


def to_placement(matrix: npt.ArrayLike) -> Any:
    """FreeCAD Placement of a rigid 4x4 matrix."""
    import FreeCAD

    m = np.asarray(matrix, dtype=np.float64)
    return FreeCAD.Placement(FreeCAD.Matrix(*m.ravel().tolist()))


# ------------------------------------------------------------ properties
#: (type, name, group, tooltip, editor mode)
PROPERTIES = (
    ("App::PropertyLink", "Scan", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "The scan the shape is fitted to"),
     READ_ONLY),
    ("App::PropertyEnumeration", "Kind", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Shape to fit"), 0),
    ("App::PropertyIntegerList", "Region", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Painted vertices of the scan"),
     HIDDEN),
    ("App::PropertyLength", "Tolerance", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Largest distance of a point from "
                       "the shape for it to count (RANSAC)"), 0),
    ("App::PropertyBool", "RoundToStandard", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Build the solid with standard "
                       "diameters and angles"), 0),
    ("App::PropertyEnumeration", "Output", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "What Apply creates"), 0),
    ("App::PropertyLink", "Datum", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "The datum created by Apply"),
     READ_ONLY),
    ("App::PropertyLink", "Solid", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "The Part solid created by Apply"),
     READ_ONLY),
    ("App::PropertyPlacement", "Frame", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Placement of the shape in scan "
                       "coordinates"), READ_ONLY),
    ("App::PropertyLength", "Diameter", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Measured diameter (cylinder, "
                       "sphere)"), READ_ONLY),
    ("App::PropertyAngle", "ConeAngle", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Measured included angle of a "
                       "cone"), READ_ONLY),
    ("App::PropertyLength", "Height", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Height of a cylinder or a cone, "
                       "longer side of a plane"), READ_ONLY),
    ("App::PropertyLength", "Rms", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Root mean square distance of the "
                       "inliers"), READ_ONLY),
    ("App::PropertyInteger", "Inliers", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Painted points on the shape"),
     READ_ONLY),
    ("App::PropertyInteger", "Painted", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Painted points"), READ_ONLY),
    ("App::PropertyString", "Status", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Why the last recompute failed"),
     READ_ONLY),
)
ENUMERATIONS = {"Kind": KINDS, "Output": OUTPUTS}
FIELD_PROPERTY = {
    "kind": "Kind",
    "region": "Region",
    "tolerance": "Tolerance",
    "round_values": "RoundToStandard",
    "output": "Output",
}


def read_settings(obj: Any) -> Settings:
    """The Settings stored in a FitPrimitive object."""
    values: dict[str, Any] = {}
    for f in fields(Settings):
        value = getattr(obj, FIELD_PROPERTY[f.name])
        if f.name == "region":
            value = np.asarray(value, dtype=np.int64)
        elif f.name == "tolerance":
            value = float(value.Value if hasattr(value, "Value") else value)
        values[f.name] = value
    return Settings(**values)


def write_settings(obj: Any, settings: Settings) -> None:
    """Store ``settings`` in a FitPrimitive object."""
    for name, prop in FIELD_PROPERTY.items():
        value = getattr(settings, name)
        if name == "region":
            value = [int(i) for i in value]
            if list(obj.Region) != value:
                obj.Region = value
            continue
        setattr(obj, prop, value)


class FitPrimitive:
    """Proxy of a fitted primitive document object (App::FeaturePython)."""

    def __init__(self, obj: Any) -> None:
        obj.Proxy = self
        self.add_properties(obj)

    @staticmethod
    def add_properties(obj: Any) -> None:
        """Add the properties a fit needs (missing ones only)."""
        for kind, name, group, tip, mode in PROPERTIES:
            if name in obj.PropertiesList:
                continue
            obj.addProperty(kind, name, group, tip)
            obj.setEditorMode(name, mode)
            if name in ENUMERATIONS:
                setattr(obj, name, ENUMERATIONS[name])
            elif name == "Tolerance":
                obj.Tolerance = DEFAULT_TOLERANCE
            elif name == "RoundToStandard":
                obj.RoundToStandard = True

    def onDocumentRestored(self, obj: Any) -> None:  # noqa: N802
        """Add properties newer versions introduced."""
        self.add_properties(obj)

    def execute(self, obj: Any) -> None:
        """Fit the shape and fill in the measured values."""
        from scanlab.features.ScanObject import is_scan

        scan_obj = obj.Scan
        scan = scan_obj.Proxy.scan(scan_obj) if is_scan(scan_obj) else None
        if scan is None:
            obj.Status = "No scan"
            return
        settings = read_settings(obj)
        try:
            fit = compute(scan.vertices, settings)
        except (FitError, IndexError) as error:
            obj.Status = str(error)
            return
        obj.Status = ""
        obj.Frame = to_placement(frame_matrix(fit))
        obj.Diameter = fit.diameter
        obj.ConeAngle = float(np.degrees(2.0 * fit.angle))
        obj.Height = height(fit)
        obj.Rms = fit.rms
        obj.Inliers = fit.inliers
        obj.Painted = fit.total
        self.__dict__["_fit"] = fit

    def last_fit(self, obj: Any) -> Primitive | None:
        """The shape of the last recompute (fitted again if needed)."""
        fit = self.__dict__.get("_fit")
        if fit is None:
            self.execute(obj)
            fit = self.__dict__.get("_fit")
        return fit

    def apply(self, obj: Any) -> None:
        """Create or update the datum and the solid, as Output says.

        Called inside the caller's transaction, after a recompute.
        """
        scan = obj.Scan
        fit = None if obj.Status else self.last_fit(obj)
        if scan is None or fit is None:
            return
        document = obj.Document
        kind = str(obj.Kind)
        want_datum = obj.Output in ("Datum and solid", "Datum only")
        want_solid = obj.Output in ("Datum and solid", "Solid only")
        place = scan.Placement

        datum = _replace(document, obj.Datum, DATUM_TYPES[kind], want_datum)
        if datum is not None:
            if obj.Datum is None:
                datum.Label = f"{obj.Label} datum"
            datum.Placement = place.multiply(to_placement(frame_matrix(fit)))
        obj.Datum = datum

        solid = _replace(document, obj.Solid, SOLID_TYPES[kind], want_solid)
        if solid is not None:
            if obj.Solid is None:
                solid.Label = f"{obj.Label} solid"
            _shape_solid(solid, fit, sizes(fit, obj.RoundToStandard))
            solid.Placement = place.multiply(to_placement(solid_matrix(fit)))
        obj.Solid = solid

    def dumps(self) -> None:
        """Nothing to save beyond the properties."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore beyond the properties."""
        del state


def _replace(document: Any, current: Any, type_name: str,
             wanted: bool) -> Any:
    """The object to use for a datum or a solid, or None.

    ``current`` when it has the right type and is wanted, else a new
    object; an object no longer wanted, or of another type, is removed.
    """
    if current is not None and (not wanted or current.TypeId != type_name):
        document.removeObject(current.Name)
        current = None
    if not wanted:
        return None
    if current is None:
        try:
            current = document.addObject(type_name, "Fit")
        except (ValueError, RuntimeError) as error:
            raise RuntimeError(
                f"this FreeCAD has no {type_name}") from error
    return current


def _shape_solid(solid: Any, fit: Primitive, chosen: Sizes) -> None:
    """Set the sizes of a Part primitive from the fit."""
    if fit.kind == "plane":
        a0, a1, b0, b1 = fit.extent
        solid.Length = max(a1 - a0, 1e-3)
        solid.Width = max(b1 - b0, 1e-3)
    elif fit.kind == "cylinder":
        solid.Radius = chosen.diameter / 2.0
        solid.Height = max(height(fit), 1e-3)
    elif fit.kind == "sphere":
        solid.Radius = chosen.diameter / 2.0
    elif fit.kind == "cone":
        slope = float(np.tan(np.radians(chosen.angle / 2.0)))
        low = max(fit.span[0], 0.0)
        high = max(fit.span[1], low + 1e-3)
        solid.Radius1 = low * slope
        solid.Radius2 = high * slope
        solid.Height = high - low


def is_fit(obj: Any) -> bool:
    """True for a ScanLab fitted primitive."""
    return isinstance(getattr(obj, "Proxy", None), FitPrimitive)


def make_fit(document: Any, scan: Any, settings: Settings) -> Any:
    """A new fitted primitive of ``scan`` in ``document``."""
    obj = document.addObject("App::FeaturePython", "FitPrimitive")
    FitPrimitive(obj)
    obj.Label = f"{scan.Label} {settings.kind.lower()}"
    obj.Scan = scan
    write_settings(obj, settings)
    if obj.ViewObject is not None:
        ViewProviderFitPrimitive(obj.ViewObject)
    return obj


class ViewProviderFitPrimitive:
    """Tree entry of a fit: its datum and solid sit under it."""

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
        """The datum and the solid it made."""
        obj = self.vobj.Object
        return [o for o in (getattr(obj, "Datum", None),
                            getattr(obj, "Solid", None)) if o is not None]

    def doubleClicked(self, vobj: Any) -> bool:  # noqa: N802
        """Reopen the fit panel."""
        from scanlab.ui import fit_panel

        fit_panel.edit(vobj.Object)
        return True

    def getIcon(self) -> str:  # noqa: N802
        """Icon in the tree."""
        return icon("FitPrimitive.svg")

    def dumps(self) -> None:
        """Nothing to save."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore."""
        del state
