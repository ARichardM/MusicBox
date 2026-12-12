import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// «Canciones similares»: la radio de YouTube Music a partir de una canción; cada una se escucha sin tocar la cola.
MbDialog {
    id: dialog
    objectName: "relatedDialog"
    readonly property var related: musicbox.related
    readonly property var current: related.track

    width: 540
    padding: 22

    function openFor(track) {
        related.load(track)
        dialog.open()
    }
    onClosed: related.reset()

    contentItem: ColumnLayout {
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: qsTr("Canciones similares")
                color: Theme.fg
                font.pixelSize: 19
                font.bold: true
            }
            Item { Layout.fillWidth: true }
            PillButton {
                variant: "ghost"
                iconName: "close"
                implicitWidth: 34
                implicitHeight: 34
                sidePadding: 8
                onClicked: dialog.close()
            }
        }

        Label {
            Layout.fillWidth: true
            visible: !!dialog.current.title
            wrapMode: Text.WordWrap
            text: dialog.current.title ? qsTr("Basadas en «%1»").arg(dialog.current.title) : ""
            color: Theme.muted
            font.pixelSize: 12
        }

        BusyIndicator {
            Layout.alignment: Qt.AlignHCenter
            running: related.state === "loading"
            visible: running
        }

        Label {
            Layout.fillWidth: true
            visible: related.state === "empty" || related.state === "error"
            wrapMode: Text.WordWrap
            text: related.state === "error" ? qsTr("No se pudo cargar. Revisa tu conexión.") : related.emptyText()
            color: Theme.muted
            font.pixelSize: 13
        }

        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(440, contentHeight)
            visible: related.state === "ready"
            clip: true
            spacing: 6
            model: related.results

            delegate: RowLayout {
                width: ListView.view.width
                spacing: 12

                Rectangle {
                    Layout.preferredWidth: 40
                    Layout.preferredHeight: 40
                    radius: 9
                    color: Theme.chip
                    clip: true
                    Image {
                        anchors.fill: parent
                        source: modelData.thumbnail || ""
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                    }
                    Icon {
                        anchors.centerIn: parent
                        visible: !modelData.thumbnail
                        name: "music"
                        size: 18
                        tint: Theme.muted
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Label {
                        Layout.fillWidth: true
                        text: modelData.title || ""
                        color: Theme.fg
                        font.pixelSize: 13
                        font.bold: true
                        elide: Text.ElideRight
                    }
                    Label {
                        Layout.fillWidth: true
                        text: related.detail(modelData)
                        color: Theme.muted
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                }

                PillButton {
                    text: qsTr("Reproducir")
                    variant: "secondary"
                    implicitHeight: 32
                    sidePadding: 12
                    onClicked: musicbox.playOnline(modelData)
                }
                PillButton {
                    iconName: "queue"
                    variant: "ghost"
                    implicitWidth: 32
                    implicitHeight: 32
                    sidePadding: 8
                    ToolTip.visible: hovered
                    ToolTip.text: qsTr("Agregar a la cola")
                    onClicked: musicbox.addToQueue(modelData)
                }
            }
        }
    }
}
