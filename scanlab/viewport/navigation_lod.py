# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Proxies while a 3D view moves, full scans when it stops.

ShowRoom pauses its effects while the camera moves; ScanLab swaps each
heavy scan for its proxy (``core.lod``) the same way:

* a sensor on the camera of every 3D view of the document fires whatever
  moves it: mouse, SpaceMouse, navigation cube, animations;
* the first move shows the proxies; a timer brings the full scans back
  ``ProxyDelayMs`` after the last one. Only a switch flips and nothing is
  rebuilt, so both ways are instant;
* the clipping planes are left out of the comparison: FreeCAD re-fits them
  when what is drawn changes, which is not navigation, and the swap itself
  would otherwise count as a move;
* while another tool has an object in edit (a sketch) no proxy is shown:
  that tool is adding and removing its own nodes in the view.

A document without heavy scans holds no sensor and no timer.
"""

from __future__ import annotations

from typing import Any, Protocol

from scanlab import lifecycle, prefs

#: How often new 3D views and replaced cameras are looked for.
WATCH_INTERVAL_MS = 1000


class Target(Protocol):
    """What a scan's view provider offers to the navigation switch."""

    def set_navigating(self, moving: bool) -> None:
        """Show the proxy (True) or the full scan (False)."""


def _pose(camera: Any) -> tuple[float, ...]:
    """What navigation changes in a camera."""
    pose = list(camera.position.getValue().getValue())
    pose += list(camera.orientation.getValue().getValue())
    for name in ("height", "heightAngle"):
        if hasattr(camera, name):
            pose.append(getattr(camera, name).getValue())
    return tuple(pose)


class _DocumentWatch:
    """Camera sensors and the settle timer of one document."""

    def __init__(self, document: str) -> None:
        self.document = document
        self.scope = f"lod:{document}"
        self.targets: list[Target] = []
        self.poses: dict[int, tuple[float, ...]] = {}
        self.moving = False
        registry = lifecycle.registry()
        registry.open(self.scope, document)
        self.settle = registry.timer(
            self.scope, int(prefs.get("ProxyDelayMs")), self._stopped,
            single_shot=True,
        )
        registry.timer(self.scope, WATCH_INTERVAL_MS, self._watch).start()
        self._watch()

    def close(self) -> None:
        lifecycle.registry().release(self.scope)

    def _watch(self) -> None:
        import FreeCADGui
        from pivy import coin  # noqa: F401 - getCameraNode needs it loaded

        gui_document = FreeCADGui.getDocument(self.document)
        for view in gui_document.mdiViewsOfType("Gui::View3DInventor"):
            camera = view.getCameraNode()
            if camera is None:
                continue
            address = int(camera.this)
            if address in self.poses:
                continue
            self.poses[address] = _pose(camera)
            lifecycle.registry().node_sensor(
                self.scope, camera,
                lambda c=camera, a=address: self._camera_changed(c, a),
            )

    def _camera_changed(self, camera: Any, address: int) -> None:
        pose = _pose(camera)
        if pose == self.poses.get(address):
            return
        self.poses[address] = pose
        if lifecycle.editing_other():
            return
        if not self.moving:
            self.moving = True
            for target in list(self.targets):
                target.set_navigating(True)
        self.settle.start()

    def _stopped(self) -> None:
        self.moving = False
        for target in list(self.targets):
            target.set_navigating(False)


_watches: dict[str, _DocumentWatch] = {}


def register(document: str, target: Target) -> None:
    """Let ``target`` follow the navigation of ``document``'s views."""
    watch = _watches.get(document)
    if watch is None or not lifecycle.registry().alive(watch.scope):
        watch = _watches[document] = _DocumentWatch(document)
    if target not in watch.targets:
        watch.targets.append(target)


def unregister(document: str, target: Target) -> None:
    """Stop following; the last target out removes the sensors."""
    watch = _watches.get(document)
    if watch is None:
        return
    if target in watch.targets:
        watch.targets.remove(target)
    if not watch.targets:
        watch.close()
        del _watches[document]
