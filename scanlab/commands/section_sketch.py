# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Section to sketch: open the section panel on the selected scan.

A datum plane selected with the scan becomes the section's plane.
"""

from __future__ import annotations

from typing import Any

from scanlab import icon, lifecycle
from scanlab.commands.align_scan import target_scan
from scanlab.i18n import QT_TRANSLATE_NOOP


def selected_datum() -> Any:
    """A datum plane among the selected objects, if any."""
    import FreeCADGui

    from scanlab.features.SectionSketch import DATUM_TYPES

    for obj in FreeCADGui.Selection.getSelection():
        if obj.TypeId in DATUM_TYPES:
            return obj
    return None


class SectionSketch:
    """The Section to sketch command."""

    def GetResources(self) -> dict[str, Any]:  # noqa: N802
        """Icon, menu text and tooltip."""
        return {
            "Pixmap": icon("SectionSketch.svg"),
            "MenuText": QT_TRANSLATE_NOOP("ScanLab_SectionSketch",
                                          "Section to sketch…"),
            "ToolTip": QT_TRANSLATE_NOOP(
                "ScanLab_SectionSketch",
                "Cut the selected scan with a plane and make the section a "
                "sketch of lines, arcs, circles and splines, with coincident "
                "and tangent joins and no dimensions"),
        }

    def IsActive(self) -> bool:  # noqa: N802
        """When there is one scan to cut."""
        try:
            return target_scan() is not None
        except Exception:  # noqa: BLE001 - polled by FreeCAD's toolbar
            return False

    def Activated(self) -> None:  # noqa: N802
        """Open the section panel."""
        try:
            scan = target_scan()
            if scan is not None:
                from scanlab.ui import section_panel

                section_panel.start(scan, selected_datum())
        except Exception as error:  # noqa: BLE001 - FreeCAD command
            lifecycle.report_error("Section to sketch", error)
