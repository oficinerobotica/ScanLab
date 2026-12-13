# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The QML panels, shown in FreeCAD's task panel.

* ``panel_host``: the one panel in the task panel, opened and closed;
* ``bridge``: the theme, and the object QML talks to;
* ``import_panel``, ``align_panel``, ``fit_panel``: what each panel shows
  and does;
* ``settings_window``: the settings, in a window of their own.

QML holds no FreeCAD logic: it shows ``bridge.state`` and calls
``bridge.set(name, value)`` and ``bridge.trigger(action)``.
"""
