# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The registry's bookkeeping, with a stand-in for FreeCAD."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from scanlab.lifecycle import Registry


class FakeApp:
    def __init__(self) -> None:
        self.observers: list[Any] = []

    def addDocumentObserver(self, observer: Any) -> None:  # noqa: N802
        self.observers.append(observer)


@pytest.fixture
def setup() -> tuple[Registry, FakeApp, list[str]]:
    errors: list[str] = []
    app = FakeApp()
    registry = Registry(report=lambda where, e: errors.append(str(e)),
                        app=app)
    return registry, app, errors


def test_release_runs_removers_newest_first(setup: Any) -> None:
    registry, _, _ = setup
    order: list[int] = []
    registry.open("panel")
    registry.add("panel", lambda: order.append(1))
    registry.add("panel", lambda: order.append(2))
    registry.release("panel")
    assert order == [2, 1]
    assert not registry.alive("panel")
    registry.release("panel")  # twice is harmless
    assert order == [2, 1]


def test_a_failing_remover_does_not_stop_the_others(setup: Any) -> None:
    registry, _, errors = setup
    done: list[str] = []
    registry.open("s")
    registry.add("s", lambda: done.append("first"))
    registry.add("s", lambda: 1 / 0)
    registry.release("s")
    assert done == ["first"]
    assert errors == ["division by zero"]


def test_guarded_callback_reports_and_goes_quiet(setup: Any) -> None:
    registry, _, errors = setup
    calls: list[int] = []
    registry.open("s")
    guarded = registry.guard("s", lambda x: calls.append(x) or 1 / x)
    assert guarded(0) is None and errors
    registry.release("s")
    guarded(5)
    assert calls == [0]


def test_one_observer_dispatches_to_scopes(setup: Any) -> None:
    registry, app, _ = setup
    seen: list[str] = []
    registry.open("a")
    registry.open("b")
    assert len(app.observers) == 1
    registry.on("a", "slotDeletedObject", lambda o: seen.append("a" + o))
    registry.on("b", "slotDeletedObject", lambda o: seen.append("b" + o))
    app.observers[0].slotDeletedObject("1")
    registry.release("a")
    app.observers[0].slotDeletedObject("2")
    assert seen == ["a1", "b1", "b2"]
    assert not hasattr(app.observers[0], "slotCreatedObject")


def test_closing_a_document_releases_its_scopes(setup: Any) -> None:
    registry, app, _ = setup
    registry.open("panel", "Doc")
    registry.open("other", "Else")
    registry.open("global")
    app.observers[0].slotDeletedDocument(SimpleNamespace(Name="Doc"))
    assert registry.scopes() == ["other", "global"]


def test_a_handler_may_release_its_own_scope(setup: Any) -> None:
    registry, app, _ = setup
    registry.open("panel")
    registry.on("panel", "slotDeletedObject",
                lambda o: registry.release("panel"))
    app.observers[0].slotDeletedObject("x")
    assert registry.scopes() == []


def test_unknown_event_is_refused(setup: Any) -> None:
    registry, _, _ = setup
    registry.open("s")
    with pytest.raises(ValueError):
        registry.on("s", "slotNothing", lambda: None)
