// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// The page every ScanLab panel is drawn in, inside FreeCAD's task panel.
// The task box gives the title and the OK / Cancel buttons; the page shows
// a subtitle (what is being edited) and its controls. The task panel
// scrolls, so the page is as tall as its content: the host reads
// wantedHeight.
import QtQuick

Rectangle {
    id: panel
    property var th
    property string subtitle
    default property alias content: body.data
    // Height of the content: the host gives the widget this height.
    readonly property real wantedHeight: body.y + body.implicitHeight + th.gap

    color: th.window

    Text {
        id: sub
        x: th.px(4); y: th.gap
        width: parent.width - 2 * x
        visible: text.length > 0
        height: visible ? implicitHeight : 0
        text: panel.subtitle
        color: th.muted
        font.family: th.family
        font.pixelSize: th.fontSmall
        elide: Text.ElideMiddle
    }

    Column {
        id: body
        x: th.px(4)
        y: sub.y + sub.height + (sub.visible ? th.gap : 0)
        width: parent.width - 2 * x
        spacing: th.gap
    }
}
