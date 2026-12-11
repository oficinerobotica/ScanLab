# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The floating QML panels.

* ``panel_host``: the one panel over the 3D view, opened and closed;
* ``bridge``: the theme, and the object QML talks to;
* ``import_panel``, ``align_panel``: what each panel shows and does.

QML holds no FreeCAD logic: it shows ``bridge.state`` and calls
``bridge.set(name, value)`` and ``bridge.trigger(action)``.
"""
