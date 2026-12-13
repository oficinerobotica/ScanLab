# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The Fit primitive panel: paint a region, choose the shape, apply.

As in the mockup: the shape (plane, cylinder, sphere, cone), the brush,
the RANSAC tolerance, the measured values, rounding to standard values
and what Apply creates. Every stroke ends with a new fit on a later turn
of the event loop; the region is then drawn in two colours, the points on
the shape and the ones RANSAC left out.

Like the other panels it edits a draft: the fit object, its datum and its
solid are created or changed only by Apply (OK), as one undo step.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Any

import numpy as np

from scanlab import lifecycle, prefs
from scanlab.core.fitting import FitError
from scanlab.core.geometry import indices_within
from scanlab.core.primitives import Primitive
from scanlab.features.FitPrimitive import (
    KINDS,
    OUTPUTS,
    Settings,
    compute,
    height,
    make_fit,
    read_settings,
    sizes,
    write_settings,
)
from scanlab.i18n import translate
from scanlab.ui import panel_host
from scanlab.ui.align_panel import BRUSH_SHARE, REDRAW_MS, _nice, _rgb
from scanlab.viewport.brush import Brush

#: Range of the tolerance slider, in mm.
TOLERANCE_RANGE = (0.005, 2.0)


class FitController:
    """State and actions of the Fit primitive panel."""

    qml = "FitPanel.qml"

    def __init__(self, scan_obj: Any, fit_obj: Any = None) -> None:
        self.scan_obj = scan_obj
        self.fit_obj = fit_obj
        self.document = scan_obj.Document.Name
        scan = scan_obj.Proxy.scan(scan_obj)
        if scan is None:
            raise ValueError("the scan has no data")
        self.vertices = scan.vertices
        if fit_obj is not None:
            self.settings = read_settings(fit_obj)
        else:
            self.settings = Settings(
                kind=str(prefs.get("FitKind")),
                tolerance=float(prefs.get("FitTolerance")),
                round_values=bool(prefs.get("FitRound")),
            )
        diagonal = float(np.linalg.norm(scan.size()))
        self.radius = _nice(diagonal * BRUSH_SHARE)
        self.radius_max = _nice(diagonal * 0.25)
        self.result: Primitive | None = None
        self.on_shape: np.ndarray = np.zeros(0, dtype=bool)
        self.problem = ""
        self.redraw_pending = False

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
        watched = [o for o in (self.scan_obj, self.fit_obj) if o]
        registry.on(scope, "slotDeletedObject",
                    lambda obj: _close_if(obj in watched))
        self._fit()
        self._draw_region()
        panel_host.refresh()

    def closed(self) -> None:
        """Take the painted region off the scan (unless it is gone)."""
        with suppress(ReferenceError, NameError, RuntimeError):
            vp = getattr(self.scan_obj.ViewObject, "Proxy", None)
            if vp is not None and hasattr(vp, "show_regions"):
                vp.show_regions([])

    # ------------------------------------------------------------- state
    def state(self) -> dict[str, Any]:
        """What FitPanel.qml shows."""
        s = self.settings
        return {
            "title": translate("ScanLab", "Fit primitive"),
            "subtitle": str(self.scan_obj.Label),
            "kindIndex": KINDS.index(s.kind),
            "radius": self.radius,
            "radiusMax": self.radius_max,
            "tolerance": s.tolerance,
            "toleranceMin": TOLERANCE_RANGE[0],
            "toleranceMax": TOLERANCE_RANGE[1],
            "painted": int(self._region().size),
            "rows": self._rows(),
            "roundValues": s.round_values,
            "roundLabel": self._round_label(),
            "outputIndex": OUTPUTS.index(s.output),
            "problem": self.problem,
            "canApply": self.result is not None,
            "isNew": self.fit_obj is None,
        }

    def _rows(self) -> list[dict[str, Any]]:
        """Measured values: [{label, value, decimals, unit}]."""
        fit = self.result
        if fit is None:
            return []
        rows: list[dict[str, Any]] = []

        def number(label: str, value: float, decimals: int,
                   unit: str = "mm") -> None:
            rows.append({"label": label, "value": float(value),
                         "decimals": decimals, "unit": unit})

        if fit.kind in ("cylinder", "sphere"):
            number(translate("ScanLab", "Diameter"), fit.diameter, 3)
        if fit.kind == "cone":
            number(translate("ScanLab", "Included angle"),
                   np.degrees(2.0 * fit.angle), 2, "°")
        if fit.kind in ("cylinder", "cone"):
            number(translate("ScanLab", "Height"), height(fit), 2)
        if fit.kind == "plane":
            a0, a1, b0, b1 = fit.extent
            number(translate("ScanLab", "Length"), a1 - a0, 1)
            number(translate("ScanLab", "Width"), b1 - b0, 1)
        number(translate("ScanLab", "Inliers"), fit.inliers, 0,
               f"· {round(100.0 * fit.inlier_ratio)}%")
        number(translate("ScanLab", "RMS"), fit.rms, 3)
        return rows

    def _round_label(self) -> str:
        """The switch's text, with the standard value it would use."""
        base = translate("ScanLab", "Round to a standard value")
        fit = self.result
        if fit is None or fit.kind == "plane":
            return base
        chosen = sizes(fit, True)
        if not chosen.rounded:
            return base + translate("ScanLab", " (none close)")
        if fit.kind == "cone":
            return f"{base} ({chosen.angle_label})"
        label = chosen.diameter_label
        unit = "" if label.endswith(" in") else " mm"
        return f"{base} (Ø {label}{unit})"

    def _region(self) -> np.ndarray:
        return np.asarray(self.settings.region, dtype=np.int64)

    # ----------------------------------------------------------- changes
    def set(self, name: str, value: Any) -> None:
        """A control of the panel changed."""
        s = self.settings
        if name == "radius":
            self.radius = max(float(value), 1e-3)
            return
        if name == "kindIndex":
            s.kind = KINDS[int(value)]
            prefs.put("FitKind", s.kind)
        elif name == "tolerance":
            s.tolerance = min(max(float(value), TOLERANCE_RANGE[0]),
                              TOLERANCE_RANGE[1])
            prefs.put("FitTolerance", s.tolerance)
        elif name == "roundValues":
            s.round_values = bool(value)
            prefs.put("FitRound", s.round_values)
            return
        elif name == "outputIndex":
            s.output = OUTPUTS[int(value)]
            return
        else:
            return
        self._fit_later()

    def trigger(self, action: str) -> None:
        """A button of the panel was pressed."""
        if action == "clear":
            self.settings.region = np.zeros(0, np.int64)
            self.result = None
            self.problem = ""
            self._draw_region()
        elif action == "apply":
            self.apply()
            panel_host.close()
        elif action == "cancel":
            panel_host.close()

    # ------------------------------------------------------------- brush
    def _paint(self, center: np.ndarray, erase: bool) -> None:
        touched = indices_within(self.vertices, center, self.radius)
        region = self._region()
        region = (np.setdiff1d(region, touched) if erase
                  else np.union1d(region, touched))
        self.settings.region = region
        self.on_shape = np.zeros(0, dtype=bool)  # until the next fit
        if not self.redraw_pending:
            self.redraw_pending = True
            lifecycle.registry().later(panel_host.SCOPE, self._draw_region,
                                       REDRAW_MS)

    def _stroke_end(self) -> None:
        self._fit_later()

    def _draw_region(self) -> None:
        self.redraw_pending = False
        vp = getattr(self.scan_obj.ViewObject, "Proxy", None)
        if vp is None or not hasattr(vp, "show_regions"):
            return
        region = self._region()
        if region.size == 0:
            vp.show_regions([])
            return
        theme = panel_host.theme()
        accent = _rgb(theme.get("accent", "#39c5bb"))
        points = self.vertices[region]
        if self.on_shape.size != region.size:
            vp.show_regions([(points, accent)])
            return
        bad = _rgb(theme.get("bad", "#f0736b"))
        vp.show_regions([(points[self.on_shape], accent),
                         (points[~self.on_shape], bad)])

    # --------------------------------------------------------------- fit
    def _fit_later(self) -> None:
        lifecycle.registry().later(panel_host.SCOPE, self._fit_and_show)

    def _fit_and_show(self) -> None:
        self._fit()
        self._draw_region()
        panel_host.refresh()

    def _fit(self) -> None:
        region = self._region()
        try:
            self.result = compute(self.vertices, self.settings)
            self.problem = ""
            distances = self.result.distances(self.vertices[region])
            self.on_shape = distances <= self.settings.tolerance
        except FitError as error:
            self.result = None
            self.on_shape = np.zeros(0, dtype=bool)
            self.problem = "" if region.size == 0 else str(error)

    def apply(self) -> None:
        """Create or update the fit, its datum and solid: one undo step."""
        import FreeCAD

        self._fit()
        if self.result is None:
            raise FitError(self.problem or translate(
                "ScanLab", "Paint the region to fit first"))
        document = FreeCAD.getDocument(self.document)
        document.openTransaction(translate("ScanLab", "Fit primitive"))
        try:
            fit = self.fit_obj
            if fit is None:
                fit = make_fit(document, self.scan_obj, self.settings)
            else:
                write_settings(fit, self.settings)
            fit.touch()
            document.recompute()
            fit.Proxy.apply(fit)
            document.recompute()
        except Exception:
            document.abortTransaction()
            raise
        document.commitTransaction()
        self.fit_obj = fit


def _close_if(condition: bool) -> None:
    if condition:
        panel_host.close()


def _open(controller: FitController) -> None:
    if panel_host.open_panel(controller, "FitPrimitive.svg"):
        controller.started()


def start(scan_obj: Any) -> None:
    """Open the panel for a new fit on ``scan_obj``."""
    _open(FitController(scan_obj))


def edit(fit_obj: Any) -> None:
    """Reopen the panel for an existing fit."""
    scan = getattr(fit_obj, "Scan", None)
    if scan is None:
        return
    _open(FitController(scan, fit_obj))
