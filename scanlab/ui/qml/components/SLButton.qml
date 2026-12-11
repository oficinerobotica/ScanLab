// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// A push button: "primary" (filled with the accent), plain (outlined) or
// "quiet" (outlined in a lighter line, for secondary actions).
import QtQuick

Rectangle {
    id: button
    property var th
    property string text
    property bool primary: false
    property bool quiet: false
    signal clicked()

    implicitWidth: label.implicitWidth + th.px(32)
    implicitHeight: quiet ? th.controlHeight : th.buttonHeight
    radius: th.radiusSmall
    opacity: enabled ? 1 : 0.45
    color: primary ? (area.pressed ? Qt.darker(th.accent, 1.15)
                      : area.containsMouse ? Qt.lighter(th.accent, 1.08)
                      : th.accent)
                   : (area.pressed ? th.line
                      : area.containsMouse ? th.field : th.card)
    border.width: activeFocus ? 2 : (primary ? 0 : 1)
    border.color: activeFocus ? th.accent : (quiet ? th.line : th.muted)
    activeFocusOnTab: enabled
    Keys.onSpacePressed: if (enabled) clicked()
    Keys.onReturnPressed: if (enabled) clicked()

    Text {
        id: label
        anchors.centerIn: parent
        width: Math.min(implicitWidth, button.width - th.px(12))
        text: button.text
        color: button.primary ? th.accentText : th.text
        font.family: th.family
        font.pixelSize: button.quiet ? th.fontSmall + 1 : th.font
        font.weight: button.primary ? Font.DemiBold : Font.Normal
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignHCenter
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: button.enabled
        onClicked: button.clicked()
    }
}
