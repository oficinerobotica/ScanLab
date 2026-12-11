# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Pure computation of ScanLab: Python's standard library and numpy only.

Nothing in this package imports FreeCAD, Coin or Qt, so every module can be
tested from a terminal with pytest. Optional accelerators (Open3D and the
like) may be used where present, always with a numpy fallback.
"""
