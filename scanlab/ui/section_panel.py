# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The Section to sketch panel: plane, offset, tolerance, preview, OK.

The plane is XY, XZ or YZ of the document, or a datum plane; the offset
moves it along its normal, within the scan. Every change cuts the scan
again on a later turn of the event loop and shows the result twice: in
the 3D view, on the scan, and in the panel's preview, where a click
picks an element. The picked element can be given another kind (line,
arc, spline) or merged with its neighbour; these edits are kept, and
replayed on the next recompute, until the plane, the offset or the
tolerance change.

Like the other panels it edits a draft: the section object and its
sketch are created or changed only by OK, as one undo step. The sketch
goes into the active Part Design body, if there is one.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Any

import numpy as np

from scanlab import lifecycle, prefs
from scanlab.core import sketch_fit
from scanlab.features.SectionSketch import (
    PLANES,
    Result,
    SectionSketchError,
    Settings,
    compute_for,
    datums,
    global_matrix,
    make_section,
    offset_range,
    read_settings,
    write_settings,
)
from scanlab.i18n import translate
from scanlab.ui import panel_host

#: Range of the tolerance slider, in mm.
TOLERANCE_RANGE = (0.01, 2.0)
#: Most points of the raw section sent to the preview, per chain.
PREVIEW_POINTS = 600
#: Points per arc or spline in the previews.
CURVE_POINTS = 32
#: The preview picks the element within this many pixels of a click.
PICK_PIXELS = 10
#: Width in pixels of the section lines in the 3D view.
LINE_WIDTH = 3.0


