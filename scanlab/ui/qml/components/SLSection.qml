// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2025-2026 OficineRobotica
// A card that groups controls, drawn in the Section style chosen in the
// settings, as ShowRoom's sections (dtpanels/qml/Section.qml there):
// Flat, a plain card; Inset, pressed into the panel; Outset, raised;
// Outline, a frame around it. "fill" is the card's colour.
import QtQuick

Rectangle {
    id: section
    property var th
    property color fill: th.card
    readonly property string look: th.sectionStyle
    readonly property bool bevel: look === "Inset" || look === "Outset"
    readonly property int bevelWidth: Math.max(2, th.px(2))
    // Inset is dark on top and left, light on bottom and right; Outset the opposite
    readonly property color topLeft: look === "Inset" ? th.bevelDark : th.bevelLight
    readonly property color bottomRight: look === "Inset" ? th.bevelLight : th.bevelDark

    radius: th.radiusSmall
    color: look === "Outline" ? "transparent" : fill
    border.width: look === "Outline" ? 1 : 0
    border.color: th.line

    // A rounded frame: the top-left half in one colour, the bottom-right
    // half in the other, split along the diagonal through the top-right
    // and bottom-left corners.
    Canvas {
        visible: section.bevel
        anchors.fill: parent
        z: 1
        property color first: section.topLeft
        property color second: section.bottomRight
        onFirstChanged: requestPaint()
        onSecondChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const g = getContext("2d"), b = section.bevelWidth
            const w = width, h = height, r = section.radius
            g.reset()
            if (w <= 0 || h <= 0)
                return
            function frame(color) {
                const i = b / 2, rr = Math.max(0, r - i)
                g.strokeStyle = color
                g.lineWidth = b
                g.beginPath()
                g.moveTo(i + rr, i)
                g.lineTo(w - i - rr, i); g.arcTo(w - i, i, w - i, i + rr, rr)
                g.lineTo(w - i, h - i - rr); g.arcTo(w - i, h - i, w - i - rr, h - i, rr)
                g.lineTo(i + rr, h - i); g.arcTo(i, h - i, i, h - i - rr, rr)
                g.lineTo(i, i + rr); g.arcTo(i, i, i + rr, i, rr)
                g.closePath()
                g.stroke()
            }
            g.save()
            g.beginPath(); g.moveTo(0, 0); g.lineTo(w, 0); g.lineTo(w - r, r)
            g.lineTo(r, h - r); g.lineTo(0, h); g.closePath()
            g.clip(); frame(section.topLeft); g.restore()
            g.save()
            g.beginPath(); g.moveTo(w, 0); g.lineTo(w, h); g.lineTo(0, h)
            g.lineTo(r, h - r); g.lineTo(w - r, r); g.closePath()
            g.clip(); frame(section.bottomRight); g.restore()
        }
    }
}
