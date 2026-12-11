// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Import panel: unit, scale, placement and navigation proxy of a scan.
// Shows bridge.state (ui/import_panel.py, ImportController.state) and calls
// bridge.set / bridge.trigger. Nothing here touches FreeCAD.
import QtQuick
import "components"

Item {
    id: root
    readonly property var st: bridge.state
    // Read by the host once the panel is built (panel_host.open_panel).
    readonly property real wantedHeight: panel.wantedHeight
    Theme { id: theme; source: bridge.theme }

    focus: true
    Keys.onEscapePressed: bridge.trigger("cancel")
    Keys.onReturnPressed: bridge.trigger("apply")

    SLPanel {
        id: panel
        anchors.fill: parent
        th: theme
        title: root.st.title || ""
        subtitle: root.st.subtitle || ""
        onCloseRequested: bridge.trigger("cancel")
        onDragged: (dx, dy) => bridge.dragBy(dx, dy)
        onWantedHeightChanged: bridge.setContentHeight(wantedHeight)
        Component.onCompleted: bridge.setContentHeight(wantedHeight)

        Column {
            width: parent.width
            spacing: theme.px(6)
            SLInfoRow { th: theme; label: qsTranslate("ScanLab", "Format"); value: root.st.format || "" }
            SLInfoRow { th: theme; label: qsTranslate("ScanLab", "Points"); value: theme.num(root.st.points || 0, 0) }
            SLInfoRow {
                th: theme
                visible: root.st.isMesh || false
                label: qsTranslate("ScanLab", "Triangles")
                value: theme.num(root.st.triangles || 0, 0)
            }
        }

        Column {
            width: parent.width
            spacing: theme.px(8)
            Text {
                text: qsTranslate("ScanLab", "Unit of the file")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.font
            }
            SLSegmented {
                th: theme
                labels: root.st.unitLabels || []
                current: root.st.unitIndex || 0
                onActivated: (index) => bridge.set("unitIndex", index)
            }
            Text {
                width: parent.width
                text: root.st.unitNote || ""
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.fontSmall
                wrapMode: Text.WordWrap
            }
        }

        SLNumberField {
            th: theme
            text: qsTranslate("ScanLab", "Scale")
            value: root.st.scale || 1
            decimals: 4
            onCommitted: (value) => bridge.set("scale", value)
        }

        Rectangle {
            width: parent.width
            height: size.implicitHeight + theme.px(24)
            radius: theme.radiusSmall
            color: theme.field
            SLInfoRow {
                id: size
                th: theme
                x: theme.px(12)
                width: parent.width - theme.px(24)
                anchors.verticalCenter: parent.verticalCenter
                label: qsTranslate("ScanLab", "Size")
                value: root.st.size
                       ? qsTranslate("ScanLab", "%1 × %2 × %3 mm")
                             .arg(theme.num(root.st.size[0], 1))
                             .arg(theme.num(root.st.size[1], 1))
                             .arg(theme.num(root.st.size[2], 1))
                       : ""
            }
        }

        SLSwitch {
            th: theme
            visible: root.st.isNew || false
            text: qsTranslate("ScanLab", "Place on the origin")
            checked: root.st.toOrigin || false
            onToggled: (on) => bridge.set("toOrigin", on)
        }

        Rectangle { width: parent.width; height: 1; color: theme.line }

        SLSwitch {
            th: theme
            text: qsTranslate("ScanLab", "Lighter scan while the view moves")
            checked: root.st.proxyOn || false
            onToggled: (on) => bridge.set("proxyOn", on)
        }
        SLSlider {
            th: theme
            visible: root.st.proxyOn || false
            text: root.st.isMesh ? qsTranslate("ScanLab", "Proxy triangles")
                                 : qsTranslate("ScanLab", "Proxy points")
            value: root.st.budget || 300000
            from: root.st.budgetMin || 20000
            to: root.st.budgetMax || 2000000
            decimals: -3
            logarithmic: true
            onCommitted: (value) => bridge.set("budget", Math.round(value))
        }
        Text {
            width: parent.width
            visible: (root.st.proxyOn || false) && !(root.st.needsProxy || false)
            text: qsTranslate("ScanLab", "This scan is light enough: it is always drawn whole.")
            color: theme.muted
            font.family: theme.family
            font.pixelSize: theme.fontSmall
            wrapMode: Text.WordWrap
        }

        Text {
            width: parent.width
            visible: text.length > 0
            text: root.st.error || ""
            color: theme.bad
            font.family: theme.family
            font.pixelSize: theme.fontSmall
            wrapMode: Text.WordWrap
        }

        footer: [
            SLButton {
                th: theme
                width: (panel.width - 2 * theme.pad - theme.px(10)) / 2
                text: qsTranslate("ScanLab", "Cancel")
                onClicked: bridge.trigger("cancel")
            },
            SLButton {
                th: theme
                width: (panel.width - 2 * theme.pad - theme.px(10)) / 2
                primary: true
                text: root.st.applyLabel || ""
                onClicked: bridge.trigger("apply")
            }
        ]
    }
}
