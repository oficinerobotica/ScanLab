// SPDX-License-Identifier: LGPL-2.1-or-later
// Copyright (c) 2026 OficineRobotica
// ScanLab's settings window, laid out as ShowRoom's preferences
// (dtpanels/qml/PrefsWindow.qml there): title bar with the gear and the
// search, the sections on the right with a badge of the settings changed
// from their defaults, the page on the left, and Reset section / Cancel /
// Apply / OK at the bottom with the changes not applied yet. Shows
// bridge.state (ui/settings_window.py, SettingsController.state).
import QtQuick
import "components"

Rectangle {
    id: root
    readonly property var st: bridge.state
    readonly property bool searching: st.searching || false
    Theme { id: theme; source: bridge.theme }

    color: theme.window
    border.color: theme.line
    border.width: 1
    radius: theme.radius
    focus: true
    Keys.onEscapePressed: bridge.trigger("cancel")
    Shortcut { sequence: "Ctrl+F"; onActivated: { search.forceActiveFocus(); search.selectAll() } }

    function showSection(key) {
        search.text = ""
        bridge.set("section", key)
        flick.contentY = 0
    }

    // ---------------------------------------------------------- title bar
    Item {
        id: titleBar
        width: parent.width
        height: theme.px(58)
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.OpenHandCursor
            onPressed: bridge.trigger("move")
        }
        Canvas {        // the gear, turning while changes wait for Apply
            id: gear
            x: theme.pad
            anchors.verticalCenter: parent.verticalCenter
            width: theme.px(26); height: width
            property color c: theme.accent
            onCChanged: requestPaint()
            onPaint: {
                var g = getContext("2d"), k = width / 24
                g.reset(); g.strokeStyle = c; g.lineWidth = 1.8 * k; g.lineCap = "round"
                g.beginPath(); g.arc(12 * k, 12 * k, 3.2 * k, 0, 2 * Math.PI); g.stroke()
                for (var a = 0; a < 8; ++a) {
                    var t = a * Math.PI / 4
                    g.beginPath(); g.moveTo((12 + 6 * Math.cos(t)) * k, (12 + 6 * Math.sin(t)) * k)
                    g.lineTo((12 + 9.5 * Math.cos(t)) * k, (12 + 9.5 * Math.sin(t)) * k); g.stroke()
                }
            }
            RotationAnimation on rotation {
                running: (root.st.pending || 0) > 0
                loops: Animation.Infinite; from: 0; to: 360; duration: 6000
            }
        }
        Column {
            anchors.left: gear.right; anchors.leftMargin: theme.px(12)
            anchors.right: searchBox.left; anchors.rightMargin: theme.px(12)
            anchors.verticalCenter: parent.verticalCenter
            Text {
                width: parent.width; elide: Text.ElideRight
                text: root.st.title || ""
                color: theme.text
                font.family: theme.family; font.pixelSize: theme.font; font.bold: true
            }
            Text {
                width: parent.width; elide: Text.ElideRight
                text: root.st.subtitle || ""
                color: theme.muted
                font.family: theme.family; font.pixelSize: theme.fontSmall - 1
            }
        }
        Rectangle {     // search
            id: searchBox
            anchors.right: closeButton.left; anchors.rightMargin: theme.px(10)
            anchors.verticalCenter: parent.verticalCenter
            width: theme.px(250); height: theme.px(34); radius: theme.px(8)
            color: theme.field
            border.width: search.activeFocus ? 1 : 0
            border.color: theme.accent
            Rectangle {     // focus halo
                anchors.fill: parent; anchors.margins: -theme.px(4)
                radius: parent.radius + theme.px(4)
                color: "transparent"; border.width: theme.px(4)
                border.color: Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b, 0.18)
                opacity: search.activeFocus ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 160 } }
            }
            Text {
                x: theme.px(10); anchors.verticalCenter: parent.verticalCenter
                text: "⌕"; color: theme.muted; font.pixelSize: theme.font + 2
            }
            TextInput {
                id: search
                objectName: "search"
                anchors.fill: parent
                anchors.leftMargin: theme.px(32); anchors.rightMargin: theme.px(60)
                verticalAlignment: TextInput.AlignVCenter
                color: theme.text; selectionColor: theme.accent; selectByMouse: true; clip: true
                font.family: theme.family; font.pixelSize: theme.fontSmall + 1
                onTextChanged: bridge.set("query", text)
                Keys.onEscapePressed: (event) => {
                    if (text.length) { text = ""; event.accepted = true }
                    else event.accepted = false
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !search.text.length
                    text: qsTranslate("ScanLab", "Search every setting")
                    color: theme.muted
                    font.family: theme.family; font.pixelSize: theme.fontSmall + 1
                }
            }
            Rectangle {
                anchors.right: parent.right; anchors.rightMargin: theme.px(8)
                anchors.verticalCenter: parent.verticalCenter
                width: kb.implicitWidth + theme.px(10); height: theme.px(22); radius: theme.px(5)
                color: theme.card
                Text {
                    id: kb; anchors.centerIn: parent; text: "Ctrl F"
                    color: theme.muted; font.family: theme.family; font.pixelSize: theme.fontSmall - 2
                }
            }
        }
        Rectangle {
            id: closeButton
            anchors.right: parent.right; anchors.rightMargin: theme.px(14)
            anchors.verticalCenter: parent.verticalCenter
            width: theme.px(34); height: width; radius: theme.px(8)
            color: closeArea.containsMouse ? theme.field : "transparent"
            Text { anchors.centerIn: parent; text: "✕"; color: theme.muted; font.pixelSize: theme.font }
            MouseArea { id: closeArea; anchors.fill: parent; hoverEnabled: true; onClicked: bridge.trigger("cancel") }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.line; opacity: 0.6 }
    }

    // ------------------------------------------------------------- footer
    Item {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width
        height: theme.px(62)
        Rectangle { width: parent.width; height: 1; color: theme.line; opacity: 0.6 }
        Row {           // the sponsor, as big as the settings' text, bottom left
            id: sponsor
            objectName: "sponsor"
            x: theme.pad; anchors.verticalCenter: parent.verticalCenter
            spacing: theme.px(7)
            Text {
                id: sponsorText
                anchors.verticalCenter: parent.verticalCenter
                text: qsTranslate("ScanLab", "Sponsored by Revopoint")
                color: theme.muted
                font.family: theme.family; font.pixelSize: theme.font
            }
            Canvas {    // Revopoint's symbol, in the colour of the text
                id: sponsorMark
                objectName: "sponsorMark"
                readonly property var mark: root.st.sponsorMark || ({})
                readonly property color tint: sponsorText.color
                visible: (mark.paths || []).length > 0
                anchors.verticalCenter: parent.verticalCenter
                height: Math.round(theme.font * 1.15)
                width: visible ? Math.round(height * mark.width / mark.height) : 0
                onTintChanged: requestPaint()
                onMarkChanged: requestPaint()
                onPaint: {
                    var g = getContext("2d")
                    g.reset()
                    if (!visible) return
                    var k = height / mark.height
                    g.scale(k, k); g.translate(-mark.x, -mark.y)
                    g.fillStyle = tint
                    g.fillRule = Qt.OddEvenFill
                    for (var i = 0; i < mark.paths.length; ++i) {
                        g.beginPath(); g.path = mark.paths[i]; g.fill()
                    }
                }
            }
        }
        Rectangle {     // changes not applied
            anchors.left: sponsor.right; anchors.leftMargin: theme.px(14)
            anchors.verticalCenter: parent.verticalCenter
            height: theme.px(32); radius: height / 2
            width: pillText.implicitWidth + theme.px(24)
            color: Qt.rgba(theme.accent.r, theme.accent.g, theme.accent.b, 0.14)
            opacity: (root.st.pending || 0) > 0 ? 1 : 0
            scale: (root.st.pending || 0) > 0 ? 1 : 0.85
            Behavior on opacity { NumberAnimation { duration: 180 } }
            Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutBack } }
            Text {
                id: pillText
                anchors.centerIn: parent
                text: (root.st.pending || 0) === 1
                      ? qsTranslate("ScanLab", "1 change not applied")
                      : qsTranslate("ScanLab", "%1 changes not applied").arg(root.st.pending || 0)
                color: theme.accent
                font.family: theme.family; font.pixelSize: theme.fontSmall; font.bold: true
            }
        }
        Row {
            anchors.right: parent.right; anchors.rightMargin: theme.pad
            anchors.verticalCenter: parent.verticalCenter
            spacing: theme.px(8)
            SLButton {
                th: theme; quiet: true
                visible: !root.searching && root.st.current !== "maintenance"
                text: qsTranslate("ScanLab", "Reset section")
                onClicked: bridge.trigger("reset_section")
            }
            SLButton { th: theme; quiet: true; text: qsTranslate("ScanLab", "Cancel"); onClicked: bridge.trigger("cancel") }
            SLButton {
                objectName: "applyButton"
                th: theme; quiet: true
                enabled: (root.st.pending || 0) > 0
                text: qsTranslate("ScanLab", "Apply")
                onClicked: bridge.trigger("apply")
            }
            SLButton {
                objectName: "okButton"
                th: theme; quiet: true; primary: true
                text: qsTranslate("ScanLab", "OK")
                onClicked: bridge.trigger("ok")
            }
        }
    }

    // ---------------------------------------------- sections, on the right
    Rectangle {
        id: side
        anchors.right: parent.right; anchors.rightMargin: 1
        anchors.top: titleBar.bottom; anchors.bottom: footer.top
        width: theme.px(230)
        color: theme.card
        Rectangle { width: 1; height: parent.height; color: theme.line; opacity: 0.6 }
        Rectangle {     // sliding highlight
            x: theme.px(10); width: parent.width - theme.px(20)
            height: theme.px(40); radius: theme.px(8)
            y: theme.px(10) + (root.st.currentIndex || 0) * theme.px(42)
            color: theme.window
            border.color: theme.line; border.width: 1
            opacity: root.searching ? 0 : 1
            Behavior on y { SpringAnimation { spring: 4; damping: 0.32; epsilon: 0.25 } }
            Behavior on opacity { NumberAnimation { duration: 180 } }
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: theme.px(3); height: parent.height * 0.5; radius: width / 2
                color: theme.accent
            }
        }
        Column {
            x: theme.px(10); y: theme.px(10)
            width: parent.width - theme.px(20)
            spacing: theme.px(2)
            Repeater {
                model: root.st.sections || []
                Item {
                    id: entry
                    required property var modelData
                    readonly property bool chosen: !root.searching && modelData.key === root.st.current
                    readonly property int badge: root.searching ? modelData.matches : modelData.changed
                    objectName: "section_" + modelData.key
                    width: parent.width; height: theme.px(40)
                    opacity: root.searching && badge === 0 ? 0.35 : 1
                    Behavior on opacity { NumberAnimation { duration: 180 } }
                    Image {
                        id: icon
                        x: theme.px(12); anchors.verticalCenter: parent.verticalCenter
                        width: theme.px(18); height: width
                        sourceSize.width: 48; sourceSize.height: 48
                        source: entry.chosen ? entry.modelData.icon.active : entry.modelData.icon.normal
                    }
                    Text {
                        anchors.left: icon.right; anchors.leftMargin: theme.px(10)
                        anchors.right: badgeBox.left; anchors.rightMargin: theme.px(6)
                        anchors.verticalCenter: parent.verticalCenter
                        text: entry.modelData.title; elide: Text.ElideRight
                        color: entry.chosen ? theme.accent : theme.text
                        font.family: theme.family; font.pixelSize: theme.fontSmall + 1
                        font.bold: entry.chosen
                    }
                    Rectangle {
                        id: badgeBox
                        anchors.right: parent.right; anchors.rightMargin: theme.px(8)
                        anchors.verticalCenter: parent.verticalCenter
                        visible: entry.badge > 0
                        width: Math.max(height, badgeText.implicitWidth + theme.px(10))
                        height: theme.px(22); radius: height / 2
                        color: root.searching ? theme.muted : theme.accent
                        Text {
                            id: badgeText; anchors.centerIn: parent; text: entry.badge
                            color: theme.accentText
                            font.family: theme.family; font.pixelSize: theme.fontSmall - 1; font.bold: true
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.showSection(entry.modelData.key)
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ the page
    Flickable {
        id: flick
        anchors.left: parent.left; anchors.right: side.left
        anchors.top: titleBar.bottom; anchors.bottom: footer.top
        anchors.margins: 1
        clip: true
        contentHeight: page.implicitHeight + theme.px(40)
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: page
            x: theme.pad; y: theme.px(16)
            width: flick.width - 2 * theme.pad
            spacing: theme.gap

            Repeater {
                model: root.st.sections || []
                Column {
                    id: pageOf
                    required property var modelData
                    visible: modelData.shown
                    width: page.width
                    spacing: theme.px(10)

                    Row {       // page title, or the section's name in results
                        spacing: theme.px(12)
                        Text {
                            text: pageOf.modelData.title
                            color: root.searching ? theme.muted : theme.text
                            font.family: theme.family
                            font.pixelSize: root.searching ? theme.fontSmall : theme.fontTitle
                            font.bold: true
                        }
                        Text {
                            visible: !root.searching
                            anchors.baseline: parent.children[0].baseline
                            text: pageOf.modelData.hint
                            color: theme.muted
                            font.family: theme.family; font.pixelSize: theme.fontSmall
                        }
                    }

                    SLSection {     // the settings, on a card
                        th: theme
                        visible: pageOf.modelData.params.length > 0
                        width: parent.width
                        height: rows.implicitHeight + 2 * theme.px(14)
                        Column {
                            id: rows
                            x: theme.px(18); y: theme.px(14)
                            width: parent.width - theme.px(32)
                            spacing: theme.px(14)
                            Repeater {
                                model: pageOf.modelData.params
                                Item {
                                    id: row
                                    required property var modelData
                                    readonly property var p: modelData
                                    objectName: "row_" + p.name
                                    width: rows.width
                                    implicitHeight: control.height + (hint.visible ? hint.height + theme.px(4) : 0)
                                    height: implicitHeight

                                    // changed from the default: a dot in the margin; a click puts the default back
                                    Rectangle {
                                        visible: row.p.changed
                                        x: -theme.px(12); y: theme.px(14)
                                        width: theme.px(6); height: width; radius: width / 2
                                        color: theme.accent
                                        SequentialAnimation on opacity {
                                            running: row.p.changed; loops: Animation.Infinite
                                            NumberAnimation { from: 1.0; to: 0.35; duration: 900; easing.type: Easing.InOutSine }
                                            NumberAnimation { from: 0.35; to: 1.0; duration: 900; easing.type: Easing.InOutSine }
                                        }
                                        MouseArea {
                                            anchors.fill: parent; anchors.margins: -6
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: bridge.trigger("reset:" + row.p.name)
                                        }
                                    }

                                    Loader {
                                        id: control
                                        width: parent.width
                                        sourceComponent: row.p.kind === "bool" ? boolRow
                                                         : row.p.kind === "choice" ? choiceRow
                                                         : row.p.slider.length ? sliderRow : numberRow
                                        property var p: row.p
                                    }
                                    Text {
                                        id: hint
                                        anchors.top: control.bottom; anchors.topMargin: theme.px(4)
                                        width: parent.width
                                        visible: row.p.hint.length > 0
                                        text: row.p.hint
                                        color: theme.muted
                                        font.family: theme.family; font.pixelSize: theme.fontSmall
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }

                    Column {        // maintenance
                        visible: pageOf.modelData.key === "maintenance" && !root.searching
                        width: parent.width
                        spacing: theme.px(8)
                        Text {
                            width: parent.width
                            text: qsTranslate("ScanLab", "Every ScanLab setting goes back to its factory value. Nothing is saved before Apply or OK.")
                            color: theme.muted
                            font.family: theme.family; font.pixelSize: theme.fontSmall + 1
                            wrapMode: Text.WordWrap
                        }
                        SLButton {
                            th: theme; quiet: true
                            text: qsTranslate("ScanLab", "Restore all defaults")
                            onClicked: bridge.trigger("reset_all")
                        }
                    }
                }
            }

            Text {
                visible: root.searching && !(root.st.sections || []).some(s => s.matches > 0)
                text: qsTranslate("ScanLab", "No setting matches “%1”.").arg(root.st.query || "")
                color: theme.muted
                font.family: theme.family; font.pixelSize: theme.font
            }
        }
    }

    // ------------------------------------------------------------ the rows
    Component {
        id: boolRow
        SLSwitch {
            th: theme
            text: parent.p.label
            checked: parent.p.value === true
            onToggled: (on) => bridge.set(parent.p.name, on)
        }
    }
    Component {
        id: choiceRow
        Column {
            width: parent.width
            spacing: theme.px(6)
            Text {
                text: parent.parent.p.label
                color: theme.text
                font.family: theme.family; font.pixelSize: theme.font
            }
            SLSegmented {
                th: theme
                labels: parent.parent.p.optionLabels
                current: parent.parent.p.index
                onActivated: (index) => bridge.trigger("choose:" + parent.parent.p.name + ":" + index)
            }
        }
    }
    Component {
        id: sliderRow
        SLSlider {
            th: theme
            text: parent.p.label
            from: parent.p.slider[0]
            to: parent.p.slider[1]
            stepSize: parent.p.slider[2]
            value: Number(parent.p.value)
            decimals: parent.p.decimals
            unit: parent.p.unit
            onCommitted: (value) => bridge.set(parent.p.name, value)
        }
    }
    Component {
        id: numberRow
        SLNumberField {
            th: theme
            text: parent.p.label
            value: Number(parent.p.value)
            decimals: parent.p.decimals
            unit: parent.p.unit
            onCommitted: (value) => bridge.set(parent.p.name, value)
        }
    }
}
