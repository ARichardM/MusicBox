import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ThemedDialog {
    id: picker
    property var playlists: []
    property var targetTrack: ({})
    property string sourcePlaylist: ""
    property string failureText: ""
    readonly property bool movingTrack: sourcePlaylist !== ""
    signal playlistChosen(string name)
    signal createRequested()

    function openFor(track, source) {
        targetTrack = track
        sourcePlaylist = source || ""
        failureText = ""
        open()
    }

    title: movingTrack ? qsTr("Mover a otra playlist") : qsTr("Agregar a playlist")
    anchors.centerIn: parent
    width: Math.min(390, parent.width - 32)
    modal: true
    focus: true
    padding: 16
    topPadding: 0

    contentItem: ColumnLayout {
        spacing: 8
        Button {
            Layout.fillWidth: true
            visible: !picker.movingTrack
            text: qsTr("+ Crear nueva playlist")
            flat: true
            onClicked: picker.createRequested()
        }
        ListView {
            id: destinations
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(244, contentHeight)
            visible: count > 0
            clip: true
            model: picker.playlists.filter(playlist => playlist.name !== picker.sourcePlaylist)
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}

            delegate: ItemDelegate {
                id: row
                required property var modelData
                objectName: "playlistPickerRow"
                width: destinations.width - (destinations.contentHeight > destinations.height ? 12 : 0)
                height: Math.max(58, contentItem.implicitHeight + 12)
                hoverEnabled: true
                text: modelData.name
                Accessible.name: modelData.name + ", " + countLabel.text
                onClicked: picker.playlistChosen(modelData.name)

                background: Rectangle {
                    radius: 10
                    color: row.down || row.activeFocus ? Theme.accentSoft
                        : (row.hovered ? Theme.cardHover : "transparent")
                }
                contentItem: RowLayout {
                    spacing: 12
                    Rectangle {
                        Layout.preferredWidth: 42
                        Layout.preferredHeight: 42
                        color: row.modelData.isFavorites && cover.status !== Image.Ready ? Theme.accentSoft : Theme.card
                        radius: 8
                        clip: true
                        Image {
                            id: cover
                            objectName: "playlistPickerCover"
                            anchors.fill: parent
                            source: row.modelData.thumbnail || ""
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                        }
                        Icon {
                            anchors.centerIn: parent
                            name: row.modelData.isFavorites ? "heart_filled" : "playlist"
                            tint: row.modelData.isFavorites ? Theme.accent : (Theme.dark ? "#FFFFFF" : Theme.adaptiveColor("#46505E"))
                            visible: cover.status !== Image.Ready
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Label {
                            Layout.fillWidth: true
                            text: row.text
                            color: Theme.fg
                            elide: Text.ElideRight
                            font.bold: true
                        }
                        Label {
                            id: countLabel
                            Layout.fillWidth: true
                            text: row.modelData.count === 1 ? qsTr("1 canción") : qsTr("%1 canciones").arg(row.modelData.count)
                            color: Theme.muted
                            elide: Text.ElideRight
                            font.pixelSize: 12
                        }
                    }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            visible: picker.movingTrack && destinations.count === 0
            text: qsTr("Crea otra playlist para mover la canción")
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        Label {
            Layout.fillWidth: true
            visible: text.length > 0
            text: picker.failureText
            color: Theme.fg
            wrapMode: Text.WordWrap
        }
        Button {
            Layout.alignment: Qt.AlignRight
            text: picker.movingTrack ? qsTr("Cancelar") : qsTr("Cerrar")
            flat: true
            onClicked: picker.close()
        }
    }
}
