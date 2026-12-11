// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// A read-only "label ... value" line; the value in a monospaced font.
import QtQuick

Item {
    id: row
    property var th
    property string label
    property string value

    width: parent ? parent.width : implicitWidth
    implicitHeight: Math.max(name.implicitHeight, shown.implicitHeight)

    Text {
        id: name
        anchors.left: parent.left
        text: row.label
        color: th.muted
        font.family: th.family
        font.pixelSize: th.fontSmall + 1
    }
    Text {
        id: shown
        anchors.right: parent.right
        width: Math.min(implicitWidth, row.width - name.implicitWidth - th.px(12))
        horizontalAlignment: Text.AlignRight
        elide: Text.ElideLeft
        text: row.value
        color: th.text
        font.family: th.mono
        font.pixelSize: th.fontSmall + 1
    }
}
