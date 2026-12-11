// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Align 3-2-1 panel: three steps painted on the scan, the options of the
// active one, the brush, the result, PCA. Shows bridge.state
// (ui/align_panel.py, AlignController.state); nothing here touches FreeCAD.
import QtQuick
import "components"

Item {
    id: root
    readonly property var st: bridge.state
    // Read by the host once the panel is built (panel_host.open_panel).
    readonly property real wantedHeight: panel.wantedHeight
    readonly property string active: st.active || "primary"
    Theme { id: theme; source: bridge.theme }

    focus: true
    Keys.onEscapePressed: bridge.trigger("cancel")
    Keys.onReturnPressed: if (root.st.canApply) bridge.trigger("apply")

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
            spacing: theme.px(8)
            Repeater {
                model: root.st.steps || []
                SLStepCard {
                    required property var modelData
                    th: theme
                    step: modelData
                    active: root.st.method !== "PCA" && modelData.key === root.active
                    onPicked: bridge.set("active", modelData.key)
                }
            }
        }

        // Options of the active step.
        Column {
            width: parent.width
            spacing: theme.px(8)
            visible: root.st.method !== "PCA"

            Text {
                text: root.active === "primary"
                      ? qsTranslate("ScanLab", "The plane becomes")
                      : qsTranslate("ScanLab", "Fitted shape")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.font
            }
            SLSegmented {
                th: theme
                visible: root.active === "primary"
                labels: root.st.primaryAxisLabels || []
                current: root.st.primaryAxisIndex || 0
                onActivated: (index) => bridge.set("primaryAxisIndex", index)
            }
            SLSegmented {
                th: theme
                visible: root.active === "secondary"
                labels: [qsTranslate("ScanLab", "Plane"), qsTranslate("ScanLab", "Line"),
                         qsTranslate("ScanLab", "None")]
                current: root.st.secondaryKindIndex || 0
                onActivated: (index) => bridge.set("secondaryKindIndex", index)
            }
            SLSegmented {
                th: theme
                visible: root.active === "tertiary"
                labels: [qsTranslate("ScanLab", "Point"), qsTranslate("ScanLab", "Plane"),
                         qsTranslate("ScanLab", "None")]
                current: root.st.tertiaryKindIndex || 0
                onActivated: (index) => bridge.set("tertiaryKindIndex", index)
            }
            Text {
                visible: root.active === "secondary"
                text: qsTranslate("ScanLab", "Its direction becomes")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.font
            }
            SLSegmented {
                th: theme
                visible: root.active === "secondary"
                labels: root.st.secondaryAxisLabels || []
                current: root.st.secondaryAxisIndex || 0
                onActivated: (index) => bridge.set("secondaryAxisIndex", index)
            }
            SLSwitch {
                th: theme
                visible: root.active === "primary"
                text: qsTranslate("ScanLab", "Reverse the normal")
                checked: root.st.flipPrimary || false
                onToggled: (on) => bridge.set("flipPrimary", on)
            }
            SLSwitch {
                th: theme
                visible: root.active === "secondary"
                text: qsTranslate("ScanLab", "Reverse the direction")
                checked: root.st.flipSecondary || false
                onToggled: (on) => bridge.set("flipSecondary", on)
            }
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
            SLButton {
                th: theme
                quiet: true
                width: parent.width
                text: qsTranslate("ScanLab", "Clear this step")
                onClicked: bridge.trigger("clear")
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

        Rectangle { width: parent.width; height: 1; color: theme.line }

        Column {
            width: parent.width
            spacing: theme.px(6)
            Text {
                text: qsTranslate("ScanLab", "Result")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.font
            }
            SLRadio {
                th: theme
                text: qsTranslate("ScanLab", "Move the scan")
                checked: (root.st.resultIndex || 0) === 0
                onPicked: bridge.set("resultIndex", 0)
            }
            SLRadio {
                th: theme
                text: qsTranslate("ScanLab", "Create a coordinate system only")
                checked: (root.st.resultIndex || 0) === 1
                onPicked: bridge.set("resultIndex", 1)
            }
        }

        SLButton {
            th: theme
            quiet: true
            width: parent.width
            text: root.st.method === "PCA"
                  ? qsTranslate("ScanLab", "Principal axes in use: paint to go back to 3-2-1")
                  : qsTranslate("ScanLab", "Auto-align (PCA)")
            onClicked: bridge.trigger("pca")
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
                enabled: root.st.canApply || false
                text: qsTranslate("ScanLab", "Apply")
                onClicked: bridge.trigger("apply")
            }
        ]
    }
}
