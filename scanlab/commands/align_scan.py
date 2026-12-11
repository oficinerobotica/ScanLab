# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Align 3-2-1: open the alignment panel on the selected scan."""

from __future__ import annotations

from typing import Any

from scanlab import icon, lifecycle
from scanlab.i18n import QT_TRANSLATE_NOOP


def target_scan() -> Any:
    """The selected scan, or the document's only scan; else None."""
    import FreeCAD
    import FreeCADGui

    from scanlab.features.ScanObject import is_scan

    selected = [o for o in FreeCADGui.Selection.getSelection()
                if is_scan(o)]
    if len(selected) == 1:
        return selected[0]
    document = FreeCAD.ActiveDocument
    scans = [] if document is None else [
        o for o in document.Objects if is_scan(o)]
    return scans[0] if len(scans) == 1 and not selected else None


class AlignScan:
    """The Align 3-2-1 command."""

    def GetResources(self) -> dict[str, Any]:  # noqa: N802
        """Icon, menu text and tooltip."""
        return {
            "Pixmap": icon("AlignScan.svg"),
            "MenuText": QT_TRANSLATE_NOOP("ScanLab_AlignScan",
                                          "Align 3-2-1…"),
            "ToolTip": QT_TRANSLATE_NOOP(
                "ScanLab_AlignScan",
                "Place the selected scan in a coordinate system: a plane, "
                "an axis and an origin painted on it, or its principal "
                "axes"),
        }

    def IsActive(self) -> bool:  # noqa: N802
        """When there is one scan to align."""
        try:
            return target_scan() is not None
        except Exception:  # noqa: BLE001 - polled by FreeCAD's toolbar
            return False

    def Activated(self) -> None:  # noqa: N802
        """Open the alignment panel."""
        try:
            scan = target_scan()
            if scan is not None:
                from scanlab.ui import align_panel

                align_panel.start(scan)
        except Exception as error:  # noqa: BLE001 - FreeCAD command
            lifecycle.report_error("Align 3-2-1", error)
