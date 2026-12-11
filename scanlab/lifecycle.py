# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The one registry of every observer, callback, sensor and timer.

In ShowRoom a callback that outlived what it worked on took FreeCAD down
(the shadow catcher, a sketch being created, a panel still open). ScanLab
gives every such hook one owner and one way out:

* Each hook is registered under a *scope*, a name its owner picks
  ("panel", "lod:Unnamed"). ``release(scope)`` removes everything in it,
  newest first. A scope opened for a document is released when the
  document closes, before FreeCAD deletes its objects' views.
* Every callback runs through ``guard``: once its scope is released it does
  nothing, and an exception is reported in the Report view instead of
  reaching Qt or Coin (an exception escaping a Qt slot can end FreeCAD).
* ScanLab installs a single App document observer and hands its events to
  the handlers scopes register with ``on``. There is no Gui document
  observer: in ShowRoom it broke Python view providers and crashed
  FreeCAD while files opened.
* ``editing_other()`` tells whether another tool has an object in edit (a
  sketch, a Part Design feature): interactive hooks step aside meanwhile,
  since that tool adds and removes nodes in the 3D view.

The registry itself imports neither FreeCAD nor Qt: the methods that bind
to them import what they need, so its bookkeeping is tested with pytest.
"""

from __future__ import annotations

import os
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from typing import Any

Remover = Callable[[], None]
Handler = Callable[..., Any]

#: App document observer slots ScanLab listens to.
EVENTS = (
    "slotChangedObject",
    "slotDeletedObject",
    "slotRecomputedDocument",
    "slotUndoDocument",
    "slotRedoDocument",
    "slotDeletedDocument",
)


def report_error(where: str, error: BaseException) -> None:
    """Print an error in FreeCAD's Report view (stderr without FreeCAD).

    The traceback goes to the log; with the environment variable
    SCANLAB_DEBUG set it is printed in the Report view too.
    """
    detail = "".join(traceback.format_exception(error))
    try:
        import FreeCAD

        FreeCAD.Console.PrintError(f"ScanLab: {where}: {error}\n")
        FreeCAD.Console.PrintLog(detail)
        if os.environ.get("SCANLAB_DEBUG"):
            FreeCAD.Console.PrintError(detail)
    except ImportError:
        import sys

        sys.stderr.write(f"ScanLab: {where}: {detail}")


@dataclass
class _Scope:
    document: str | None
    removers: list[Remover] = field(default_factory=list)


class Registry:
    """Scopes of hooks, each removed as one (see the module docstring)."""

    def __init__(
        self,
        report: Callable[[str, BaseException], None] = report_error,
        app: Any = None,
    ) -> None:
        self._scopes: dict[str, _Scope] = {}
        self._handlers: dict[str, list[tuple[str, Handler]]] = {}
        self._report = report
        self._app = app
        self._observer: _AppObserver | None = None

    # ------------------------------------------------------------ scopes
    def open(self, scope: str, document: str | None = None) -> str:
        """Start ``scope`` afresh, releasing what it held.

        A scope bound to a ``document`` is released when it closes.
        """
        self.release(scope)
        self._scopes[scope] = _Scope(document)
        self._install_observer()
        return scope

    def alive(self, scope: str) -> bool:
        """True while ``scope`` is open."""
        return scope in self._scopes

    def scopes(self) -> list[str]:
        """Names of the open scopes."""
        return list(self._scopes)

    def add(self, scope: str, remover: Remover) -> None:
        """Run ``remover`` when ``scope`` is released."""
        if scope not in self._scopes:
            raise KeyError(f"scope {scope!r} is not open")
        self._scopes[scope].removers.append(remover)

    def release(self, scope: str) -> None:
        """Remove every hook of ``scope``, newest first."""
        held = self._scopes.pop(scope, None)
        if held is None:
            return
        for remover in reversed(held.removers):
            try:
                remover()
            except Exception as error:  # noqa: BLE001 - keep removing
                self._report(f"releasing {scope}", error)

    def release_document(self, document: str) -> None:
        """Release every scope bound to ``document``."""
        for name, held in list(self._scopes.items()):
            if held.document == document:
                self.release(name)

    def release_all(self) -> None:
        """Release every scope (FreeCAD is closing, or ScanLab reloads)."""
        for name in list(self._scopes):
            self.release(name)

    def guard(self, scope: str, function: Handler) -> Handler:
        """``function`` made safe to hand to FreeCAD, Qt or Coin."""

        def guarded(*args: Any) -> Any:
            if scope not in self._scopes:
                return None
            try:
                return function(*args)
            except Exception as error:  # noqa: BLE001 - see docstring
                self._report(scope, error)
                return None

        return guarded

    # --------------------------------------------------- document events
    def on(self, scope: str, event: str, handler: Handler) -> None:
        """Call ``handler`` on the App document observer's ``event``."""
        if event not in EVENTS:
            raise ValueError(f"unknown document event: {event}")
        entry = (scope, handler)
        handlers = self._handlers.setdefault(event, [])
        handlers.append(entry)
        self.add(scope, lambda: handlers.remove(entry))

    def dispatch(self, event: str, *args: Any) -> None:
        """Hand a document event to its handlers (the observer calls it)."""
        for scope, handler in list(self._handlers.get(event, ())):
            self.guard(scope, handler)(*args)
        if event == "slotDeletedDocument" and args:
            self.release_document(getattr(args[0], "Name", ""))

    def _install_observer(self) -> None:
        if self._observer is not None:
            return
        app = self._app
        if app is None:
            try:
                import FreeCAD
            except ImportError:
                return
            app = FreeCAD
        self._observer = _AppObserver(self)
        app.addDocumentObserver(self._observer)

    # ------------------------------------------------ Qt, Coin, 3D views
    def timer(
        self,
        scope: str,
        interval_ms: int,
        function: Handler,
        single_shot: bool = False,
    ) -> Any:
        """A QTimer owned by the main window, stopped with ``scope``."""
        import FreeCADGui
        from PySide import QtCore

        timer = QtCore.QTimer(FreeCADGui.getMainWindow())
        timer.setInterval(interval_ms)
        timer.setSingleShot(single_shot)
        timer.timeout.connect(self.guard(scope, function))

        def remove() -> None:
            timer.stop()
            timer.deleteLater()

        self.add(scope, remove)
        return timer

    def later(self, scope: str, function: Handler, delay_ms: int = 0) -> None:
        """Run ``function`` on a later turn of the event loop.

        Nothing happens if ``scope`` was released meanwhile.
        """
        timer = self.timer(scope, delay_ms, function, single_shot=True)
        timer.start()

    def node_sensor(self, scope: str, node: Any, function: Handler) -> Any:
        """A Coin sensor calling ``function()`` when ``node`` changes."""
        from pivy import coin

        guarded = self.guard(scope, function)
        sensor = coin.SoNodeSensor(lambda _data, _sensor: guarded(), None)
        sensor.attach(node)
        self.add(scope, sensor.detach)
        return sensor

    def view_callback(
        self, scope: str, view: Any, event_class: Any, function: Handler
    ) -> None:
        """Call ``function(event_callback)`` for Coin events in a 3D view.

        ``event_class`` is a Coin event class (``coin.SoLocation2Event``).
        """
        event_type = event_class.getClassTypeId()
        guarded = self.guard(scope, function)
        view.addEventCallbackPivy(event_type, guarded)

        def remove() -> None:
            try:
                view.removeEventCallbackPivy(event_type, guarded)
            except (RuntimeError, AttributeError):
                pass  # the view was closed first: its callbacks went too

        self.add(scope, remove)

    def event_filter(
        self, scope: str, widget: Any, handler: Callable[[Any], bool]
    ) -> None:
        """Let ``handler(event)`` see ``widget``'s Qt events first.

        An event for which the handler returns True never reaches the widget.
        """
        guarded = self.guard(scope, handler)
        watcher = _filter_class()(guarded, widget)
        widget.installEventFilter(watcher)

        def remove() -> None:
            try:
                widget.removeEventFilter(watcher)
                watcher.deleteLater()
            except RuntimeError:
                pass  # deleted with its widget already

        self.add(scope, remove)


