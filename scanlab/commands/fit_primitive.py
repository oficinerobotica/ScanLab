# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Fit primitive: open the fit panel on the selected scan."""

from __future__ import annotations

from typing import Any

from scanlab import icon, lifecycle
from scanlab.commands.align_scan import target_scan
from scanlab.i18n import QT_TRANSLATE_NOOP


class FitPrimitive:
    """The Fit primitive command."""

    def GetResources(self) -> dict[str, Any]:  # noqa: N802
        """Icon, menu text and tooltip."""
        return {
            "Pixmap": icon("FitPrimitive.svg"),
            "MenuText": QT_TRANSLATE_NOOP("ScanLab_FitPrimitive",
                                          "Fit primitive…"),
            "ToolTip": QT_TRANSLATE_NOOP(
                "ScanLab_FitPrimitive",
                "Paint a region of the selected scan and fit a plane, a "
                "cylinder, a sphere or a cone to it: creates a datum and a "
                "Part solid"),
        }

    def IsActive(self) -> bool:  # noqa: N802
        """When there is one scan to fit on."""
        try:
            return target_scan() is not None
        except Exception:  # noqa: BLE001 - polled by FreeCAD's toolbar
            return False

    def Activated(self) -> None:  # noqa: N802
        """Open the fit panel."""
        try:
            scan = target_scan()
            if scan is not None:
                from scanlab.ui import fit_panel

                fit_panel.start(scan)
        except Exception as error:  # noqa: BLE001 - FreeCAD command
            lifecycle.report_error("Fit primitive", error)
