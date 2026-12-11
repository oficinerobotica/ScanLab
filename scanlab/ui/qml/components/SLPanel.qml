// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// The card every ScanLab panel is drawn in: a header that drags the panel and
// closes it, a body that scrolls when the 3D view is too short, a footer for
// the buttons. Children go in the body; footer items in "footer".
import QtQuick

Rectangle {
    id: panel
    property var th
    property string title
    property string subtitle
    default property alias content: body.data
    property alias footer: footerRow.data
    // Height the panel would like: the host shrinks it to fit the view.
    readonly property real wantedHeight: header.height + body.implicitHeight
                                         + footerBox.height + 4 * th.gap + 2
    signal closeRequested()
    signal dragged(real dx, real dy)

    color: th.card
    radius: th.radius
    border.width: 1
    border.color: th.line

    Item {
        id: header
        x: th.pad; y: th.gap
        width: parent.width - 2 * th.pad
        height: titles.implicitHeight

        MouseArea {
            property point last
            anchors.fill: parent
            cursorShape: Qt.SizeAllCursor
            onPressed: (mouse) => last = mapToGlobal(mouse.x, mouse.y)
            onPositionChanged: (mouse) => {
                const here = mapToGlobal(mouse.x, mouse.y)
                panel.dragged(here.x - last.x, here.y - last.y)
                last = here
            }
        }
        Column {
            id: titles
            width: parent.width - close.width - th.gap
            spacing: th.px(2)
            Text {
                width: parent.width
                text: panel.title
                color: th.text
                font.family: th.family
                font.pixelSize: th.fontTitle
                font.weight: Font.Medium
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                visible: text.length > 0
                text: panel.subtitle
                color: th.muted
                font.family: th.family
                font.pixelSize: th.fontSmall
                elide: Text.ElideMiddle
            }
        }
        Rectangle {
            id: close
            anchors.right: parent.right
            width: th.px(30); height: width
            radius: width / 2
            color: closeArea.pressed ? th.line
                   : closeArea.containsMouse ? th.field : "transparent"
            border.width: activeFocus ? 2 : 0
            border.color: th.accent
            activeFocusOnTab: true
            Keys.onSpacePressed: panel.closeRequested()
            Text {
                anchors.centerIn: parent
                text: "×"
                color: th.muted
                font.pixelSize: th.fontTitle
            }
            MouseArea {
                id: closeArea
                anchors.fill: parent
                hoverEnabled: true
                onClicked: panel.closeRequested()
            }
        }
    }

    Flickable {
        id: flick
        x: th.pad
        y: header.y + header.height + th.gap
        width: parent.width - 2 * th.pad
        height: parent.height - y - footerBox.height - 2 * th.gap
        contentHeight: body.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: body
            width: flick.width
            spacing: th.gap
        }
    }

    Item {
        id: footerBox
        anchors.bottom: parent.bottom
        anchors.bottomMargin: th.gap
        x: th.pad
        width: parent.width - 2 * th.pad
        height: th.buttonHeight
        Row {
            id: footerRow
            anchors.fill: parent
            spacing: th.px(10)
        }
    }
}
