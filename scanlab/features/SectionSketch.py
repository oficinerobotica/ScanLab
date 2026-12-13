# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""A section of a scan made into a Sketcher sketch.

The object keeps what defines the section: the plane (XY, XZ or YZ of
the document, or a datum plane), the offset along its normal, the
tolerance, whether lines close to the axes are made horizontal and
vertical, and the user's edits (an element given another kind, two
elements merged). A double click reopens it for changes.

The plane is placed in the document, not on the scan: after an
alignment, XY is the part's own XY. The scan is cut in its own
coordinates (``core.section``) and the chains become lines, arcs,
circles and splines (``core.sketch_fit``), in the plane's coordinates,
which are the sketch's.

Recomputing only measures the section (how many elements of each kind,
the largest deviation). Writing the sketch is the panel's Apply, one
undo step: the sketch's geometry and constraints are replaced, so
dimensions added by hand go with them (Ctrl+Z brings them back).

Only safe constraints are added: coincident or tangent ends, and
horizontal and vertical lines if asked; never a dimension. Should the
solver still refuse them, the horizontal and vertical ones go first,
then the tangents become coincident, and the sketch is never left
broken.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np
import numpy.typing as npt

from scanlab import icon
from scanlab.core import section, sketch_fit
from scanlab.core.section import Chain, Plane
from scanlab.core.sketch_fit import Constraint, Element, Profile
from scanlab.i18n import QT_TRANSLATE_NOOP

GROUP = QT_TRANSLATE_NOOP("App::Property", "Section")
RESULT_GROUP = QT_TRANSLATE_NOOP("App::Property", "Section result")
READ_ONLY, HIDDEN = 1, 2

PLANES = ["XY", "XZ", "YZ", "Datum"]
#: The sketch's X and Y on the document's planes. XZ and YZ look at the
#: part from the front and from the right, as Sketcher's own planes do.
PLANE_AXES = {
    "XY": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "XZ": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "YZ": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
}
#: Document objects that can be the plane of a section.
DATUM_TYPES = ("Part::DatumPlane", "PartDesign::Plane")
DEFAULT_TOLERANCE = 0.2  # mm
#: Sketcher's PointPos: start and end of an edge.
START, END = 1, 2

Matrix = npt.NDArray[np.float64]


class SectionSketchError(ValueError):
    """Settings that don't give a section (no datum, nothing cut)."""


@dataclass
class Settings:
    """Everything that defines a section, apart from the scan."""

    plane: str = "XY"
    datum: str = ""  #: name of the datum plane object, for "Datum"
    offset: float = 0.0
    tolerance: float = DEFAULT_TOLERANCE
    axis_lines: bool = True
    edits: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Result:
    """A section and its sketch elements."""

    frame: Matrix  #: the sketch's placement in the document
    plane: Plane  #: the same plane in scan coordinates
    chains: list[Chain]
    profiles: list[Profile]
    skipped_edits: int = 0  #: edits that no longer fit the section

    @property
    def elements(self) -> list[Element]:
        """Every element, in sketch order."""
        return [e for p in self.profiles for e in p.elements]

    @property
    def deviation(self) -> float:
        """Largest distance of a scanned point from its element."""
        return max((p.deviation for p in self.profiles), default=0.0)


# ---------------------------------------------------------------- planes
def frame_at(settings: Settings, datum: Matrix | None = None,
             offset: float | None = None) -> Matrix:
    """4x4 placement of the sketch plane in the document.

    ``datum`` is the datum plane's placement, for the "Datum" plane.
    """
    shift = settings.offset if offset is None else offset
    matrix = np.eye(4)
    if settings.plane == "Datum":
        if datum is None:
            raise SectionSketchError("choose a datum plane")
        matrix[:3, :] = np.asarray(datum, dtype=np.float64)[:3, :]
        along = matrix[:3, 2]
    else:
        u, v = (np.array(a) for a in PLANE_AXES[settings.plane])
        matrix[:3, 0], matrix[:3, 1] = u, v
        matrix[:3, 2] = np.cross(u, v)
        # The offset is the coordinate along the axis the plane leaves
        # out (Y for XZ), whichever way the sketch's normal points.
        along = np.abs(matrix[:3, 2])
    matrix[:3, 3] += shift * along
    return matrix


