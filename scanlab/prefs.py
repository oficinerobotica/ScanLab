# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""ScanLab's preferences, in FreeCAD's parameter tree (Mod/ScanLab).

Every value has its default here; nothing else in ScanLab calls
``App.ParamGet`` for ScanLab's own values.
"""

from __future__ import annotations

from typing import Any

from scanlab.core import lod

PATH = "User parameter:BaseApp/Preferences/Mod/ScanLab"

DEFAULTS: dict[str, Any] = {
    "ProxyTriangles": lod.DEFAULT_BUDGET,  # navigation proxy budget
    "ProxyDelayMs": 250,  # still time before the full scan comes back
    "FontScale": 1.0,  # panels' text, 1.0 = 15 px
    "PanelX": -1,  # panel position in the 3D view area, -1 = default
    "PanelY": -1,
    "LastDirectory": "",
}

_GETTERS = {bool: "GetBool", int: "GetInt", float: "GetFloat",
            str: "GetString"}
_SETTERS = {bool: "SetBool", int: "SetInt", float: "SetFloat",
            str: "SetString"}


def _group() -> Any:
    import FreeCAD

    return FreeCAD.ParamGet(PATH)


def get(name: str) -> Any:
    """The value of preference ``name``, or its default."""
    default = DEFAULTS[name]
    return getattr(_group(), _GETTERS[type(default)])(name, default)


def put(name: str, value: Any) -> None:
    """Store ``value`` for preference ``name``."""
    kind = type(DEFAULTS[name])
    getattr(_group(), _SETTERS[kind])(name, kind(value))
