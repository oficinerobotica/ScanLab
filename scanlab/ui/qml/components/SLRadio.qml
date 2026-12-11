// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// One choice of a group of radio buttons; the group sets "checked".
import QtQuick

Item {
    id: control
    property var th
    property string text
    property bool checked: false
    signal picked()

    width: parent ? parent.width : implicitWidth
    implicitHeight: th.px(30)
    activeFocusOnTab: true
    Keys.onSpacePressed: picked()

    Rectangle {
        id: dot
        anchors.verticalCenter: parent.verticalCenter
        width: th.px(20); height: width
        radius: width / 2
        color: "transparent"
        border.width: 2
        border.color: control.checked || control.activeFocus ? th.accent
                                                             : th.muted
        Rectangle {
            anchors.centerIn: parent
            width: parent.width - th.px(10); height: width
            radius: width / 2
            color: th.accent
            opacity: control.checked ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: th.animMs } }
        }
    }
    Text {
        anchors.left: dot.right
        anchors.leftMargin: th.px(10)
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: control.text
        color: th.text
        font.family: th.family
        font.pixelSize: th.font
        elide: Text.ElideRight
    }
    MouseArea {
        anchors.fill: parent
        onClicked: control.picked()
    }
}
