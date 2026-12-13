# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""ScanLab: from a 3D scan to a parametric model, in FreeCAD.

Packages:

* ``core``: computation on numpy arrays, no FreeCAD (tested with pytest);
* ``features``: the document objects (FeaturePython) and their views;
* ``commands``: one module per toolbar command;
* ``viewport``: Coin nodes and interaction in the 3D view;
* ``ui``: the QML panels, in the task panel.

Every observer, callback, sensor and timer goes through ``lifecycle``.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "resources" / "icons"
TRANSLATIONS = ROOT / "translations"
QML = Path(__file__).resolve().parent / "ui" / "qml"


def icon(name: str) -> str:
    """Path of an icon in resources/icons, as FreeCAD wants it."""
    return str(ICONS / name)
