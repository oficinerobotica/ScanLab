// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// A segmented control for a few choices; "activated(index)" on a click.
// The arrow keys move the choice when it has keyboard focus.
import QtQuick

Rectangle {
    id: control
    property var th
    property var labels: []
    property int current: 0
    signal activated(int index)

    implicitHeight: th.px(38)
    width: parent ? parent.width : implicitWidth
    radius: th.radiusSmall - 2
    color: th.field
    border.width: activeFocus ? 2 : 0
    border.color: th.accent
    activeFocusOnTab: true
    Keys.onLeftPressed: if (current > 0) activated(current - 1)
    Keys.onRightPressed: if (current < labels.length - 1) activated(current + 1)

    Row {
        id: row
        anchors.fill: parent
        anchors.margins: th.px(3)
        spacing: th.px(2)
        Repeater {
            model: control.labels
            Rectangle {
                required property int index
                required property var modelData
                readonly property bool chosen: index === control.current
                width: (row.width - row.spacing * (control.labels.length - 1))
                       / Math.max(control.labels.length, 1)
                height: row.height
                radius: th.px(6)
                color: chosen ? th.accent
                       : area.containsMouse ? th.line : "transparent"
                Behavior on color { ColorAnimation { duration: th.animMs } }
                Text {
                    anchors.centerIn: parent
                    width: parent.width - th.px(6)
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: modelData
                    color: chosen ? th.accentText : th.text
                    font.family: th.family
                    font.pixelSize: th.fontSmall + 1
                    font.weight: chosen ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    id: area
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: control.activated(index)
                }
            }
        }
    }
}
