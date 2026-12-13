// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// Section to sketch panel: the plane, the offset, the tolerance, a preview
// of the sketch where a click picks an element to change, and what the
// sketch will hold. Shows bridge.state (ui/section_panel.py,
// SectionController.state); nothing here touches FreeCAD.
import QtQuick
import "components"

Item {
    id: root
    readonly property var st: bridge.state
    readonly property var picked: st.selected || ({ index: -1 })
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

        // Plane.
        Column {
            width: parent.width
            spacing: theme.px(8)
            SLSegmented {
                objectName: "plane"
                th: theme
                labels: ["XY", "XZ", "YZ", qsTranslate("ScanLab", "Datum")]
                current: root.st.planeIndex || 0
                onActivated: (index) => bridge.set("planeIndex", index)
            }
            Column {
                width: parent.width
                visible: (root.st.planeIndex || 0) === 3
                Repeater {
                    model: root.st.datums || []
                    SLRadio {
                        required property int index
                        required property var modelData
                        th: theme
                        text: modelData
                        checked: index === root.st.datumIndex
                        onPicked: bridge.set("datumIndex", index)
                    }
                }
            }
        }

        SLSlider {
            objectName: "offset"
            th: theme
            text: root.st.offsetLabel || qsTranslate("ScanLab", "Offset")
            value: root.st.offset || 0
            from: root.st.offsetMin || 0
            to: Math.max(root.st.offsetMax || 1, from + 0.01)
            decimals: 2
            unit: "mm"
            onCommitted: (value) => bridge.set("offset", value)
        }
        SLNumberField {
            th: theme
            text: qsTranslate("ScanLab", "Exact offset")
            value: root.st.offset || 0
            decimals: 2
            unit: "mm"
            onCommitted: (value) => bridge.set("offset", value)
        }

        SLSlider {
            th: theme
            text: qsTranslate("ScanLab", "Tolerance")
            value: root.st.tolerance || 0.2
            from: root.st.toleranceMin || 0.01
            to: root.st.toleranceMax || 2
            decimals: 2
            unit: "mm"
            logarithmic: true
            onCommitted: (value) => bridge.set("tolerance", value)
        }

        // Preview: the section as the sketch will draw it.
        Column {
            width: parent.width
            spacing: theme.px(6)
            SLSection {
                th: theme
                fill: theme.field
                width: parent.width
                height: Math.round(width * 0.75)
                clip: true
                Canvas {
                    id: preview
                    objectName: "preview"
                    anchors.fill: parent
                    anchors.margins: theme.px(4)
                    property real zoom: 1
                    property real panX: 0
                    property real panY: 0
                    readonly property var view: root.st.preview || ({ bounds: [0, 0, 1, 1], raw: [], elements: [] })

                    // Pixels per mm and the centre, from bounds, zoom and pan.
                    function frame() {
                        const b = view.bounds, margin = theme.px(12)
                        const w = Math.max(b[2] - b[0], 1e-6), h = Math.max(b[3] - b[1], 1e-6)
                        const k = Math.min((width - 2 * margin) / w, (height - 2 * margin) / h) * zoom
                        return { k: k, cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2 }
                    }
                    function toX(f, x) { return width / 2 + panX + (x - f.cx) * f.k }
                    function toY(f, y) { return height / 2 + panY - (y - f.cy) * f.k }
                    function colorOf(kind) {
                        return kind === "line" ? theme.accent
                             : kind === "spline" ? theme.warn : theme.ok
                    }
                    function stroke(g, f, flat) {
                        g.beginPath()
                        g.moveTo(toX(f, flat[0]), toY(f, flat[1]))
                        for (let i = 2; i < flat.length; i += 2)
                            g.lineTo(toX(f, flat[i]), toY(f, flat[i + 1]))
                        g.stroke()
                    }
                    function fit() { zoom = 1; panX = 0; panY = 0; requestPaint() }

                    onViewChanged: requestPaint()
                    onWidthChanged: requestPaint()
                    onHeightChanged: requestPaint()
                    onPaint: {
                        const g = getContext("2d"), f = frame()
                        g.reset()
                        g.lineJoin = "round"
                        g.lineCap = "round"
                        g.strokeStyle = theme.muted
                        g.lineWidth = 1
                        g.globalAlpha = 0.5
                        for (const flat of view.raw) stroke(g, f, flat)
                        g.globalAlpha = 1
                        let chosen = null
                        for (const e of view.elements) {
                            if (e.selected) { chosen = e; continue }
                            g.strokeStyle = colorOf(e.kind)
                            g.lineWidth = theme.px(2)
                            stroke(g, f, e.points)
                        }
                        if (chosen) {
                            g.strokeStyle = theme.bad
                            g.lineWidth = theme.px(4)
                            stroke(g, f, chosen.points)
                        }
                        // The ends of the elements, where the joins are.
                        g.fillStyle = theme.text
                        for (const e of view.elements) {
                            const p = e.points
                            g.fillRect(toX(f, p[0]) - 1.5, toY(f, p[1]) - 1.5, 3, 3)
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton
                        property real startX: 0
                        property real startY: 0
                        property bool dragged: false
                        onPressed: (mouse) => { startX = mouse.x; startY = mouse.y; dragged = false }
                        onPositionChanged: (mouse) => {
                            const dx = mouse.x - startX, dy = mouse.y - startY
                            if (!dragged && Math.abs(dx) + Math.abs(dy) < theme.px(4)) return
                            dragged = true
                            preview.panX += dx; preview.panY += dy
                            startX = mouse.x; startY = mouse.y
                            preview.requestPaint()
                        }
                        onReleased: (mouse) => {
                            if (dragged) return
                            const f = preview.frame()
                            const x = f.cx + (mouse.x - preview.width / 2 - preview.panX) / f.k
                            const y = f.cy - (mouse.y - preview.height / 2 - preview.panY) / f.k
                            bridge.set("pick", [x, y, 1 / f.k])
                        }
                        onDoubleClicked: preview.fit()
                        onWheel: (wheel) => {
                            const step = wheel.angleDelta.y > 0 ? 1.25 : 0.8
                            const zoom = Math.max(0.5, Math.min(200, preview.zoom * step))
                            const k = zoom / preview.zoom
                            // Zoom about the cursor.
                            const ox = wheel.x - preview.width / 2, oy = wheel.y - preview.height / 2
                            preview.panX = ox - (ox - preview.panX) * k
                            preview.panY = oy - (oy - preview.panY) * k
                            preview.zoom = zoom
                            preview.requestPaint()
                        }
                    }
                }
            }
            Text {
                width: parent.width
                text: qsTranslate("ScanLab", "Click an element to change it. The wheel zooms, dragging moves, a double click shows it all.")
                color: theme.muted
                font.family: theme.family
                font.pixelSize: theme.fontSmall
                wrapMode: Text.WordWrap
            }
        }

        // The picked element.
        SLSection {
            th: theme
            visible: root.picked.index >= 0
            width: parent.width
            height: visible ? element.implicitHeight + 2 * theme.px(14) : 0
            Column {
                id: element
                x: theme.px(14)
                y: theme.px(14)
                width: parent.width - 2 * theme.px(14)
                spacing: theme.px(10)
                Text {
                    width: parent.width
                    text: root.picked.text || ""
                    color: theme.text
                    font.family: theme.family
                    font.pixelSize: theme.font
                    wrapMode: Text.WordWrap
                }
                SLSegmented {
                    objectName: "kind"
                    th: theme
                    visible: root.picked.canChange || false
                    labels: [qsTranslate("ScanLab", "Straight line"), qsTranslate("ScanLab", "Arc"),
                             qsTranslate("ScanLab", "Spline")]
                    current: root.picked.kindIndex === undefined ? -1 : root.picked.kindIndex
                    onActivated: (index) => bridge.set("kindIndex", index)
                }
                Row {
                    width: parent.width
                    spacing: theme.px(8)
                    SLButton {
                        th: theme
                        quiet: true
                        width: (parent.width - parent.spacing) / 2
                        enabled: root.picked.canMergePrevious || false
                        text: qsTranslate("ScanLab", "Merge with previous")
                        onClicked: bridge.trigger("merge_previous")
                    }
                    SLButton {
                        objectName: "mergeNext"
                        th: theme
                        quiet: true
                        width: (parent.width - parent.spacing) / 2
                        enabled: root.picked.canMergeNext || false
                        text: qsTranslate("ScanLab", "Merge with next")
                        onClicked: bridge.trigger("merge_next")
                    }
                }
            }
        }

        // What the sketch will hold.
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
                    text: qsTranslate("ScanLab", "No section yet")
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
        Text {
            width: parent.width
            visible: root.st.cloud || false
            text: qsTranslate("ScanLab", "This scan is a point cloud: its section is rougher than a mesh's.")
            color: theme.warn
            font.family: theme.family
            font.pixelSize: theme.fontSmall
            wrapMode: Text.WordWrap
        }

        SLSwitch {
            th: theme
            text: qsTranslate("ScanLab", "Horizontal and vertical lines")
            checked: root.st.axisLines || false
            onToggled: (on) => bridge.set("axisLines", on)
        }
        Text {
            width: parent.width
            text: qsTranslate("ScanLab", "Only coincident and tangent joins are added: the dimensions are yours to add in Sketcher.")
            color: theme.muted
            font.family: theme.family
            font.pixelSize: theme.fontSmall
            wrapMode: Text.WordWrap
        }
        Text {
            width: parent.width
            visible: root.st.replaces || false
            text: qsTranslate("ScanLab", "OK replaces the sketch's geometry and constraints, those added by hand too (Ctrl+Z brings them back).")
            color: theme.warn
            font.family: theme.family
            font.pixelSize: theme.fontSmall
            wrapMode: Text.WordWrap
        }

        SLButton {
            th: theme
            quiet: true
            width: parent.width
            visible: (root.st.edits || 0) > 0
            text: qsTranslate("ScanLab", "Undo the changes to elements")
            onClicked: bridge.trigger("reset_edits")
        }
    }
}
