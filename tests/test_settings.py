# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""The settings window's logic, without Qt: drafts, Apply, resets."""

from __future__ import annotations

from typing import Any

import pytest

from scanlab import prefs
from scanlab.ui.settings_window import SettingsController


@pytest.fixture
def stored() -> dict[str, Any]:
    return dict(prefs.DEFAULTS)


def controller(stored: dict[str, Any]) -> SettingsController:
    return SettingsController(read=stored.__getitem__,
                              write=stored.__setitem__)


def test_nothing_saved_before_apply(stored: dict[str, Any]) -> None:
    c = controller(stored)
    c.set("FitTolerance", 0.05)
    c.trigger("choose:FitKind:3")
    assert c.pending() == 2
    assert stored["FitTolerance"] == prefs.DEFAULTS["FitTolerance"]
    c.trigger("apply")
    assert stored["FitTolerance"] == 0.05 and stored["FitKind"] == "Cone"
    assert c.pending() == 0


def test_values_are_kept_in_range_and_type(stored: dict[str, Any]) -> None:
    c = controller(stored)
    c.set("ProxyDelayMs", 1e9)
    c.set("FitTolerance", -1)
    c.set("FitRound", 0)
    assert c.values["ProxyDelayMs"] == 5000
    assert isinstance(c.values["ProxyDelayMs"], int)
    assert c.values["FitTolerance"] == 0.005
    assert c.values["FitRound"] is False


def test_badges_count_changes_from_defaults(stored: dict[str, Any]) -> None:
    c = controller(stored)
    c.set("FitRound", False)
    fit = next(s for s in c.state()["sections"] if s["key"] == "fit")
    assert fit["changed"] == 1
    c.set("section", "fit")
    c.trigger("reset_section")
    assert c.pending() == 0


def test_search_shows_matching_settings_only(stored: dict[str, Any]) -> None:
    c = controller(stored)
    c.set("query", "ransac")
    state = c.state()
    shown = [s for s in state["sections"] if s["shown"]]
    assert state["searching"]
    assert [s["key"] for s in shown] == ["fit"]
    assert [p["name"] for p in shown[0]["params"]] == ["FitTolerance"]


def test_reset_all_and_one(stored: dict[str, Any]) -> None:
    stored["FontScale"] = 1.3
    stored["ProxyDelayMs"] = 900
    c = controller(stored)
    c.trigger("reset:FontScale")
    assert c.values["FontScale"] == 1.0 and c.values["ProxyDelayMs"] == 900
    c.trigger("reset_all")
    assert c.pending() == 2
    c.trigger("apply")
    assert stored == prefs.DEFAULTS


def test_every_setting_is_shown_with_a_default() -> None:
    c = controller(dict(prefs.DEFAULTS))
    hidden = {"LastDirectory"}
    assert set(c.params) == set(prefs.DEFAULTS) - hidden
    for section in c.state()["sections"]:
        for p in section["params"]:
            if p["kind"] == "choice":
                assert p["index"] >= 0, p["name"]


def test_sponsor_mark_only_when_the_file_is_there(
        tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from scanlab.ui import settings_window

    assert len(settings_window.sponsor_mark()["paths"]) == 3
    assert controller(dict(prefs.DEFAULTS)).state()["sponsorMark"]
    monkeypatch.setattr(settings_window, "SPONSOR_FOLDER", tmp_path)
    assert settings_window.sponsor_mark() == {}
    (tmp_path / "revopoint-mark.svg").write_text(
        '<svg viewBox="0 0 10 20"><path fill="#000" d="M0 0h10v20z"/></svg>')
    mark = settings_window.sponsor_mark()
    assert mark["paths"] == ["M0 0h10v20z"]
    assert (mark["width"], mark["height"]) == (10, 20)


def test_style_settings_match_showroom(stored: dict[str, Any]) -> None:
    c = controller(stored)
    c.set("section", "panels")
    page = next(s for s in c.state()["sections"] if s["key"] == "panels")
    rows = {p["name"]: p for p in page["params"]}
    assert list(rows) == ["FontScale", "SectionStyle"]
    assert rows["FontScale"]["slider"] == [0.8, 1.4, 0.05]
    assert rows["SectionStyle"]["index"] == 0
    c.set("FontScale", 9)
    c.trigger("choose:SectionStyle:3")
    c.trigger("apply")
    assert stored["FontScale"] == 2.0 and stored["SectionStyle"] == "Outline"