def in_scan(frame: Matrix, scan: Matrix) -> Plane:
    """The plane of ``frame`` in the coordinates of a scan at ``scan``."""
    inverse = np.linalg.inv(np.asarray(scan, dtype=np.float64))
    origin = inverse[:3, :3] @ frame[:3, 3] + inverse[:3, 3]
    return Plane.from_axes(origin, inverse[:3, :3] @ frame[:3, 0],
                           inverse[:3, :3] @ frame[:3, 1])


def offset_range(vertices: npt.ArrayLike, settings: Settings,
                 scan: Matrix, datum: Matrix | None = None) -> tuple[
                     float, float]:
    """Offsets between which the plane cuts the scan."""
    frame = frame_at(settings, datum, 0.0)
    plane = in_scan(frame, scan)
    low, high = section.offset_range(vertices, plane)
    if settings.plane != "Datum" and frame[:3, 2].sum() < 0:
        low, high = -high, -low  # offsets run along the positive axis
    return low, high


# ------------------------------------------------------------- compute
def compute(vertices: npt.ArrayLike, faces: npt.ArrayLike | None,
            settings: Settings, scan: Matrix,
            datum: Matrix | None = None) -> Result:
    """The section ``settings`` describe, with the user's edits."""
    frame = frame_at(settings, datum)
    plane = in_scan(frame, scan)
    try:
        chains = section.section(vertices, faces, plane, settings.tolerance)
    except section.SectionError as error:
        raise SectionSketchError(str(error)) from error
    fitted = [(c, sketch_fit.fit_profile(c, settings.tolerance))
              for c in chains]
    # Tiny loops of noise can come out empty.
    chains = [c for c, p in fitted if p.elements]
    profiles = [p for _, p in fitted if p.elements]
    if not profiles:
        raise SectionSketchError("the plane doesn't cut the scan")
    result = Result(frame, plane, chains, profiles)
    for edit in settings.edits:
        if not apply_edit(profiles, edit, settings.tolerance):
            result.skipped_edits += 1
    return result


def apply_edit(profiles: list[Profile], edit: dict[str, Any],
               tolerance: float) -> bool:
    """Make one edit; False when it no longer fits the profiles.

    ``{"op": "kind", "profile": i, "start": s, "kind": "arc"}`` gives the
    element starting at point ``s`` of profile ``i`` another kind;
    ``{"op": "merge", "profile": i, "start": s}`` merges it with the next.
    """
    try:
        profile = profiles[int(edit["profile"])]
        start = int(edit["start"])
        if edit["op"] == "kind":
            sketch_fit.edit_kind(profile, start, str(edit["kind"]),
                                 tolerance)
        elif edit["op"] == "merge":
            sketch_fit.merge(profile, start, tolerance)
        else:
            return False
    except (KeyError, IndexError, TypeError, ValueError):
        return False
    return True


def counts_text(result: Result) -> dict[str, int]:
    """How many elements of each kind, and of profiles."""
    tally = sketch_fit.counts(result.profiles)
    tally["profiles"] = len(result.profiles)
    return tally


# ------------------------------------------------------------- sketches
def point_pos(element: Element, at_last: bool) -> int:
    """Sketcher's PointPos of an element's ``first`` or ``last`` end.

    Sketcher's arcs run counter-clockwise: a clockwise arc starts at its
    last end.
    """
    if element.kind == "arc" and not element.ccw:
        at_last = not at_last
    return END if at_last else START


