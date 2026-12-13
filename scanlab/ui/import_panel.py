# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The Import panel: units, scale and proxy of a scan.

Opened by the Import command with a freshly read file, and by a double
click on a scan in the tree for the same settings. The panel edits a
draft: nothing changes in the document until Import (or Apply), which is
one undo step. Cancel leaves the document as it was.

The unit is the one the file declares (3MF), else a guess from its size
(``core.units``); the panel says which, and shows the resulting size so
a wrong guess is easy to see.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

from scanlab import lifecycle, prefs
from scanlab.core import lod, mesh_io, units
from scanlab.core.scandata import ScanData
from scanlab.i18n import translate
from scanlab.ui import panel_host

UNIT_CODES = list(units.UNITS)
UNIT_LABELS = ["µm", "mm", "cm", "m", "in", "ft"]


class ImportController:
    """State and actions of the Import panel."""

    qml = "ImportPanel.qml"

    def __init__(self, document: str, scan: ScanData, path: str = "",
                 obj: Any = None) -> None:
        self.document = document
        self.scan = scan
        self.path = path
        self.obj = obj
        if obj is None:
            guess = units.detect(scan.unit, float(scan.size().max()))
            self.unit, self.unit_source = guess.unit, guess.source
            self.scale = 1.0
            self.budget = int(prefs.get("ProxyTriangles"))
            self.proxy_on = True
            self.to_origin = True
        else:
            self.unit = str(obj.Unit)
            self.unit_source = "declared" if scan.unit else "chosen"
            self.scale = float(obj.Scale)
            self.budget = int(obj.ProxyTriangles)
            self.proxy_on = obj.ViewObject.NavigationProxy != "Never"
            self.to_origin = False

    # ------------------------------------------------------------- state
    def state(self) -> dict[str, Any]:
        """What ImportPanel.qml shows."""
        size = self.scan.size() * units.factor(self.unit) * self.scale
        notes = {
            "declared": translate("ScanLab", "Unit declared in the file"),
            "guessed": translate(
                "ScanLab",
                "Unit guessed from the size: check the size below"),
            "chosen": translate("ScanLab", "Unit chosen at import"),
        }
        name = Path(self.path).name if self.path else str(self.obj.Label)
        return {
            "title": translate("ScanLab", "Import scan") if self.is_new
            else translate("ScanLab", "Scan settings"),
            "subtitle": name,
            "isNew": self.is_new,
            "format": mesh_io.format_name(self.path) if self.path
            else str(self.obj.Format),
            "points": self.scan.point_count,
            "triangles": self.scan.triangle_count,
            "isMesh": self.scan.is_mesh,
            "unitLabels": UNIT_LABELS,
            "unitIndex": UNIT_CODES.index(self.unit),
            "unitNote": notes[self.unit_source],
            "scale": self.scale,
            "size": [float(v) for v in size],
            "proxyOn": self.proxy_on,
            "budget": self.budget,
            "budgetMin": lod.MIN_BUDGET,
            "budgetMax": lod.MAX_BUDGET,
            "needsProxy": lod.needs_proxy(self.scan, self.budget),
            "toOrigin": self.to_origin,
            "applyLabel": translate("ScanLab", "Import") if self.is_new
            else translate("ScanLab", "Apply"),
        }

    @property
    def is_new(self) -> bool:
        """True while the scan isn't in the document yet."""
        return self.obj is None

    # ----------------------------------------------------------- changes
    def set(self, name: str, value: Any) -> None:
        """A control of the panel changed."""
        if name == "unitIndex":
            self.unit = UNIT_CODES[int(value)]
            self.unit_source = "chosen"
        elif name == "scale":
            scale = float(value)
            if not scale > 0.0:
                raise ValueError(
                    translate("ScanLab", "The scale must be above zero"))
            self.scale = scale
        elif name == "budget":
            self.budget = int(np.clip(int(value), lod.MIN_BUDGET,
                                      lod.MAX_BUDGET))
        elif name == "proxyOn":
            self.proxy_on = bool(value)
        elif name == "toOrigin":
            self.to_origin = bool(value)

    def trigger(self, action: str) -> None:
        """A button of the panel was pressed."""
        if action == "apply":
            self.apply()
            panel_host.close()
        elif action == "cancel":
            panel_host.close()

    def closed(self) -> None:
        """Nothing to clean: the panel installed no hooks of its own."""

    def apply(self) -> None:
        """Put the scan in the document, or update it: one undo step."""
        import FreeCAD
        import FreeCADGui

        document = FreeCAD.getDocument(self.document)
        with busy():
            document.openTransaction(
                translate("ScanLab", "Import scan") if self.is_new
                else translate("ScanLab", "Scan settings"))
            try:
                obj = self._create(document) if self.is_new else self._update()
                document.recompute()
            except Exception:
                document.abortTransaction()
                raise
            document.commitTransaction()
        if self.is_new:
            self.obj = obj
            FreeCADGui.SendMsgToActiveView("ViewFit")
            prefs.put("ProxyTriangles", self.budget)

    def _create(self, document: Any) -> Any:
        import FreeCAD

        from scanlab.features.ScanObject import make_scan

        obj = make_scan(document, self.scan, Path(self.path).stem,
                        self.path, self.unit, self.scale, self.budget)
        self._set_proxy_mode(obj)
        if self.to_origin:
            low, high = self.scan.bounds()
            factor = units.factor(self.unit) * self.scale
            base = -np.array([(low[0] + high[0]) / 2,
                              (low[1] + high[1]) / 2, low[2]]) * factor
            obj.Placement = FreeCAD.Placement(FreeCAD.Vector(*base),
                                              FreeCAD.Rotation())
        return obj

    def _update(self) -> Any:
        obj = self.obj
        obj.Unit = self.unit
        obj.Scale = self.scale
        if obj.ProxyTriangles != self.budget:
            obj.ProxyTriangles = self.budget
            obj.Proxy.save_proxy(obj)
        self._set_proxy_mode(obj)
        return obj

    def _set_proxy_mode(self, obj: Any) -> None:
        if obj.ViewObject is None:
            return
        mode = "Auto" if self.proxy_on else "Never"
        if obj.ViewObject.NavigationProxy != mode:
            obj.ViewObject.NavigationProxy = mode


