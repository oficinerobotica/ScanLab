// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// One step of the 3-2-1 alignment, as in the mockup: a badge (tick when
// fitted, number otherwise), the title and one line of detail. The active
// step is outlined; a click makes a step active ("picked()").
// "step" is a map from AlignController._step.
import QtQuick

Rectangle {
    id: card
    property var th
    property var step: ({})
    property bool active: false
    signal picked()

    readonly property string status: step.status || "todo"
    readonly property bool done: status === "done"

    width: parent ? parent.width : implicitWidth
    implicitHeight: row.implicitHeight + 2 * th.px(12)
    radius: th.radiusSmall
    color: area.containsMouse && !active ? Qt.lighter(th.field, 1.15) : th.field
    border.width: active || activeFocus ? 2 : 0
    border.color: th.accent
    opacity: status === "off" && !active ? 0.6 : 1
    activeFocusOnTab: true
    Keys.onSpacePressed: picked()

    Row {
        id: row
        x: th.px(12)
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - 2 * th.px(12)
        spacing: th.px(12)

        Rectangle {
            id: badge
            anchors.verticalCenter: parent.verticalCenter
            width: th.px(26); height: width
            radius: width / 2
            color: card.done ? th.accent : "transparent"
            border.width: card.done ? 0 : 2
            border.color: card.status === "error" ? th.bad
                          : card.active ? th.accent : th.line
            Text {
                anchors.centerIn: parent
                text: card.done ? "✓" : card.status === "error" ? "!"
                      : String(card.step.number || "")
                color: card.done ? th.accentText
                       : card.status === "error" ? th.bad
                       : card.active ? th.accent : th.muted
                font.family: th.family
                font.pixelSize: th.fontSmall
                font.weight: Font.DemiBold
            }
        }
        Column {
            width: row.width - badge.width - row.spacing
            spacing: th.px(2)
            Text {
                width: parent.width
                text: card.step.title || ""
                color: th.text
                font.family: th.family
                font.pixelSize: th.font
                font.weight: Font.Medium
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                text: card.detail()
                color: card.active && !card.done ? th.accent : th.muted
                font.family: th.family
                font.pixelSize: th.fontSmall
                elide: Text.ElideRight
            }
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        onClicked: card.picked()
    }

    function detail() {
        const points = qsTranslate("ScanLab", "%1 points").arg(th.num(step.count || 0, 0))
        if (done && step.figure >= 0)
            return qsTranslate("ScanLab", "%1 · %2 %3 mm")
                .arg(points).arg(step.figureLabel).arg(th.num(step.figure, 3))
        if (status === "error")
            return qsTranslate("ScanLab", "%1 · no fit, paint more").arg(points)
        return step.hint || ""
    }
}
