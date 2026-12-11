// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// An on/off switch with its label on the left (switches, not checkboxes, as
// in ShowRoom). "toggled(on)" carries the new state.
import QtQuick

Item {
    id: control
    property var th
    property string text
    property bool checked: false
    signal toggled(bool on)

    width: parent ? parent.width : implicitWidth
    implicitHeight: Math.max(th.px(32), label.implicitHeight)
    activeFocusOnTab: true
    Keys.onSpacePressed: toggled(!checked)

    Text {
        id: label
        anchors.left: parent.left
        anchors.right: track.left
        anchors.rightMargin: th.px(12)
        anchors.verticalCenter: parent.verticalCenter
        text: control.text
        color: th.text
        font.family: th.family
        font.pixelSize: th.font
        wrapMode: Text.WordWrap
    }
    Rectangle {
        id: track
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: th.px(42); height: th.px(24)
        radius: height / 2
        color: control.checked ? th.accent : th.line
        border.width: control.activeFocus ? 2 : 0
        border.color: Qt.lighter(th.accent, 1.3)
        Behavior on color { ColorAnimation { duration: th.animMs } }
        Rectangle {
            width: parent.height - th.px(6); height: width
            radius: width / 2
            y: th.px(3)
            x: control.checked ? parent.width - width - th.px(3) : th.px(3)
            color: control.checked ? th.accentText : th.text
            Behavior on x { NumberAnimation { duration: th.animMs } }
        }
    }
    MouseArea {
        anchors.fill: parent
        onClicked: control.toggled(!control.checked)
    }
}
