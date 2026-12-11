# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Coin nodes that draw one version (full or proxy) of a scan.

A mesh is an ``SoIndexedFaceSet`` with per-vertex normals computed once
in numpy (Coin would otherwise compute them itself, slowly, on the first
frame). A point cloud is an ``SoPointSet`` drawn unlit. The same
coordinates feed the shaded and the points display mode.

pivy copies numpy arrays straight into Coin fields; ``setValues`` never
shortens a field, so the length is set explicitly after it.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from scanlab.core.geometry import vertex_normals
from scanlab.core.scandata import ScanData


def _fill(field: Any, values: np.ndarray) -> None:
    field.setValues(0, len(values), values)
    field.setNum(len(values))


class ScanNodes:
    """Shaded and points groups for one ScanData, refilled with ``show``."""

    def __init__(self) -> None:
        from pivy import coin

        self.coords = coin.SoCoordinate3()
        self.normals = coin.SoNormal()
        self.colors = coin.SoMaterial()
        self.color_switch = coin.SoSwitch()  # per-vertex colours on/off
        binding = coin.SoMaterialBinding()
        binding.value = coin.SoMaterialBinding.PER_VERTEX_INDEXED
        self.color_switch.addChild(self.colors)
        self.color_switch.addChild(binding)
        self.color_switch.whichChild = coin.SO_SWITCH_NONE

        self.faces = coin.SoIndexedFaceSet()
        self.points = coin.SoPointSet()
        normal_binding = coin.SoNormalBinding()
        normal_binding.value = coin.SoNormalBinding.PER_VERTEX_INDEXED
        unlit = coin.SoLightModel()
        unlit.model = coin.SoLightModel.BASE_COLOR

        self.mesh_switch = coin.SoSwitch()  # faces for a mesh, else points
        mesh = coin.SoGroup()
        for node in (self.normals, normal_binding, self.faces):
            mesh.addChild(node)
        cloud = coin.SoGroup()
        cloud.addChild(unlit)
        cloud.addChild(self.points)
        self.mesh_switch.addChild(mesh)
        self.mesh_switch.addChild(cloud)

        self.shaded = coin.SoSeparator()
        for node in (self.color_switch, self.coords, self.mesh_switch):
            self.shaded.addChild(node)
        self.point_view = coin.SoSeparator()
        point_colors = coin.SoSwitch()
        point_colors.addChild(self.colors)
        point_binding = coin.SoMaterialBinding()
        point_binding.value = coin.SoMaterialBinding.PER_VERTEX
        point_colors.addChild(point_binding)
        self.point_color_switch = point_colors
        for node in (unlit, point_colors, self.coords, self.points):
            self.point_view.addChild(node)

    def show(self, scan: ScanData | None, use_colors: bool) -> None:
        """Draw ``scan`` (nothing when None)."""
        if scan is None or scan.point_count == 0:
            self.coords.point.setNum(0)
            self.faces.coordIndex.setNum(0)
            self.points.numPoints = 0
            return
        _fill(self.coords.point, scan.vertices)
        self.points.numPoints = scan.point_count
        if scan.faces is not None:
            index = np.full((scan.triangle_count, 4), -1, dtype=np.int32)
            index[:, :3] = scan.faces
            _fill(self.faces.coordIndex, index.ravel())
            _fill(self.normals.vector,
                  vertex_normals(scan.vertices, scan.faces))
            self.mesh_switch.whichChild = 0
        else:
            self.faces.coordIndex.setNum(0)
            self.mesh_switch.whichChild = 1
        has_colors = use_colors and scan.colors is not None
        if has_colors:
            assert scan.colors is not None
            _fill(self.colors.diffuseColor,
                  scan.colors.astype(np.float32) / np.float32(255.0))
        self.show_colors(has_colors)

    def show_colors(self, on: bool) -> None:
        """Switch the scan's own colours on or off."""
        from pivy import coin

        which = coin.SO_SWITCH_ALL if on else coin.SO_SWITCH_NONE
        if self.color_switch.whichChild.getValue() != which:
            self.color_switch.whichChild = which
            self.point_color_switch.whichChild = which
