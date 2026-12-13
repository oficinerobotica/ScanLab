// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Fit primitive panel: the shape, the brush, the RANSAC tolerance, the
// measured values, rounding and what Apply creates. Shows bridge.state
// (ui/fit_panel.py, FitController.state); nothing here touches FreeCAD.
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
    Keys.onReturnPressed: if (root.st.canApply) bridge.trigger("apply")

    SLPanel {
        id: panel
        width: parent.width
        height: parent.height
        th: theme
        subtitle: root.st.subtitle || ""
        onWantedHeightChanged: bridge.setContentHeight(wantedHeight)
        Component.onCompleted: bridge.setContentHeight(wantedHeight)

        SLSegmented {
            objectName: "kind"
            th: theme
            labels: [qsTranslate("ScanLab", "Plane"), qsTranslate("ScanLab", "Cylinder"),
                     qsTranslate("ScanLab", "Sphere"), qsTranslate("ScanLab", "Cone")]
            current: root.st.kindIndex || 0
            onActivated: (index) => bridge.set("kindIndex", index)
        }

        // Brush.
        Column {
            width: parent.width
            spacing: theme.px(6)
            SLSlider {
                th: theme
                text: qsTranslate("ScanLab", "Brush")
                value: root.st.radius || 1
                from: Math.min(0.1, (root.st.radiusMax || 10) / 100)
                to: root.st.radiusMax || 10
                decimals: 1
                unit: "mm"
                logarithmic: true
                onCommitted: (value) => bridge.set("radius", value)
            }
            Text {
                width: parent.width
                text: qsTranslate("ScanLab", "Left button paints on the scan, with Shift it erases.")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.fontSmall
                wrapMode: Text.WordWrap
            }
        }

        SLSlider {
            th: theme
            text: qsTranslate("ScanLab", "RANSAC tolerance")
            value: root.st.tolerance || 0.1
            from: root.st.toleranceMin || 0.005
            to: root.st.toleranceMax || 2
            decimals: 3
            unit: "mm"
            logarithmic: true
            onCommitted: (value) => bridge.set("tolerance", value)
        }

        // Measured values.
        SLSection {
            th: theme
            fill: theme.field
            width: parent.width
            height: values.implicitHeight + 2 * theme.px(14)
            Column {
                id: values
                x: theme.px(14)
                y: theme.px(14)
                width: parent.width - 2 * theme.px(14)
                spacing: theme.px(8)
                Text {
                    width: parent.width
                    visible: (root.st.rows || []).length === 0
                    text: (root.st.painted || 0) > 0
                          ? qsTranslate("ScanLab", "No fit yet")
                          : qsTranslate("ScanLab", "Paint the region to fit")
                    color: theme.muted
                    font.family: theme.family
                    font.pixelSize: theme.fontSmall + 1
                    wrapMode: Text.WordWrap
                }
                Repeater {
                    model: root.st.rows || []
                    SLInfoRow {
                        required property var modelData
                        th: theme
                        label: modelData.label
                        value: theme.num(modelData.value, modelData.decimals)
                               + (modelData.unit ? " " + modelData.unit : "")
                    }
                }
            }
        }

        Text {
            width: parent.width
            visible: text.length > 0
            text: root.st.problem || root.st.error || ""
            color: theme.bad
            font.family: theme.family
            font.pixelSize: theme.fontSmall
            wrapMode: Text.WordWrap
        }

        SLSwitch {
            th: theme
            text: root.st.roundLabel || qsTranslate("ScanLab", "Round to a standard value")
            checked: root.st.roundValues || false
            onToggled: (on) => bridge.set("roundValues", on)
        }

        Column {
            width: parent.width
            spacing: theme.px(8)
            Text {
                text: qsTranslate("ScanLab", "Create")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.font
            }
            SLSegmented {
                th: theme
                labels: [qsTranslate("ScanLab", "Datum + solid"), qsTranslate("ScanLab", "Datum"),
                         qsTranslate("ScanLab", "Solid")]
                current: root.st.outputIndex || 0
                onActivated: (index) => bridge.set("outputIndex", index)
            }
        }

        SLButton {
            th: theme
            quiet: true
            width: parent.width
            text: qsTranslate("ScanLab", "Clear the region")
            onClicked: bridge.trigger("clear")
        }
    }
}
