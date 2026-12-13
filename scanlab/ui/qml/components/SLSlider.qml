// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// A labelled slider. Dragging shows the value at once; "committed(value)"
// comes on release (and for each wheel step). "logarithmic" spreads a wide
// range (20 000 to 2 000 000) evenly along the track. "stepSize", when set,
// snaps the value to its multiples and is what the arrow keys move by.
import QtQuick

Column {
    id: control
    property var th
    property string text
    property real value: 0
    property real from: 0
    property real to: 1
    property int decimals: 1
    property string unit: ""
    property bool logarithmic: false
    property real stepSize: 0
    property real live: value
    signal committed(real value)

    onValueChanged: if (!area.pressed) live = value
    width: parent ? parent.width : implicitWidth
    spacing: th.px(8)
    activeFocusOnTab: true
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)

    // 0 to 1 along the track; a value past an end sits at that end
    function toPosition(v) {
        const p = logarithmic
            ? (Math.log(v) - Math.log(from)) / (Math.log(to) - Math.log(from))
            : (v - from) / (to - from)
        return Math.max(0, Math.min(1, p))
    }
    function fromPosition(p) {
        p = Math.max(0, Math.min(1, p))
        const v = logarithmic ? Math.exp(Math.log(from) + p * (Math.log(to) - Math.log(from)))
                              : from + p * (to - from)
        return snap(v)
    }
    function snap(v) {
        if (stepSize > 0)
            v = from + Math.round((v - from) / stepSize) * stepSize
        const k = Math.pow(10, decimals)
        return Math.round(v * k) / k
    }
    function step(direction) {
        live = stepSize > 0
            ? snap(Math.max(from, Math.min(to, live + direction * stepSize)))
            : fromPosition(toPosition(live) + direction / 50)
        committed(live)
    }

    Item {
        width: parent.width
        height: label.implicitHeight
        Text {
            id: label
            text: control.text
            color: th.text
            font.family: th.family
            font.pixelSize: th.font
        }
        Text {
            anchors.right: parent.right
            text: th.num(control.live, Math.max(0, control.decimals))
                  + (control.unit ? " " + control.unit : "")
            color: th.accent
            font.family: th.mono
            font.pixelSize: th.fontSmall + 1
        }
    }
    Item {
        width: parent.width
        height: th.px(20)
        Rectangle {
            id: track
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width
            height: th.px(6)
            radius: height / 2
            color: th.field
            Rectangle {
                width: Math.max(height, parent.width * control.toPosition(control.live))
                height: parent.height
                radius: height / 2
                color: th.accent
            }
        }
        Rectangle {
            width: th.px(18); height: width
            radius: width / 2
            anchors.verticalCenter: parent.verticalCenter
            x: (parent.width - width) * control.toPosition(control.live)
            color: th.text
            border.width: control.activeFocus ? 3 : 0
            border.color: th.accent
        }
        MouseArea {
            id: area
            anchors.fill: parent
            onPressed: (mouse) => control.live = control.fromPosition(mouse.x / width)
            onPositionChanged: (mouse) => control.live = control.fromPosition(mouse.x / width)
            onReleased: control.committed(control.live)
            onWheel: (wheel) => control.step(wheel.angleDelta.y > 0 ? 1 : -1)
        }
    }
}
