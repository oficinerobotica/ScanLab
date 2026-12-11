// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// A labelled number field. Return or leaving the field commits the value
// ("committed(value)"); Escape puts the last value back. Both "." and ","
// are accepted as the decimal separator.
import QtQuick

Item {
    id: control
    property var th
    property string text
    property real value: 0
    property int decimals: 3
    property string unit: ""
    signal committed(real value)

    width: parent ? parent.width : implicitWidth
    implicitHeight: th.controlHeight

    function shown() { return th.num(value, decimals) }
    function commit() {
        const parsed = Number(input.text.replace(/\s/g, "").replace(",", "."))
        if (isFinite(parsed) && input.text.length > 0) committed(parsed)
        else input.text = shown()
    }
    onValueChanged: if (!input.activeFocus) input.text = shown()

    Text {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        text: control.text
        color: th.muted
        font.family: th.family
        font.pixelSize: th.font
    }
    Rectangle {
        anchors.right: parent.right
        width: parent.width * 0.55
        height: parent.height
        radius: th.px(8)
        color: th.field
        border.width: input.activeFocus ? 2 : 1
        border.color: input.activeFocus ? th.accent : th.line
        TextInput {
            id: input
            anchors.fill: parent
            anchors.leftMargin: th.px(10)
            anchors.rightMargin: unitLabel.width + th.px(14)
            verticalAlignment: TextInput.AlignVCenter
            text: control.shown()
            color: th.text
            selectionColor: th.accent
            selectedTextColor: th.accentText
            selectByMouse: true
            font.family: th.mono
            font.pixelSize: th.font
            onEditingFinished: control.commit()
            Keys.onEscapePressed: (event) => { text = control.shown(); focus = false; event.accepted = true }
        }
        Text {
            id: unitLabel
            anchors.right: parent.right
            anchors.rightMargin: th.px(10)
            anchors.verticalCenter: parent.verticalCenter
            text: control.unit
            color: th.muted
            font.family: th.family
            font.pixelSize: th.fontSmall
        }
    }
}