def geometry(element: Element) -> Any:
    """The Part geometry of an element, in the sketch's plane."""
    import FreeCAD
    import Part

    def vector(p: npt.NDArray[np.float64]) -> Any:
        return FreeCAD.Vector(float(p[0]), float(p[1]), 0.0)

    if element.kind == "line":
        return Part.LineSegment(vector(element.first), vector(element.last))
    if element.kind in ("arc", "circle"):
        circle = Part.Circle(vector(element.center),
                             FreeCAD.Vector(0, 0, 1), float(element.radius))
        if element.kind == "circle":
            return circle
        a0, sweep = element.angles()
        low, high = (a0, a0 + sweep) if sweep > 0 else (a0 + sweep, a0)
        return Part.ArcOfCircle(circle, low, high)
    knots, mults = np.unique(np.round(element.knots, 12),
                             return_counts=True)
    spline = Part.BSplineCurve()
    spline.buildFromPolesMultsKnots(
        [vector(p) for p in element.poles], [int(m) for m in mults],
        [float(k) for k in knots], False, sketch_fit.SPLINE_DEGREE)
    return spline


def sketcher_constraint(c: Constraint, elements: list[Element]) -> Any:
    """The Sketcher constraint of a planned one."""
    import Sketcher

    if c.kind in ("Horizontal", "Vertical"):
        return Sketcher.Constraint(c.kind, c.first)
    return Sketcher.Constraint(
        c.kind, c.first, point_pos(elements[c.first], c.first_end),
        c.second, point_pos(elements[c.second], c.second_end))


#: What is given up, in turn, when the solver refuses the constraints.
FALLBACKS = ("all", "no axes", "coincident only", "none")


def fill_sketch(sketch: Any, result: Result, axis_lines: bool) -> str:
    """Replace the sketch's geometry and constraints with ``result``.

    Returns the fallback that solved ("all" when nothing was given up).
    """
    elements = result.elements
    sketch.deleteAllGeometry()
    if not elements:
        return "none"
    sketch.addGeometry([geometry(e) for e in elements], False)
    planned = sketch_fit.constraints(result.profiles, axis_lines)
    for fallback in FALLBACKS:
        chosen = _constraints_for(planned, fallback)
        if sketch.ConstraintCount:
            sketch.delConstraints(list(range(sketch.ConstraintCount)))
        if chosen:
            sketch.addConstraint([sketcher_constraint(c, elements)
                                  for c in chosen])
        # The solver can succeed by turning an arc inside out, which the
        # recompute then refuses: both must pass.
        if sketch.solve() == 0 and sketch.recompute() and (
                "Invalid" not in sketch.State):
            return fallback
    return "none"


def _constraints_for(planned: list[Constraint],
                     fallback: str) -> list[Constraint]:
    if fallback == "all":
        return planned
    joins = [c for c in planned if c.kind in ("Coincident", "Tangent")]
    if fallback == "no axes":
        return joins
    if fallback == "coincident only":
        return [Constraint("Coincident", c.first, c.first_end, c.second,
                           c.second_end) for c in joins]
    return []


def label_for(settings: Settings, datum_label: str = "") -> str:
    """The sketch's label: "Section XY +12.50"."""
    plane = datum_label if settings.plane == "Datum" else settings.plane
    return f"Section {plane} {settings.offset:+.2f}"


