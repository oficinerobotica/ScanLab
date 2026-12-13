# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The Align 3-2-1 panel: paint three features, see the fit, apply.

The three steps of the mockup (primary plane, secondary axis, origin)
are cards: the active one receives the brush strokes. Every stroke ends
with a new fit on a later turn of the event loop, so the brush never
waits for it. "Auto-align (PCA)" replaces the painted features with the
principal axes; painting again goes back to 3-2-1.

Like the Import panel it edits a draft: the alignment object is created
or changed, and the scan moved or the LCS placed, only by OK or Apply,
each one undo step. Apply keeps the panel open, so the alignment can be
refined and applied again; the next Apply or OK updates the same
alignment object.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Any

import numpy as np

from scanlab import lifecycle
from scanlab.core.alignment import Alignment, AlignmentError
from scanlab.core.geometry import indices_within
from scanlab.features.AlignFrame import (
    AXES,
    RESULTS,
    SECONDARY_KINDS,
    TERTIARY_KINDS,
    Settings,
    compute,
    make_align_frame,
    read_settings,
    write_settings,
)
from scanlab.i18n import translate
from scanlab.ui import panel_host
from scanlab.viewport.brush import Brush

STEPS = ("primary", "secondary", "tertiary")
PLANE_OF_NORMAL = {"Z": "XY", "Y": "XZ", "X": "YZ"}
#: Theme colour of each step's painted region.
STEP_COLORS = {"primary": "accent", "secondary": "warn", "tertiary": "ok"}
#: Default brush radius as a share of the scan's diagonal.
BRUSH_SHARE = 0.03
#: Wait before redrawing painted regions during a stroke.
REDRAW_MS = 40


def _nice(value: float) -> float:
    """``value`` rounded to 1, 2 or 5 times a power of ten."""
    if value <= 0:
        return 1.0
    power = 10.0 ** np.floor(np.log10(value))
    return float(min((1, 2, 5, 10), key=lambda k: abs(k * power - value))
                 * power)


