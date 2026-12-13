# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Settings: open ScanLab's settings window."""

from __future__ import annotations

from typing import Any

from scanlab import icon, lifecycle
from scanlab.i18n import QT_TRANSLATE_NOOP


class Settings:
    """The Settings command."""

    def GetResources(self) -> dict[str, Any]:  # noqa: N802
        """Icon, menu text and tooltip."""
        return {
            "Pixmap": icon("Settings.svg"),
            "MenuText": QT_TRANSLATE_NOOP("ScanLab_Settings", "Settings…"),
            "ToolTip": QT_TRANSLATE_NOOP(
                "ScanLab_Settings",
                "ScanLab's settings: proxy of heavy scans, text size of "
                "the panels, what a new fit starts with"),
        }

    def IsActive(self) -> bool:  # noqa: N802
        """Always: the settings need no document."""
        return True

    def Activated(self) -> None:  # noqa: N802
        """Open the settings window."""
        try:
            from scanlab.ui import settings_window

            settings_window.show()
        except Exception as error:  # noqa: BLE001 - FreeCAD command
            lifecycle.report_error("Settings", error)