# ------------------------------------------------------------ properties
#: (type, name, group, tooltip, editor mode)
PROPERTIES = (
    ("App::PropertyLink", "Scan", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "The scan that is cut"), READ_ONLY),
    ("App::PropertyEnumeration", "Plane", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Plane of the section"), 0),
    ("App::PropertyLink", "Datum", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Datum plane, when Plane is Datum"),
     0),
    ("App::PropertyDistance", "Offset", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Distance of the section from the "
                       "plane, along its normal"), 0),
    ("App::PropertyLength", "Tolerance", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Largest distance of the scanned "
                       "points from the lines, arcs and splines"), 0),
    ("App::PropertyBool", "AxisLines", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Make lines close to the axes "
                       "horizontal and vertical"), 0),
    ("App::PropertyString", "Edits", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Changes made in the panel"),
     HIDDEN),
    ("App::PropertyLink", "Sketch", GROUP,
     QT_TRANSLATE_NOOP("App::Property", "The sketch Apply wrote"),
     READ_ONLY),
    ("App::PropertyInteger", "Lines", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Lines in the section"), READ_ONLY),
    ("App::PropertyInteger", "Arcs", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Arcs in the section"), READ_ONLY),
    ("App::PropertyInteger", "Circles", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Circles in the section"),
     READ_ONLY),
    ("App::PropertyInteger", "Splines", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Splines in the section"),
     READ_ONLY),
    ("App::PropertyLength", "Deviation", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Largest distance of a scanned "
                       "point from the sketch"), READ_ONLY),
    ("App::PropertyString", "Status", RESULT_GROUP,
     QT_TRANSLATE_NOOP("App::Property", "Why the last recompute failed"),
     READ_ONLY),
)
FIELD_PROPERTY = {
    "plane": "Plane",
    "datum": "Datum",
    "offset": "Offset",
    "tolerance": "Tolerance",
    "axis_lines": "AxisLines",
    "edits": "Edits",
}


def _number(value: Any) -> float:
    return float(value.Value if hasattr(value, "Value") else value)


def read_settings(obj: Any) -> Settings:
    """The Settings stored in a SectionSketch object."""
    try:
        edits = json.loads(obj.Edits or "[]")
    except ValueError:
        edits = []
    datum = getattr(obj, "Datum", None)
    return Settings(
        plane=str(obj.Plane),
        datum=datum.Name if datum is not None else "",
        offset=_number(obj.Offset),
        tolerance=_number(obj.Tolerance),
        axis_lines=bool(obj.AxisLines),
        edits=edits if isinstance(edits, list) else [],
    )


def write_settings(obj: Any, settings: Settings) -> None:
    """Store ``settings`` in a SectionSketch object."""
    for f in fields(Settings):
        value = getattr(settings, f.name)
        prop = FIELD_PROPERTY[f.name]
        if f.name == "datum":
            value = obj.Document.getObject(value) if value else None
        elif f.name == "edits":
            value = json.dumps(value)
        if getattr(obj, prop) != value:
            setattr(obj, prop, value)


def placement_matrix(placement: Any) -> Matrix:
    """4x4 numpy matrix of a FreeCAD Placement."""
    m = placement.toMatrix()
    return np.array([[m.A11, m.A12, m.A13, m.A14],
                     [m.A21, m.A22, m.A23, m.A24],
                     [m.A31, m.A32, m.A33, m.A34],
                     [0.0, 0.0, 0.0, 1.0]])


def global_matrix(obj: Any) -> Matrix:
    """Placement of ``obj`` in the document, containers included."""
    if hasattr(obj, "getGlobalPlacement"):
        return placement_matrix(obj.getGlobalPlacement())
    return placement_matrix(obj.Placement)


def to_placement(matrix: Matrix) -> Any:
    """FreeCAD Placement of a rigid 4x4 matrix."""
    import FreeCAD

    m = np.asarray(matrix, dtype=np.float64)
    return FreeCAD.Placement(FreeCAD.Matrix(*m.ravel().tolist()))


def datums(document: Any) -> list[Any]:
    """Datum planes of ``document`` a section can use."""
    return [o for o in document.Objects if o.TypeId in DATUM_TYPES]


def compute_for(obj_scan: Any, settings: Settings) -> Result:
    """``compute`` on a scan object, with the datum the settings name."""
    scan = obj_scan.Proxy.scan(obj_scan)
    if scan is None:
        raise SectionSketchError("the scan has no data")
    datum = None
    if settings.plane == "Datum" and settings.datum:
        datum_obj = obj_scan.Document.getObject(settings.datum)
        if datum_obj is not None:
            datum = global_matrix(datum_obj)
    return compute(scan.vertices, scan.faces, settings,
                   global_matrix(obj_scan), datum)


