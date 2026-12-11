# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Coin nodes and interaction in the 3D view.

* ``scan_nodes``: the nodes that draw a scan (shaded mesh, points);
* ``navigation_lod``: the proxy while the view moves;
* ``brush``: painting regions on a scan.

Nodes are added beside FreeCAD's, inside ScanLab's own view providers;
nothing here traverses or reshapes FreeCAD's nodes.
"""