@contextmanager
def busy() -> Iterator[None]:
    """Wait cursor for a block of heavy work."""
    from PySide import QtCore, QtWidgets

    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        yield
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


def start_import(path: str) -> None:
    """Read ``path`` and open the Import panel for it (Import command)."""
    import FreeCAD

    with busy():
        try:
            scan = mesh_io.load(path)
        except (OSError, mesh_io.ScanFormatError) as error:
            _warn(translate("ScanLab", "Could not read the scan"),
                  str(error))
            return
    document = FreeCAD.ActiveDocument or FreeCAD.newDocument()
    controller = ImportController(document.Name, scan, path)
    if panel_host.other_task_open():
        _warn(translate("ScanLab", "Import scan"), translate(
            "ScanLab", "Close the open task first."))
        return
    if not panel_host.open_panel(controller, "ImportScan.svg"):
        controller.apply()  # no panel here: import with the defaults


def edit(obj: Any) -> None:
    """Open the panel for a scan already in the document."""
    from scanlab.features.ScanObject import is_scan

    if not is_scan(obj):
        return
    scan = obj.Proxy.raw(obj)
    if scan is None:
        return
    controller = ImportController(obj.Document.Name, scan, obj=obj)
    if panel_host.open_panel(controller, "ScanObject.svg"):
        lifecycle.registry().on(
            panel_host.SCOPE, "slotDeletedObject",
            lambda deleted: _close_if(deleted == obj),
        )


def _close_if(condition: bool) -> None:
    if condition:
        panel_host.close()


def _warn(title: str, text: str) -> None:
    import FreeCAD
    import FreeCADGui
    from PySide import QtWidgets

    FreeCAD.Console.PrintError(f"ScanLab: {title}: {text}\n")
    QtWidgets.QMessageBox.warning(FreeCADGui.getMainWindow(), title, text)
