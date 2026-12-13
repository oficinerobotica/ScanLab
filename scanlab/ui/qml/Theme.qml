// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Theme of the ScanLab panels: the colours of the running FreeCAD theme
// (read by bridge.make_theme, as in ShowRoom) and the sizes, with 15 px text.
// Use:  Theme { id: th; source: bridge.theme }  and pass "th" to components.
import QtQuick

QtObject {
    property var source: ({})

    readonly property real s: source.s || 1
    readonly property int font: source.font || 15
    readonly property int fontSmall: Math.round(font * 13 / 15)
    readonly property int fontTitle: Math.round(font * 19 / 15)
    readonly property string family: source.family || "sans-serif"
    readonly property string mono: "monospace"

    readonly property color window: source.window || "#2b2b2b"
    readonly property color card: source.card || "#222428"
    readonly property color field: source.field || "#1b1c1f"
    readonly property color line: source.line || "#3a3d44"
    readonly property color text: source.text || "#e8e9ec"
    readonly property color muted: source.muted || "#a3a7b0"
    readonly property color accent: source.accent || "#39c5bb"
    readonly property color accentText: source.accentText || "#10201f"
    readonly property color ok: source.ok || "#4cc38a"
    readonly property color warn: source.warn || "#e6b043"
    readonly property color bad: source.bad || "#f0736b"
    // Section style, as in ShowRoom: Flat, Inset, Outset or Outline.
    readonly property string sectionStyle: source.sectionStyle || "Flat"
    readonly property color bevelLight: source.bevelLight || "#4f5156"
    readonly property color bevelDark: source.bevelDark || "#161616"

    readonly property int radius: px(14)
    readonly property int radiusSmall: px(10)
    readonly property int pad: px(18)
    readonly property int gap: px(14)
    readonly property int controlHeight: px(40)
    readonly property int buttonHeight: px(44)
    readonly property int animMs: 120

    function px(value) { return Math.round(value * s) }

    // A number as the user's locale writes it ("0,03" in Italian).
    function num(value, decimals) {
        return Number(value).toLocaleString(Qt.locale(), "f", decimals)
    }
}
