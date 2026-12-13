# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""ScanLab's commands, one module each, and their toolbar order."""

from __future__ import annotations


def register() -> list[str]:
    """Add every command to FreeCAD; their names, in toolbar order."""
    import FreeCADGui

    from scanlab.commands import (
        align_scan,
        fit_primitive,
        import_scan,
        section_sketch,
        settings,
    )

    commands = {
        "ScanLab_ImportScan": import_scan.ImportScan(),
        "ScanLab_AlignScan": align_scan.AlignScan(),
        "ScanLab_FitPrimitive": fit_primitive.FitPrimitive(),
        "ScanLab_SectionSketch": section_sketch.SectionSketch(),
        "ScanLab_Settings": settings.Settings(),
    }
    for name, command in commands.items():
        FreeCADGui.addCommand(name, command)
    return list(commands)
