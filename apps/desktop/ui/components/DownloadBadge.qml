import QtQuick

// Marca de disponibilidad local, sin placa ni borde visible.
Rectangle {
    id: root
    property bool fromFolder: false
    implicitWidth: 24
    implicitHeight: 24
    width: 24
    height: 24
    radius: 7
    color: "transparent"
    border.width: 0
    scale: visible ? 1 : 0.8
    opacity: visible ? 1 : 0
    Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    Behavior on opacity { NumberAnimation { duration: 140 } }
    Icon {
        anchors.centerIn: parent
        size: 19
        name: root.fromFolder ? "folder" : "downloaded"
        // Igual que en Android (SongAdapter): aclarar 18% hacia blanco sobre fondo oscuro para que el icono brille con claridad.
        tint: root.fromFolder
            ? Theme.muted
            : (Theme.dark
                ? Qt.rgba(Theme.accent.r + (1 - Theme.accent.r) * 0.18,
                          Theme.accent.g + (1 - Theme.accent.g) * 0.18,
                          Theme.accent.b + (1 - Theme.accent.b) * 0.18, 1)
                : Theme.accent)
    }
}
