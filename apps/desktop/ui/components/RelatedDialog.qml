import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// «Canciones similares»: la radio de YouTube Music a partir de una canción; cada una se escucha dentro del diálogo sin tocar la cola.
MbDialog {
    id: dialog
    objectName: "relatedDialog"
    readonly property var related: musicbox.related
    readonly property var current: related.track
    signal saveRequested(var track)
    signal infoRequested(var track)

    component RelatedActionItem: MenuItem {
        id: actionItem
        property url iconSource: ""
        icon.source: iconSource
        icon.color: highlighted ? Theme.accent : Theme.muted
        Material.foreground: Theme.fg
        leftPadding: 14
        rightPadding: 18
        implicitHeight: 46
        hoverEnabled: true
        background: Rectangle {
            radius: 9
            color: actionItem.highlighted
                ? (Theme.dark ? Theme.adaptiveColor("#292C33") : Theme.adaptiveColor("#E8F2FF"))
                : "transparent"
            Behavior on color { ColorAnimation { duration: 100 } }
        }
    }

    width: 560
    padding: 22

    function openFor(track) {
        related.load(track)
        dialog.open()
    }
    onClosed: {
        downloads.preview.stop()
        related.reset()
    }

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

        // Canción base fija para referencia, igual que en «Alternativas».
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 54
            visible: !!dialog.current.title
            radius: 14
            color: Theme.card
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 14
                spacing: 12
                Rectangle {
                    Layout.preferredWidth: 38
                    Layout.preferredHeight: 38
                    radius: 9
                    color: Theme.chip
                    clip: true
                    Image {
                        anchors.fill: parent
                        source: dialog.current.thumbnail || ""
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                    }
                    Icon { anchors.centerIn: parent; visible: !dialog.current.thumbnail; name: "music"; size: 18; tint: Theme.muted }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Label {
                        Layout.fillWidth: true
                        text: dialog.current.title || ""
                        color: Theme.fg
                        font.bold: true
                        font.pixelSize: 13
                        elide: Text.ElideRight
                    }
                    Label {
                        Layout.fillWidth: true
                        text: dialog.current.artist || dialog.current.subtitle || ""
                        color: Theme.muted
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                }
                Label { text: qsTr("Actual"); color: Theme.accent; font.pixelSize: 12; font.bold: true }
            }
        }

        // Esqueleto de carga.
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: related.state === "loading"
            Repeater {
                model: 5
                delegate: Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 62
                    radius: 14
                    color: Theme.card
                    Shimmer { x: 10; y: 9; width: 44; height: 44; cornerRadius: 10 }
                    Shimmer { x: 66; y: 15; width: Math.max(140, parent.width * 0.45); height: 14; cornerRadius: 7 }
                    Shimmer { x: 66; y: 38; width: Math.max(90, parent.width * 0.25); height: 10; cornerRadius: 5 }
                }
            }
        }

        // Sin resultados o con error.
        ColumnLayout {
            Layout.fillWidth: true
            Layout.topMargin: 14
            Layout.bottomMargin: 14
            spacing: 10
            visible: related.state === "empty" || related.state === "error"
            Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                color: Theme.muted
                font.pixelSize: 13
                text: related.state === "error" ? qsTr("No se pudo cargar. Revisa tu conexión.") : related.emptyText()
            }
            PillButton {
                Layout.alignment: Qt.AlignHCenter
                visible: related.state === "error"
                text: qsTr("Reintentar")
                onClicked: related.load(dialog.current)
            }
        }

        ListView {
            id: relatedList
            objectName: "relatedList"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(contentHeight, 400)
            visible: related.state === "ready"
            clip: true
            spacing: 8
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            model: related.results

            delegate: Rectangle {
                id: row
                required property int index
                required property var modelData
                property bool fav: !!modelData.favorite
                readonly property bool playing: downloads.preview.activeKey === modelData.id
                width: ListView.view.width - 10
                height: 62
                radius: 14
                color: playing ? Theme.accentSoft : (rowHover.hovered ? Theme.cardHover : Theme.card)
                border.width: playing ? 1 : 0
                border.color: Theme.accent
                Behavior on color { ColorAnimation { duration: 140 } }
                HoverHandler { id: rowHover }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 9
                    anchors.rightMargin: 10
                    spacing: 8

                    Rectangle {
                        Layout.preferredWidth: 44
                        Layout.preferredHeight: 44
                        radius: 10
                        color: Theme.chip
                        clip: true
                        Image {
                            anchors.fill: parent
                            source: row.modelData.thumbnail || ""
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                        }
                        Icon {
                            anchors.centerIn: parent
                            visible: !row.modelData.thumbnail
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
                            text: row.modelData.title || ""
                            color: Theme.fg
                            font.pixelSize: 13
                            font.bold: true
                            elide: Text.ElideRight
                        }
                        Label {
                            Layout.fillWidth: true
                            text: related.detail(row.modelData)
                            color: Theme.muted
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                    }

                    PreviewBar {
                        objectName: "relatedPreviewBar"
                        Layout.preferredWidth: row.playing ? 185 : 32
                        Layout.preferredHeight: 32
                        Behavior on Layout.preferredWidth { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                        key: row.modelData.id
                        url: row.modelData.url || ("https://www.youtube.com/watch?v=" + (row.modelData.id || ""))
                        title: row.modelData.title || ""
                        compact: true
                    }

                    PillButton {
                        iconName: row.fav ? "heart_filled" : "heart"
                        variant: "ghost"
                        implicitWidth: 32
                        implicitHeight: 32
                        sidePadding: 8
                        ToolTip.visible: hovered
                        ToolTip.text: row.fav ? qsTr("Quitar de favoritas") : qsTr("Agregar a favoritas")
                        onClicked: {
                            musicbox.toggleFavoriteFor(row.modelData)
                            row.fav = !row.fav
                        }
                    }

                    PillButton {
                        id: moreBtn
                        iconName: "more"
                        variant: "ghost"
                        implicitWidth: 32
                        implicitHeight: 32
                        sidePadding: 8
                        ToolTip.visible: hovered
                        ToolTip.text: qsTr("Más opciones")
                        onClicked: rowActionsMenu.popup(moreBtn, moreBtn.width - rowActionsMenu.implicitWidth, moreBtn.height + 4)

                        Menu {
                            id: rowActionsMenu
                            margins: 12
                            background: Rectangle {
                                implicitWidth: 260
                                radius: 14
                                color: Theme.panel
                                border.width: 1
                                border.color: Theme.line
                            }
                            RelatedActionItem {
                                text: qsTr("Reproducir")
                                iconSource: "../icons/play.svg"
                                onTriggered: {
                                    downloads.preview.stop()
                                    musicbox.playOnline(row.modelData)
                                    dialog.close()
                                }
                            }
                            RelatedActionItem {
                                text: qsTr("Reproducir a continuación")
                                iconSource: "../icons/next.svg"
                                onTriggered: musicbox.playNextTrack(row.modelData)
                            }
                            RelatedActionItem {
                                text: qsTr("Agregar a la cola")
                                iconSource: "../icons/queue.svg"
                                onTriggered: musicbox.addToQueue(row.modelData)
                            }
                            MenuSeparator {}
                            RelatedActionItem {
                                text: qsTr("Agregar a playlist")
                                iconSource: "../icons/playlist.svg"
                                onTriggered: dialog.saveRequested(row.modelData)
                            }
                            RelatedActionItem {
                                text: qsTr("Descargar canción")
                                iconSource: "../icons/download.svg"
                                onTriggered: musicbox.downloadOnlineTrack(row.modelData)
                            }
                            MenuSeparator {}
                            RelatedActionItem {
                                text: qsTr("Información de la canción")
                                iconSource: "../icons/info.svg"
                                onTriggered: dialog.infoRequested(row.modelData)
                            }
                        }
                    }
                }
            }
        }
    }
}
