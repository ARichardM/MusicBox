import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

// Historial paginado de descargas: búsqueda, abrir, ver carpeta y volver a ponerlas en cola.
Item {
    id: root
    property bool expanded: false
    property int selectedId: -1
    readonly property bool compactBar: width < 520
    readonly property bool tightBar: width < 420
    readonly property var selected: {
        for (var i = 0; i < downloads.historyRows.length; i++)
            if (downloads.historyRows[i].id === selectedId) return downloads.historyRows[i]
        return null
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Field {
            id: searchBox
            Layout.fillWidth: true
            implicitHeight: 36
            iconName: "search"
            placeholderText: qsTr("Buscar en el historial")
            onAccepted: downloads.historySearchFor(text)
        }
        PillButton {
            text: root.tightBar ? "" : qsTr("Buscar")
            iconName: root.tightBar ? "search" : ""
            sidePadding: root.tightBar ? 10 : 16
            variant: "primary"
            implicitHeight: 36
            ToolTip.visible: hovered && root.tightBar
            ToolTip.text: qsTr("Buscar")
            onClicked: downloads.historySearchFor(searchBox.text)
        }
        PillButton {
            visible: !root.tightBar
            text: qsTr("Todos")
            sidePadding: root.compactBar ? 12 : 16
            variant: "ghost"
            implicitHeight: 36
            onClicked: { searchBox.text = ""; downloads.historyShowAll() }
        }
        PillButton {
            visible: !root.expanded
            text: root.compactBar ? "" : qsTr("Ampliar")
            iconName: "expand_window"
            sidePadding: root.compactBar ? 10 : 14
            variant: "ghost"
            implicitHeight: 36
            ToolTip.visible: hovered && root.compactBar
            ToolTip.text: qsTr("Ampliar")
            onClicked: bigDialog.open()
        }
    }

    // cabecera de la tabla
    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: 12
        Layout.rightMargin: 12
        spacing: 10
        SectionLabel { visible: !root.tightBar; text: qsTr("FECHA"); Layout.preferredWidth: 96 }
        SectionLabel { text: qsTr("CANCIÓN / VIDEO"); Layout.fillWidth: true }
        SectionLabel { visible: !root.compactBar; text: qsTr("TIPO"); Layout.preferredWidth: 44 }
        SectionLabel { text: qsTr("ESTADO"); Layout.preferredWidth: 78 }
    }

    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true

        ListView {
            id: list
            anchors.fill: parent
            model: downloads.historyRows
            clip: true
            spacing: 4
            rightMargin: 6
            opacity: downloads.historyLoading && count === 0 ? 0 : 1
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            delegate: Rectangle {
                width: ListView.view.width - 6
                height: 40
                radius: 12
                color: root.selectedId === modelData.id ? Theme.accentSoft
                     : (rowHover.containsMouse ? Theme.cardHover : "transparent")
                border.width: root.selectedId === modelData.id ? 1 : 0
                border.color: Theme.accent
                Behavior on color { ColorAnimation { duration: 110 } }
                MouseArea {
                    id: rowHover
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: root.selectedId = modelData.id
                    onDoubleClicked: downloads.historyOpen(modelData.id, false)
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    spacing: 10
                    Text { visible: !root.tightBar; Layout.preferredWidth: 96; text: modelData.date; color: Theme.muted; font.pixelSize: 11 }
                    Text { Layout.fillWidth: true; text: modelData.title; color: Theme.fg; font.pixelSize: 12; elide: Text.ElideRight }
                    Text { visible: !root.compactBar; Layout.preferredWidth: 44; text: modelData.format; color: Theme.muted; font.pixelSize: 11 }
                    Text {
                        Layout.preferredWidth: 78
                        text: modelData.stateText
                        color: modelData.existing ? Theme.warning : Theme.success
                        font.pixelSize: 11
                        font.bold: true
                    }
                }
            }
        }

        Spinner {
            anchors.centerIn: parent
            size: 34
            visible: downloads.historyLoading && list.count === 0
        }
        EmptyState {
            anchors.centerIn: parent
            visible: !downloads.historyLoading && list.count === 0
            iconName: "history"
            title: downloads.historyStatus
            detail: ""
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        PillButton {
            text: root.compactBar ? "" : qsTr("Abrir")
            iconName: "play"
            sidePadding: root.compactBar ? 10 : 16
            implicitHeight: 34
            enabled: root.selected !== null
            ToolTip.visible: hovered && root.compactBar
            ToolTip.text: qsTr("Abrir")
            onClicked: downloads.historyOpen(root.selectedId, false)
        }
        PillButton {
            text: root.compactBar ? "" : qsTr("Carpeta")
            iconName: "folder"
            sidePadding: root.compactBar ? 10 : 16
            implicitHeight: 34
            enabled: root.selected !== null
            ToolTip.visible: hovered && root.compactBar
            ToolTip.text: qsTr("Carpeta")
            onClicked: downloads.historyOpen(root.selectedId, true)
        }
        PillButton {
            text: root.compactBar ? "" : qsTr("A la cola")
            iconName: "plus"
            sidePadding: root.compactBar ? 10 : 16
            implicitHeight: 34
            enabled: root.selected !== null && root.selected.sourceUrl !== "" && !musicbox.downloadRunning
            ToolTip.visible: hovered && root.compactBar
            ToolTip.text: qsTr("A la cola")
            onClicked: downloads.historyQueue(root.selectedId)
        }
        Item { Layout.fillWidth: true }
        Spinner { size: 16; visible: downloads.historyLoading && list.count > 0 }
        Text {
            visible: !root.tightBar
            text: list.count > 0 ? downloads.historyStatus : ""
            color: Theme.muted
            font.pixelSize: 11
        }
        PillButton {
            iconName: "prev_page"
            implicitHeight: 34
            implicitWidth: 38
            sidePadding: 0
            enabled: downloads.historyHasPrevious
            onClicked: downloads.historyMove(-1)
        }
        PillButton {
            iconName: "next_page"
            implicitHeight: 34
            implicitWidth: 38
            sidePadding: 0
            enabled: downloads.historyHasNext
            onClicked: downloads.historyMove(1)
        }
    }
    }

    // Vista ampliada del mismo historial
    MbDialog {
        id: bigDialog
        width: Math.min(900, Overlay.overlay ? Overlay.overlay.width - 80 : 900)
        height: Math.min(640, Overlay.overlay ? Overlay.overlay.height - 80 : 640)
        onAboutToShow: downloads.historyRefresh()
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 22
            spacing: 14
            RowLayout {
                Layout.fillWidth: true
                Text { text: qsTr("Historial"); color: Theme.fg; font.pixelSize: 20; font.bold: true }
                Item { Layout.fillWidth: true }
                PillButton { text: qsTr("Cerrar"); onClicked: bigDialog.close() }
            }
            Loader {
                Layout.fillWidth: true
                Layout.fillHeight: true
                active: bigDialog.visible
                source: "HistoryPanel.qml"
                onLoaded: item.expanded = true
            }
        }
    }
}
