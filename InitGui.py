# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""ScanLab workbench: from a 3D scan to a parametric model."""
# FreeCAD runs this file with separate global and local namespaces: the
# methods below import what they need themselves.

import FreeCADGui


class ScanLabWorkbench(Workbench):  # noqa: F821 - provided by FreeCAD
    """Import, clean and align 3D scans; fit shapes; sections to sketches."""

    MenuText = "ScanLab"
    ToolTip = "Work with 3D scans: import, align, fit, sections, deviation"

    def __init__(self):
        from scanlab import icon

        self.__class__.Icon = icon("ScanLab.svg")

    def Initialize(self):
        """Executed once, the first time the workbench is activated."""
        from scanlab import commands, i18n

        i18n.install()
        names = commands.register()
        # The settings sit apart, after a separator.
        tools = [n for n in names if n != "ScanLab_Settings"]
        tools += ["Separator", "ScanLab_Settings"]
        self.appendToolbar("ScanLab", tools)
        self.appendMenu("ScanLab", tools)

    def Activated(self):
        """Nothing to start: ScanLab's hooks start with what needs them."""

    def Deactivated(self):
        """Panels stay open across workbenches, like the scans they edit."""

    def GetClassName(self):
        """Mandatory for a workbench written in Python."""
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(ScanLabWorkbench())
