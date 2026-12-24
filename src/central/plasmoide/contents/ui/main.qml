// Ícone da Central de Controle (dois interruptores), como na barra do macOS. Projeto MacBook A1286.
// O painel é o app residente macbook-central: o clique só pede para ele abrir ou fechar.
import QtQuick 2.15
import QtQuick.Layouts 1.15
import org.kde.plasma.plasmoid 2.0
import org.kde.plasma.core 2.0 as PlasmaCore

Item {
    id: raiz
    Plasmoid.preferredRepresentation: Plasmoid.compactRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    Plasmoid.toolTipMainText: "Central de Controle"
    Plasmoid.toolTipSubText: ""

    PlasmaCore.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []
        onNewData: disconnectSource(sourceName)
    }

    Plasmoid.compactRepresentation: MouseArea {
        id: botao
        acceptedButtons: Qt.LeftButton | Qt.RightButton   // como no Mac: o direito faz o mesmo que o esquerdo
        Layout.minimumWidth: PlasmaCore.Units.gridUnit * 1.6
        Layout.preferredWidth: PlasmaCore.Units.gridUnit * 1.6
        hoverEnabled: true
        onClicked: exec.connectSource("macbook-central")

        Rectangle {
            anchors.fill: parent
            anchors.topMargin: 2; anchors.bottomMargin: 2
            radius: 5
            color: PlasmaCore.Theme.textColor
            opacity: botao.pressed ? 0.18 : (botao.containsMouse ? 0.08 : 0)
        }
        Column {
            anchors.centerIn: parent
            spacing: 2
            // de cima: bolinha à direita (ligado); de baixo: bolinha à esquerda
            Repeater {
                model: [true, false]
                delegate: Rectangle {
                    width: 15; height: 6.5; radius: height / 2
                    color: "transparent"
                    border.width: 1.3
                    border.color: PlasmaCore.Theme.textColor
                    Rectangle {
                        width: 4.2; height: 4.2; radius: 2.1
                        anchors.verticalCenter: parent.verticalCenter
                        x: modelData ? parent.width - width - 1.2 : 1.2
                        color: PlasmaCore.Theme.textColor
                    }
                }
            }
        }
    }
}
