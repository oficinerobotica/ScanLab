# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Import scan: choose a file, then set units and proxy in the panel."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scanlab import icon, lifecycle, prefs
from scanlab.core import mesh_io
from scanlab.i18n import QT_TRANSLATE_NOOP, translate


class ImportScan:
    """The Import scan command."""

    def GetResources(self) -> dict[str, Any]:  # noqa: N802
        """Icon, menu text and tooltip."""
        return {
            "Pixmap": icon("ImportScan.svg"),
            "MenuText": QT_TRANSLATE_NOOP("ScanLab_ImportScan",
                                          "Import scan…"),
            "ToolTip": QT_TRANSLATE_NOOP(
                "ScanLab_ImportScan",
                "Import a mesh (STL, OBJ, PLY, 3MF) or a point cloud "
                "(XYZ, ASC, PTS) from a 3D scanner"),
        }

    def IsActive(self) -> bool:  # noqa: N802
        """Always: without a document, one is created."""
        return True

    def Activated(self) -> None:  # noqa: N802
        """Ask for a file and open the Import panel."""
        try:
            path = _ask_file()
            if path:
                from scanlab.ui import import_panel

                import_panel.start_import(path)
        except Exception as error:  # noqa: BLE001 - FreeCAD command
            lifecycle.report_error("Import scan", error)


def _ask_file() -> str:
    import FreeCADGui
    from PySide import QtWidgets

    path, _ = QtWidgets.QFileDialog.getOpenFileName(
        FreeCADGui.getMainWindow(),
        translate("ScanLab", "Import scan"),
        str(prefs.get("LastDirectory")),
        mesh_io.file_filter(translate("ScanLab", "Scans")),
    )
    if path:
        prefs.put("LastDirectory", str(Path(path).parent))
    return str(path)