class SectionSketch:
    """Proxy of a section document object (App::FeaturePython)."""

    def __init__(self, obj: Any) -> None:
        obj.Proxy = self
        self.add_properties(obj)

    @staticmethod
    def add_properties(obj: Any) -> None:
        """Add the properties a section needs (missing ones only)."""
        for kind, name, group, tip, mode in PROPERTIES:
            if name in obj.PropertiesList:
                continue
            obj.addProperty(kind, name, group, tip)
            obj.setEditorMode(name, mode)
            if name == "Plane":
                obj.Plane = PLANES
            elif name == "Tolerance":
                obj.Tolerance = DEFAULT_TOLERANCE
            elif name == "AxisLines":
                obj.AxisLines = True
            elif name == "Edits":
                obj.Edits = "[]"

    def onDocumentRestored(self, obj: Any) -> None:  # noqa: N802
        """Add properties newer versions introduced."""
        self.add_properties(obj)

    def execute(self, obj: Any) -> None:
        """Cut the scan and count what the sketch would hold."""
        from scanlab.features.ScanObject import is_scan

        if not is_scan(obj.Scan):
            obj.Status = "No scan"
            return
        try:
            result = compute_for(obj.Scan, read_settings(obj))
        except SectionSketchError as error:
            obj.Status = str(error)
            return
        tally = sketch_fit.counts(result.profiles)
        obj.Lines, obj.Arcs = tally["line"], tally["arc"]
        obj.Circles, obj.Splines = tally["circle"], tally["spline"]
        obj.Deviation = result.deviation
        obj.Status = ""

    def apply(self, obj: Any, result: Result, body: Any = None) -> str:
        """Write the sketch (made if needed, in ``body`` if given).

        Called inside the caller's transaction. Returns the constraints'
        fallback (see ``fill_sketch``).
        """
        document = obj.Document
        sketch = obj.Sketch
        if sketch is None:
            sketch = document.addObject("Sketcher::SketchObject",
                                        "SectionSketch")
            if body is not None:
                body.addObject(sketch)
            obj.Sketch = sketch
        settings = read_settings(obj)
        datum = obj.Datum.Label if obj.Datum is not None else ""
        sketch.Label = label_for(settings, datum)
        frame = result.frame
        container = sketch.getParentGeoFeatureGroup() if hasattr(
            sketch, "getParentGeoFeatureGroup") else None
        if container is not None:
            frame = np.linalg.inv(global_matrix(container)) @ frame
        sketch.Placement = to_placement(frame)
        return fill_sketch(sketch, result, settings.axis_lines)

    def dumps(self) -> None:
        """Nothing to save beyond the properties."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore beyond the properties."""
        del state


def is_section(obj: Any) -> bool:
    """True for a ScanLab section."""
    return isinstance(getattr(obj, "Proxy", None), SectionSketch)


def make_section(document: Any, scan: Any, settings: Settings) -> Any:
    """A new section of ``scan`` in ``document``."""
    obj = document.addObject("App::FeaturePython", "Section")
    SectionSketch(obj)
    obj.Label = f"{scan.Label} section"
    obj.Scan = scan
    write_settings(obj, settings)
    if obj.ViewObject is not None:
        ViewProviderSectionSketch(obj.ViewObject)
    return obj


class ViewProviderSectionSketch:
    """Tree entry of a section; a double click reopens its panel."""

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

    def doubleClicked(self, vobj: Any) -> bool:  # noqa: N802
        """Reopen the section panel."""
        from scanlab.ui import section_panel

        section_panel.edit(vobj.Object)
        return True

    def getIcon(self) -> str:  # noqa: N802
        """Icon in the tree."""
        return icon("SectionSketch.svg")

    def dumps(self) -> None:
        """Nothing to save."""
        return None

    def loads(self, state: Any) -> None:
        """Nothing to restore."""
        del state