class SectionController:
    """State and actions of the Section to sketch panel."""

    qml = "SectionPanel.qml"

    def __init__(self, scan_obj: Any, section_obj: Any = None,
                 datum: Any = None) -> None:
        self.scan_obj = scan_obj
        self.section_obj = section_obj
        self.document = scan_obj.Document.Name
        scan = scan_obj.Proxy.scan(scan_obj)
        if scan is None:
            raise ValueError("the scan has no data")
        self.vertices = scan.vertices
        self.is_cloud = scan.faces is None
        self.datum_names = [o.Name for o in datums(scan_obj.Document)]
        if section_obj is not None:
            self.settings = read_settings(section_obj)
        else:
            self.settings = Settings(
                plane=str(prefs.get("CutPlane")),
                tolerance=float(prefs.get("CutTolerance")),
                axis_lines=bool(prefs.get("CutAxisLines")),
            )
            if datum is not None and datum.Name in self.datum_names:
                self.settings.plane, self.settings.datum = "Datum", datum.Name
            if self.settings.plane == "Datum" and not self.settings.datum:
                self.settings.plane = "XY"
        self.range = (0.0, 0.0)
        self._update_range(center=section_obj is None)
        self.result: Result | None = None
        self.problem = ""
        self.selected = -1  # index into result.elements
        self.fallback = ""

    # --------------------------------------------------------- lifecycle
    def started(self) -> None:
        """Hooks of the open panel: deleted objects close it."""
        registry = lifecycle.registry()
        watched = [o for o in (self.scan_obj, self.section_obj) if o]
        registry.on(panel_host.SCOPE, "slotDeletedObject",
                    lambda obj: _close_if(obj in watched))
        self._compute()
        self._draw()
        panel_host.refresh()

    def closed(self) -> None:
        """Take the section off the scan (unless it is gone)."""
        with suppress(ReferenceError, NameError, RuntimeError):
            vp = getattr(self.scan_obj.ViewObject, "Proxy", None)
            if vp is not None and hasattr(vp, "show_curves"):
                vp.show_curves([])

    # ------------------------------------------------------------- state
    def state(self) -> dict[str, Any]:
        """What SectionPanel.qml shows."""
        s = self.settings
        document = self.scan_obj.Document
        labels = []
        for name in self.datum_names:
            obj = document.getObject(name)
            labels.append(str(obj.Label) if obj is not None else name)
        datum_index = (self.datum_names.index(s.datum)
                       if s.datum in self.datum_names else -1)
        return {
            "title": translate("ScanLab", "Section to sketch"),
            "subtitle": str(self.scan_obj.Label),
            "planeIndex": PLANES.index(s.plane),
            "datums": labels,
            "datumIndex": datum_index,
            "offset": s.offset,
            "offsetMin": self.range[0],
            "offsetMax": self.range[1],
            "offsetLabel": self._offset_label(),
            "tolerance": s.tolerance,
            "toleranceMin": TOLERANCE_RANGE[0],
            "toleranceMax": TOLERANCE_RANGE[1],
            "axisLines": s.axis_lines,
            "preview": self._preview(),
            "rows": self._rows(),
            "selected": self._selected_state(),
            "edits": len(s.edits),
            "cloud": self.is_cloud,
            "problem": self.problem,
            "canApply": self.result is not None,
            "isNew": self.section_obj is None,
            "replaces": self._replaces_sketch(),
        }

    def _offset_label(self) -> str:
        axis = {"XY": "Z", "XZ": "Y", "YZ": "X"}.get(self.settings.plane)
        if axis is None:
            return translate("ScanLab", "Offset")
        return translate("ScanLab", "Offset") + f" ({axis})"

    def _rows(self) -> list[dict[str, Any]]:
        if self.result is None:
            return []
        tally = sketch_fit.counts(self.result.profiles)
        names = (("line", translate("ScanLab", "Lines")),
                 ("arc", translate("ScanLab", "Arcs")),
                 ("circle", translate("ScanLab", "Circles")),
                 ("spline", translate("ScanLab", "Splines")))
        rows = [{"label": label, "value": tally[kind], "decimals": 0,
                 "unit": ""} for kind, label in names if tally[kind]]
        rows.append({"label": translate("ScanLab", "Profiles"),
                     "value": len(self.result.profiles), "decimals": 0,
                     "unit": ""})
        rows.append({"label": translate("ScanLab", "Largest deviation"),
                     "value": self.result.deviation, "decimals": 3,
                     "unit": "mm"})
        return rows

    def _selected_state(self) -> dict[str, Any]:
        element = self._selected_element()
        if element is None:
            return {"index": -1}
        profile, at = self._locate(self.selected)
        count = len(self.result.profiles[profile].elements)  # type: ignore
        names = {"line": translate("ScanLab", "Straight line"),
                 "arc": translate("ScanLab", "Arc"),
                 "circle": translate("ScanLab", "Circle"),
                 "spline": translate("ScanLab", "Spline")}
        size = (translate("ScanLab", "R") + " " + _mm(element.radius)
                if element.kind in ("arc", "circle")
                else translate("ScanLab", "L") + " " + _mm(element.length))
        return {
            "index": self.selected,
            "kind": element.kind,
            "kindIndex": (sketch_fit.EDIT_KINDS.index(element.kind)
                          if element.kind in sketch_fit.EDIT_KINDS else -1),
            "text": f"{names[element.kind]} · {size} · "
                    + translate("ScanLab", "deviation") + " "
                    + _mm(element.deviation),
            "canChange": element.kind != "circle",
            "canMergeNext": at + 1 < count,
            "canMergePrevious": at > 0,
        }

    def _preview(self) -> dict[str, Any]:
        """Polylines for the panel's preview, in sketch coordinates."""
        if self.result is None:
            return {"bounds": [0, 0, 1, 1], "raw": [], "elements": []}
        raw = []
        for chain in self.result.chains:
            step = max(1, len(chain.points) // PREVIEW_POINTS)
            points = chain.points[::step]
            if chain.closed:
                points = np.vstack((points, points[:1]))
            raw.append(points.ravel().round(4).tolist())
        elements = [{"kind": e.kind, "selected": i == self.selected,
                     "points": e.sample(CURVE_POINTS).ravel().round(4)
                     .tolist()}
                    for i, e in enumerate(self.result.elements)]
        every = np.vstack([c.points for c in self.result.chains])
        low, high = every.min(axis=0), every.max(axis=0)
        return {"bounds": [float(low[0]), float(low[1]), float(high[0]),
                           float(high[1])],
                "raw": raw, "elements": elements}

    def _replaces_sketch(self) -> bool:
        """True when OK will replace constraints made by hand."""
        obj = self.section_obj
        sketch = getattr(obj, "Sketch", None) if obj is not None else None
        if sketch is None:
            return False
        made = len(sketch_fit.constraints(
            self.result.profiles if self.result else [], True))
        return int(getattr(sketch, "ConstraintCount", 0)) > made

    # ----------------------------------------------------------- changes
    def set(self, name: str, value: Any) -> None:
        """A control of the panel changed."""
        s = self.settings
        if name == "planeIndex":
            plane = PLANES[int(value)]
            if plane == "Datum" and not self.datum_names:
                raise SectionSketchError(translate(
                    "ScanLab", "The document has no datum plane"))
            s.plane = plane
            if plane == "Datum" and s.datum not in self.datum_names:
                s.datum = self.datum_names[0]
            if plane != "Datum":  # datums belong to one document
                prefs.put("CutPlane", plane)
            self._update_range(center=True)
        elif name == "datumIndex":
            s.datum = self.datum_names[int(value)]
            self._update_range(center=True)
        elif name == "offset":
            low, high = self.range
            s.offset = min(max(float(value), low), high)
        elif name == "tolerance":
            s.tolerance = min(max(float(value), TOLERANCE_RANGE[0]),
                              TOLERANCE_RANGE[1])
            prefs.put("CutTolerance", s.tolerance)
        elif name == "axisLines":
            s.axis_lines = bool(value)
            prefs.put("CutAxisLines", s.axis_lines)
            return  # only the constraints change
        elif name == "pick":
            self._pick(value)
            self._draw()
            return
        elif name == "kindIndex":
            self._edit_selected("kind", sketch_fit.EDIT_KINDS[int(value)])
            return
        else:
            return
        s.edits = []  # they belong to the old section
        self.selected = -1
        self._compute_later()

    def trigger(self, action: str) -> None:
        """A button of the panel was pressed."""
        if action == "merge_next":
            self._edit_selected("merge")
        elif action == "merge_previous":
            self._merge_previous()
        elif action == "reset_edits":
            self.settings.edits = []
            self.selected = -1
            self._compute_later()
        elif action == "apply":
            self.apply()
            panel_host.close()
        elif action == "cancel":
            panel_host.close()

    def _update_range(self, center: bool) -> None:
        """The offsets that cut the scan; the offset moved into them."""
        s = self.settings
        try:
            datum = self._datum_matrix()
            low, high = offset_range(self.vertices, s,
                                     global_matrix(self.scan_obj), datum)
        except SectionSketchError:
            low, high = 0.0, 0.0
        # A hair inside: a plane on a face cuts nothing useful.
        margin = 1e-3 * max(high - low, 1e-3)
        self.range = (low + margin, high - margin)
        if center or not low <= s.offset <= high:
            s.offset = round((low + high) / 2.0, 2)

    def _datum_matrix(self) -> Any:
        if self.settings.plane != "Datum" or not self.settings.datum:
            return None
        obj = self.scan_obj.Document.getObject(self.settings.datum)
        return None if obj is None else global_matrix(obj)

    # ------------------------------------------------------------- edits
    def _pick(self, value: Any) -> None:
        """Select the element nearest a click ``[x, y, mm per pixel]``."""
        if self.result is None:
            return
        x, y, scale = (float(v) for v in value)
        click = np.array([x, y])
        best, best_index = PICK_PIXELS * scale, -1
        for i, element in enumerate(self.result.elements):
            samples = element.sample(CURVE_POINTS)
            distance = _distance_to_polyline(click, samples)
            if distance < best:
                best, best_index = distance, i
        self.selected = best_index

    def _selected_element(self) -> Any:
        if self.result is None or not 0 <= self.selected < len(
                self.result.elements):
            return None
        return self.result.elements[self.selected]

    def _locate(self, index: int) -> tuple[int, int]:
        """(profile, element) of an element's index in the sketch."""
        assert self.result is not None  # nosec B101  # callers check
        for p, profile in enumerate(self.result.profiles):
            if index < len(profile.elements):
                return p, index
            index -= len(profile.elements)
        raise IndexError(index)

    def _edit_selected(self, op: str, kind: str = "") -> None:
        element = self._selected_element()
        if element is None or self.result is None:
            return
        profile, at = self._locate(self.selected)
        edit: dict[str, Any] = {"op": op, "profile": profile,
                                "start": element.start}
        if op == "kind":
            edit["kind"] = kind
        elif at + 1 >= len(self.result.profiles[profile].elements):
            return  # the last element has no next one
        self.settings.edits.append(edit)
        self._compute_later(keep=element.start, profile=profile)

    def _merge_previous(self) -> None:
        element = self._selected_element()
        if element is None:
            return
        profile, at = self._locate(self.selected)
        if at == 0:
            return
        before = self.result.profiles[profile].elements[at - 1]  # type: ignore
        self.settings.edits.append({"op": "merge", "profile": profile,
                                    "start": before.start})
        self._compute_later(keep=before.start, profile=profile)

    # --------------------------------------------------------- computing
    def _compute_later(self, keep: int = -1, profile: int = -1) -> None:
        lifecycle.registry().later(
            panel_host.SCOPE, lambda: self._compute_and_show(keep, profile))

    def _compute_and_show(self, keep: int = -1, profile: int = -1) -> None:
        self._compute()
        if keep >= 0 and self.result is not None:
            # Keep the edited element selected.
            index = sum(len(p.elements) for p in
                        self.result.profiles[:profile])
            for element in self.result.profiles[profile].elements:
                if element.start == keep:
                    self.selected = index
                    break
                index += 1
        self._draw()
        panel_host.refresh()

    def _compute(self) -> None:
        try:
            self.result = compute_for(self.scan_obj, self.settings)
            self.problem = ""
            if self.result.skipped_edits:
                self.problem = translate(
                    "ScanLab", "Some changes no longer fit the section")
        except SectionSketchError as error:
            self.result = None
            self.problem = str(error)
        if self.result is None or self.selected >= len(self.result.elements):
            self.selected = -1

    def _draw(self) -> None:
        vp = getattr(self.scan_obj.ViewObject, "Proxy", None)
        if vp is None or not hasattr(vp, "show_curves"):
            return
        if self.result is None:
            vp.show_curves([])
            return
        theme = panel_host.theme()
        colors = {kind: _rgb(theme.get(key, default)) for kind, key, default
                  in (("line", "accent", "#39c5bb"),
                      ("arc", "ok", "#4cc38a"),
                      ("circle", "ok", "#4cc38a"),
                      ("spline", "warn", "#e6b043"))}
        picked = _rgb(theme.get("bad", "#f0736b"))
        plane = self.result.plane
        curves = []
        for i, element in enumerate(self.result.elements):
            points = plane.to_3d(element.sample(CURVE_POINTS))
            selected = i == self.selected
            curves.append((points, picked if selected else
                           colors[element.kind],
                           LINE_WIDTH * (2.0 if selected else 1.0)))
        vp.show_curves(curves)

    # ------------------------------------------------------------- apply
    def apply(self) -> None:
        """Create or update the section and its sketch: one undo step."""
        import FreeCAD

        self._compute()
        if self.result is None:
            raise SectionSketchError(self.problem or translate(
                "ScanLab", "The plane doesn't cut the scan"))
        document = FreeCAD.getDocument(self.document)
        document.openTransaction(translate("ScanLab", "Section to sketch"))
        try:
            obj = self.section_obj
            if obj is None:
                obj = make_section(document, self.scan_obj, self.settings)
            else:
                write_settings(obj, self.settings)
            fallback = obj.Proxy.apply(obj, self.result, _active_body())
            obj.touch()
            document.recompute()
        except Exception:
            document.abortTransaction()
            raise
        document.commitTransaction()
        self.section_obj = obj
        if fallback != "all":
            FreeCAD.Console.PrintWarning(translate(
                "ScanLab", "ScanLab: the sketch solver refused some "
                "constraints; they were left out.") + f" ({fallback})\n")


def _active_body() -> Any:
    """The active Part Design body, if any."""
    try:
        import FreeCADGui

        view = FreeCADGui.ActiveDocument.ActiveView
        return view.getActiveObject("pdbody")
    except (AttributeError, RuntimeError):
        return None


def _distance_to_polyline(point: np.ndarray, polyline: np.ndarray) -> float:
    a, b = polyline[:-1], polyline[1:]
    d = b - a
    lengths = np.sum(d * d, axis=1)
    lengths[lengths == 0] = 1.0
    t = np.clip(np.sum((point - a) * d, axis=1) / lengths, 0.0, 1.0)
    nearest = a + t[:, None] * d
    return float(np.min(np.linalg.norm(nearest - point, axis=1)))


def _mm(value: float) -> str:
    return f"{value:.2f} mm"


def _rgb(color: str) -> tuple[float, float, float]:
    """(r, g, b) in 0..1 of a "#rrggbb" colour."""
    value = color.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0  # type: ignore[return-value]
                 for i in (0, 2, 4))


def _close_if(condition: bool) -> None:
    if condition:
        panel_host.close()


def _open(controller: SectionController) -> None:
    if panel_host.open_panel(controller, "SectionSketch.svg"):
        controller.started()


def start(scan_obj: Any, datum: Any = None) -> None:
    """Open the panel for a new section of ``scan_obj``."""
    _open(SectionController(scan_obj, datum=datum))


def edit(section_obj: Any) -> None:
    """Reopen the panel for an existing section."""
    scan = getattr(section_obj, "Scan", None)
    if scan is None:
        return
    _open(SectionController(scan, section_obj))