class AlignController:
    """State and actions of the Align panel."""

    qml = "AlignPanel.qml"
    has_apply = True  # an Apply button in the task box

    def __init__(self, scan_obj: Any, frame_obj: Any = None) -> None:
        self.scan_obj = scan_obj
        self.frame_obj = frame_obj
        self.document = scan_obj.Document.Name
        scan = scan_obj.Proxy.scan(scan_obj)
        if scan is None:
            raise ValueError("the scan has no data")
        self.vertices = scan.vertices
        self.settings = (read_settings(frame_obj) if frame_obj is not None
                         else Settings())
        self.active = next(
            (k for k in STEPS if self._region(k).size == 0), "primary")
        diagonal = float(np.linalg.norm(scan.size()))
        self.radius = _nice(diagonal * BRUSH_SHARE)
        self.radius_max = _nice(diagonal * 0.25)
        self.result: Alignment | None = None
        self.problem = ""
        self.redraw_pending = False
        self.applied = 0  # Apply presses since the panel opened

    # --------------------------------------------------------- lifecycle
    def started(self) -> None:
        """Hooks of the open panel: brush, deleted objects."""
        import FreeCADGui

        registry = lifecycle.registry()
        scope = panel_host.SCOPE
        brush = Brush(scope, self.scan_obj, self._paint, self._stroke_end)
        gui_document = FreeCADGui.getDocument(self.document)
        for view in gui_document.mdiViewsOfType("Gui::View3DInventor"):
            brush.attach(view)
        # The alignment may appear later (Apply): look it up on each event.
        registry.on(scope, "slotDeletedObject",
                    lambda obj: _close_if(obj in (self.scan_obj,
                                                  self.frame_obj)))
        self._fit()
        self._draw_regions()
        panel_host.refresh()

    def closed(self) -> None:
        """Take the painted regions off the scan (unless it is gone)."""
        with suppress(ReferenceError, NameError, RuntimeError):
            vp = getattr(self.scan_obj.ViewObject, "Proxy", None)
            if vp is not None and hasattr(vp, "show_regions"):
                vp.show_regions([])

    # ------------------------------------------------------------- state
    def state(self) -> dict[str, Any]:
        """What AlignPanel.qml shows."""
        s = self.settings
        secondary_axes = [a for a in "XYZ" if a != s.primary_axis]
        return {
            "title": translate("ScanLab", "Align 3-2-1"),
            "subtitle": str(self.scan_obj.Label),
            "steps": [self._step(k) for k in STEPS],
            "active": self.active,
            "method": s.method,
            "primaryAxisLabels": [PLANE_OF_NORMAL[a] for a in AXES],
            "primaryAxisIndex": AXES.index(s.primary_axis),
            "secondaryAxisLabels": secondary_axes,
            "secondaryAxisIndex": secondary_axes.index(s.secondary_axis),
            "secondaryKindIndex": SECONDARY_KINDS.index(s.secondary_kind),
            "tertiaryKindIndex": TERTIARY_KINDS.index(s.tertiary_kind),
            "flipPrimary": s.flip_primary,
            "flipSecondary": s.flip_secondary,
            "resultIndex": RESULTS.index(s.result),
            "radius": self.radius,
            "radiusMax": self.radius_max,
            "problem": self.problem,
            "canApply": self.result is not None,
            "isNew": self.frame_obj is None,
            "applied": self.applied,
        }

    def _step(self, key: str) -> dict[str, Any]:
        s = self.settings
        result = self.result
        feature = None if result is None else result.features.get(key)
        kinds = {"primary": "Plane", "secondary": s.secondary_kind,
                 "tertiary": s.tertiary_kind}
        titles = {
            "primary": translate("ScanLab", "Primary plane → {0}").format(
                PLANE_OF_NORMAL[s.primary_axis]),
            "secondary": translate("ScanLab", "Secondary axis → {0}").format(
                s.secondary_axis),
            "tertiary": translate("ScanLab", "Origin"),
        }
        hints = {
            "Plane": translate("ScanLab", "Paint on a flat face"),
            "Line": translate("ScanLab", "Paint along a straight edge"),
            "Point": translate("ScanLab", "Paint around a point"),
            "None": translate("ScanLab", "Not used"),
        }
        count = int(self._region(key).size)
        if kinds[key] == "None":
            status = "off"
        elif feature is not None:
            status = "done"
        elif count:
            status = "error"
        else:
            status = "todo"
        figure_label, figure = "", -1.0
        if feature is not None and feature.kind == "plane":
            figure_label = translate("ScanLab", "flatness")
            figure = feature.flatness
        elif feature is not None:
            figure_label = translate("ScanLab", "spread")
            figure = feature.rms
        return {
            "key": key,
            "number": STEPS.index(key) + 1,
            "title": titles[key],
            "hint": hints[kinds[key]],
            "count": count,
            "figureLabel": figure_label,
            "figure": figure,
            "status": status,
        }

    def _region(self, key: str) -> np.ndarray:
        return np.asarray(getattr(self.settings, key), dtype=np.int64)

    # ----------------------------------------------------------- changes
    def set(self, name: str, value: Any) -> None:
        """A control of the panel changed."""
        s = self.settings
        if name == "active":
            self.active = str(value)
            return
        if name == "radius":
            self.radius = max(float(value), 1e-3)
            return
        if name == "primaryAxisIndex":
            s.primary_axis = AXES[int(value)]
            if s.secondary_axis == s.primary_axis:
                s.secondary_axis = next(
                    a for a in "XYZ" if a != s.primary_axis)
        elif name == "secondaryAxisIndex":
            s.secondary_axis = [a for a in "XYZ"
                                if a != s.primary_axis][int(value)]
        elif name == "secondaryKindIndex":
            s.secondary_kind = SECONDARY_KINDS[int(value)]
        elif name == "tertiaryKindIndex":
            s.tertiary_kind = TERTIARY_KINDS[int(value)]
        elif name == "flipPrimary":
            s.flip_primary = bool(value)
        elif name == "flipSecondary":
            s.flip_secondary = bool(value)
        elif name == "resultIndex":
            s.result = RESULTS[int(value)]
            return
        else:
            return
        self._fit_later()

    def trigger(self, action: str) -> None:
        """A button of the panel was pressed."""
        if action == "clear":
            setattr(self.settings, self.active, np.zeros(0, np.int64))
            self._draw_regions()
            self._fit_later()
        elif action == "pca":
            self.settings.method = "PCA"
            self._fit_later()
        elif action == "apply":
            self.apply()
            panel_host.close()
        elif action == "apply_keep":
            self.apply()
            self.applied += 1
        elif action == "cancel":
            panel_host.close()

    # ------------------------------------------------------------- brush
    def _paint(self, center: np.ndarray, erase: bool) -> None:
        if self.active not in STEPS:
            return
        touched = indices_within(self.vertices, center, self.radius)
        region = self._region(self.active)
        region = (np.setdiff1d(region, touched) if erase
                  else np.union1d(region, touched))
        setattr(self.settings, self.active, region)
        self.settings.method = "3-2-1"
        if not self.redraw_pending:
            self.redraw_pending = True
            lifecycle.registry().later(panel_host.SCOPE, self._draw_regions,
                                       REDRAW_MS)

    def _stroke_end(self) -> None:
        self._fit_later()

    def _draw_regions(self) -> None:
        self.redraw_pending = False
        vp = getattr(self.scan_obj.ViewObject, "Proxy", None)
        if vp is None or not hasattr(vp, "show_regions"):
            return
        theme = panel_host.theme()
        regions = []
        for key in STEPS:
            region = self._region(key)
            if region.size:
                color = _rgb(theme.get(STEP_COLORS[key], "#39c5bb"))
                regions.append((self.vertices[region], color))
        vp.show_regions(regions)

    # --------------------------------------------------------------- fit
    def _fit_later(self) -> None:
        lifecycle.registry().later(panel_host.SCOPE, self._fit_and_show)

    def _fit_and_show(self) -> None:
        self._fit()
        panel_host.refresh()

    def _fit(self) -> None:
        try:
            self.result = compute(self.vertices, self.settings)
            self.problem = ""
        except AlignmentError as error:
            self.result = None
            self.problem = (
                "" if self._region("primary").size == 0
                and self.settings.method != "PCA" else str(error))

    def apply(self) -> None:
        """Create or update the alignment and use it: one undo step."""
        import FreeCAD

        self._fit()
        if self.result is None:
            raise AlignmentError(self.problem or translate(
                "ScanLab", "Paint the primary plane first"))
        document = FreeCAD.getDocument(self.document)
        document.openTransaction(translate("ScanLab", "Align scan"))
        try:
            frame = self.frame_obj
            if frame is None:
                frame = make_align_frame(document, self.scan_obj,
                                         self.settings)
            else:
                write_settings(frame, self.settings)
            document.recompute()
            frame.Proxy.apply(frame)
            document.recompute()
        except Exception:
            document.abortTransaction()
            raise
        document.commitTransaction()
        self.frame_obj = frame


def _close_if(condition: bool) -> None:
    if condition:
        panel_host.close()


def _rgb(color: str) -> tuple[float, float, float]:
    """(r, g, b) in 0..1 of a "#rrggbb" colour."""
    value = color.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0  # type: ignore[return-value]
                 for i in (0, 2, 4))


def _open(controller: AlignController) -> None:
    if panel_host.open_panel(controller, "AlignScan.svg"):
        controller.started()


def start(scan_obj: Any) -> None:
    """Open the panel for a new alignment of ``scan_obj``."""
    _open(AlignController(scan_obj))


def edit(frame_obj: Any) -> None:
    """Reopen the panel for an existing alignment."""
    scan = getattr(frame_obj, "Scan", None)
    if scan is None:
        return
    _open(AlignController(scan, frame_obj))
