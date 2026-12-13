# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Painting regions on a scan with the left mouse button.

While a brush is on, a left press on the scan starts a stroke, dragging
paints, and Shift held at the press makes the stroke erase. A press off
the scan goes to FreeCAD as usual, and the other buttons still navigate.

The brush reads the mouse with a Qt event filter on the 3D view's widget,
ahead of FreeCAD: a stroke's press, moves and release never reach the
navigation style, so it neither selects the scan (FreeCAD selects on the
release) nor starts a rotation or a box selection, whatever navigation
style is in use. Coin event callbacks can't do this: during a left drag
most navigation styles keep the moves for themselves.

Where the cursor touches the scan comes from a Coin ray pick, in the
scan's own coordinates; the vertices within the brush radius are then
found in numpy. Picks are spaced by ``MIN_INTERVAL_S`` so a scan of
millions of triangles keeps up with the mouse. While another tool has an
object in edit (a sketch), the brush lets every event through.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import numpy as np
import numpy.typing as npt

from scanlab import lifecycle

#: Shortest time between two picks while dragging.
MIN_INTERVAL_S = 0.03
#: How close to the cursor, in pixels, a point of a cloud is picked.
PICK_RADIUS_PX = 3

PaintHandler = Callable[[npt.NDArray[np.float64], bool], None]


class Brush:
    """A brush on one scan object, in every 3D view it is attached to."""

    def __init__(
        self,
        scope: str,
        obj: Any,
        on_paint: PaintHandler,
        on_stroke_end: Callable[[], None],
    ) -> None:
        self.scope = scope
        self.obj = obj
        self.on_paint = on_paint
        self.on_stroke_end = on_stroke_end
        self.painting = False
        self.erasing = False
        self._last_pick = 0.0
        self._keep: list[Any] = []

    def attach(self, view: Any) -> None:
        """Paint in ``view`` until the scope is released."""
        # The wrapper of the graphics view must outlive the viewport's:
        # when it goes, PySide marks the viewport's wrapper deleted too.
        graphics = view.graphicsView()
        widget = graphics.viewport()
        self._keep.append(graphics)
        lifecycle.registry().event_filter(
            self.scope, widget, lambda event: self._event(view, widget, event)
        )

    def _event(self, view: Any, widget: Any, event: Any) -> bool:
        """True for the events of a stroke, which FreeCAD must not see."""
        from PySide import QtCore

        kind = event.type()
        left = QtCore.Qt.LeftButton
        if kind == QtCore.QEvent.MouseButtonPress and event.button() == left:
            if lifecycle.editing_other():
                return False
            hit = self._hit(view, widget, event)
            if hit is None:
                return False
            self.painting = True
            self.erasing = bool(
                event.modifiers() & QtCore.Qt.ShiftModifier)
            self.on_paint(hit, self.erasing)
            return True
        if not self.painting:
            return False
        if kind == QtCore.QEvent.MouseMove:
            now = time.monotonic()
            if now - self._last_pick >= MIN_INTERVAL_S:
                self._last_pick = now
                hit = self._hit(view, widget, event)
                if hit is not None:
                    self.on_paint(hit, self.erasing)
            return True
        if kind == QtCore.QEvent.MouseButtonRelease and (
                event.button() == left):
            self.painting = False
            self.on_stroke_end()
            return True
        return kind in (QtCore.QEvent.MouseButtonPress,
                        QtCore.QEvent.MouseButtonDblClick)

    def _hit(self, view: Any, widget: Any,
             event: Any) -> npt.NDArray[np.float64] | None:
        """The point under the cursor on the scan, in its own coordinates."""
        from pivy import coin

        ratio = widget.devicePixelRatioF()
        position = event.position()
        x = int(position.x() * ratio)
        y = int((widget.height() - position.y()) * ratio)  # Coin: y up
        manager = view.getViewer().getSoRenderManager()
        action = coin.SoRayPickAction(manager.getViewportRegion())
        action.setPoint(coin.SbVec2s(x, y))
        action.setRadius(PICK_RADIUS_PX)
        action.apply(manager.getSceneGraph())
        picked = action.getPickedPoint()
        if picked is None:
            return None
        if not picked.getPath().containsNode(self.obj.ViewObject.RootNode):
            return None
        return np.array(picked.getObjectPoint().getValue(), dtype=float)
