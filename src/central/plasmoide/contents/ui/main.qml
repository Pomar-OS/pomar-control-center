// Ícone da Central de Controle (dois interruptores), como na barra do macOS. Projeto MacBook A1286.
// O painel é o app residente macbook-central: o clique só pede para ele abrir ou fechar.
// Indicadores de privacidade, como no Mac: ponto verde (câmera) e laranja (microfone) à direita do ícone,
// lidos do arquivo que o macbook-central residente grava a cada mudança.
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

    property bool camera: false
    property bool microfone: false

    PlasmaCore.DataSource {
        id: privacidade
        engine: "executable"
        interval: 2000
        connectedSources: ["cat \"${XDG_RUNTIME_DIR:-/tmp}/macbook-central-privacidade\" 2>/dev/null; true"]
        onNewData: {
            var t = data["stdout"] || ""
            raiz.camera = t.indexOf("camera=1") >= 0
            raiz.microfone = t.indexOf("microfone=1") >= 0
        }
    }

    Plasmoid.compactRepresentation: MouseArea {
        id: botao
        acceptedButtons: Qt.LeftButton | Qt.RightButton   // como no Mac: o direito faz o mesmo que o esquerdo
        readonly property real pontos: (raiz.camera ? 1 : 0) + (raiz.microfone ? 1 : 0)
        Layout.minimumWidth: PlasmaCore.Units.gridUnit * 1.6 + pontos * 8
        Layout.preferredWidth: PlasmaCore.Units.gridUnit * 1.6 + pontos * 8
        hoverEnabled: true
        // direto no soquete do residente (rápido); sem ele, o próprio macbook-central (que abre o residente)
        onClicked: exec.connectSource("python3 -c 'import os,socket;s=socket.socket(socket.AF_UNIX);"
                                      + "s.connect(\"/tmp/macbook-central-%d\" % os.getuid());s.send(b\"alternar\")'"
                                      + " 2>/dev/null || macbook-central")

        Rectangle {
            anchors.fill: parent
            anchors.topMargin: 2; anchors.bottomMargin: 2
            radius: 5
            color: PlasmaCore.Theme.textColor
            opacity: botao.pressed ? 0.18 : (botao.containsMouse ? 0.08 : 0)
        }
        Row {      // os pontos de privacidade, à direita
            anchors.right: parent.right
            anchors.rightMargin: 2
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Rectangle { visible: raiz.camera; width: 6; height: 6; radius: 3; color: "#30d158" }
            Rectangle { visible: raiz.microfone; width: 6; height: 6; radius: 3; color: "#ff9f0a" }
        }
        Column {
            anchors.centerIn: parent
            anchors.horizontalCenterOffset: -botao.pontos * 4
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