@cache
def _filter_class() -> type:
    """A QObject that hands events to a function (Qt loaded on first use)."""
    from PySide import QtCore

    class Filter(QtCore.QObject):  # type: ignore[misc]
        def __init__(self, handler: Handler, parent: Any) -> None:
            super().__init__(parent)
            self.handler = handler

        def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802
            del watched
            return bool(self.handler(event))

    return Filter


class _AppObserver:
    """The single App document observer: forwards to ``Registry.dispatch``."""

    def __init__(self, registry: Registry) -> None:
        self._registry = registry

    def __getattr__(self, name: str) -> Handler:
        if name not in EVENTS:
            raise AttributeError(name)
        return lambda *args: self._registry.dispatch(name, *args)


def is_scanlab(obj: Any) -> bool:
    """True for a document object made by ScanLab."""
    proxy = getattr(obj, "Proxy", None)
    return type(proxy).__module__.startswith("scanlab.")


def editing_other() -> bool:
    """True while an object that isn't ScanLab's is in edit mode."""
    try:
        import FreeCADGui

        document = FreeCADGui.ActiveDocument
        in_edit = document.getInEdit() if document else None
    except Exception:  # noqa: BLE001 - no GUI: nothing is in edit
        return False
    return in_edit is not None and not is_scanlab(in_edit.Object)


_registry = Registry()


def registry() -> Registry:
    """ScanLab's registry."""
    return _registry
