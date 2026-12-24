#!/usr/bin/env python3
"""Central de Controle, como no macOS: o ícone de dois interruptores na barra superior abre o painel.

Módulos:
- Wi-Fi, Bluetooth e Modo Avião. Clicar no nome abre a lista de redes ou de dispositivos.
- Não Perturbe, Modo Escuro e Manter Acordado.
- Tela (brilho, e o botão do Night Shift se o macbook-night-shift existir), Teclado (luz das teclas) e Som
  (volume; clicar no alto-falante silencia).
- Em Reprodução (MPRIS: qualquer player, inclusive o YouTube no Chrome).
- Atalhos para Captura de Tela, Calculadora e Ajustes do Sistema.
Fica residente (oculto) para abrir na hora: macbook-central --residente; macbook-central alterna o painel.
Wi-Fi pelo nmcli; Bluetooth pelo bluetoothctl; som pelo wpctl (PipeWire); brilho pelo PowerDevil;
Não Perturbe e Manter Acordado pelo kde-inhibit, num serviço do usuário que dura até você desligar.
"""
import os
import re
import shutil
import subprocess
import sys
import time

from PyQt5.QtCore import QEvent, QPoint, QPointF, QProcess, QRect, QRectF, QSize, QTimer, QUrl, Qt, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath, QPalette, QPen, QPixmap,
                         QPolygonF)
from PyQt5.QtNetwork import QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkRequest
from PyQt5.QtWidgets import (QApplication, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QScrollArea, QVBoxLayout,
                             QWidget)

__version__ = '1.0.0'
SERVIDOR = 'macbook-central-' + str(os.getuid())
AZUL = QColor(10, 132, 255)
LARGURA = 324
ALTURA_BARRA = 26


def _sai(args, entrada=None, t=4):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, input=entrada)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ''


# ---------------------------------------------------------------- o sistema de verdade
class Sistema:
    """Lê e muda o estado da máquina. Os testes trocam por um falso com os mesmos métodos."""

    # Wi-Fi
    def wifi(self):
        _, r = _sai(['nmcli', '-t', '-f', 'WIFI', 'radio'])
        ligado = r.strip() in ('enabled', 'habilitado')
        rede = ''
        if ligado:      # a conexão ativa (sem buscar redes: "dev wifi" faria uma busca de vários segundos)
            _, a = _sai(['nmcli', '-t', '-f', 'NAME,TYPE', 'con', 'show', '--active'])
            for l in a.splitlines():
                if l.endswith(':802-11-wireless'):
                    rede = l.rsplit(':', 1)[0].replace('\\:', ':')
                    break
        return ligado, rede

    def set_wifi(self, v):
        _sai(['nmcli', 'radio', 'wifi', 'on' if v else 'off'])

    def buscar_redes(self):
        QProcess.startDetached('nmcli', ['dev', 'wifi', 'rescan'])

    def redes(self):
        _, a = _sai(['nmcli', '-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list', '--rescan', 'no'])
        vistas, r = set(), []
        for l in a.splitlines():
            partes = re.split(r'(?<!\\):', l)
            if len(partes) < 4 or not partes[1] or partes[1] in vistas:
                continue
            ssid = partes[1].replace('\\:', ':')
            vistas.add(partes[1])
            r.append({'ssid': ssid, 'sinal': int(partes[2] or 0), 'segura': partes[3] not in ('', '--'),
                      'ativa': partes[0] == '*'})
        return r

    def salvas(self):
        _, a = _sai(['nmcli', '-t', '-f', 'NAME,TYPE', 'con', 'show'])
        return {l.rsplit(':', 1)[0].replace('\\:', ':') for l in a.splitlines() if l.endswith(':802-11-wireless')}

    def conectar(self, ssid, senha=None):
        if ssid in self.salvas():
            return _sai(['nmcli', 'con', 'up', 'id', ssid], t=40)[0] == 0
        if senha is None:
            return _sai(['nmcli', 'dev', 'wifi', 'connect', ssid], t=40)[0] == 0
        # a senha vai pela entrada padrão (--ask), não pela linha de comando
        return _sai(['nmcli', '--ask', 'dev', 'wifi', 'connect', ssid], entrada=senha + '\n', t=40)[0] == 0

    # Bluetooth
    def bt(self):
        _, a = _sai(['bluetoothctl', 'show'])
        if 'Controller' not in a:
            return None, ''
        ligado = bool(re.search(r'Powered: yes', a))
        nomes = [d['nome'] for d in self.bt_dispositivos() if d['conectado']] if ligado else []
        return ligado, ', '.join(nomes)

    def set_bt(self, v):
        _sai(['bluetoothctl', 'power', 'on' if v else 'off'])

    def bt_dispositivos(self):
        _, a = _sai(['bluetoothctl', 'devices', 'Paired'])
        _, c = _sai(['bluetoothctl', 'devices', 'Connected'])
        conectados = set(re.findall(r'Device (\S+)', c))
        return [{'mac': m, 'nome': n, 'conectado': m in conectados}
                for m, n in re.findall(r'Device (\S+) (.+)', a)]

    def bt_conectar(self, mac, v):
        _sai(['bluetoothctl', 'connect' if v else 'disconnect', mac], t=20)

    # serviços do usuário que seguram algo enquanto rodam
    def _unidade(self, nome):
        return _sai(['systemctl', '--user', 'is-active', '--quiet', nome])[0] == 0

    def _segurar(self, nome, v, *o):
        if v:
            _sai(['systemd-run', '--user', '--collect', '--quiet', '-u', nome, 'kde-inhibit', *o, 'sleep', 'infinity'])
        else:
            _sai(['systemctl', '--user', 'stop', nome])

    def nao_perturbe(self):
        return self._unidade('macbook-nao-perturbe')

    def set_nao_perturbe(self, v):
        self._segurar('macbook-nao-perturbe', v, '--notifications')

    def acordado(self):
        return self._unidade('macbook-acordado')

    def set_acordado(self, v):
        self._segurar('macbook-acordado', v, '--power', '--screenSaver')

    # Palco (Stage Manager): arquivos/palco, macbook-palco; sem ele o módulo não aparece
    def palco(self):
        if not shutil.which('macbook-palco'):
            return None
        _, r = _sai(['macbook-palco', 'estado'])
        return 'ligado=sim' in r

    def set_palco(self, v):
        QProcess.startDetached('macbook-palco', ['ligar' if v else 'desligar'])

    def escuro(self):
        try:
            with open(os.path.expanduser('~/.config/macbook-aparencia')) as f:
                return f.read().strip() == 'escuro'
        except OSError:
            return QApplication.palette().color(QPalette.Window).lightness() < 128

    def set_escuro(self, v):
        QProcess.startDetached('macbook-aparencia', ['escuro' if v else 'claro'])

    # Night Shift (macbook-night-shift, pacote ajustes/): None se não houver
    def night_shift(self):
        if not shutil.which('macbook-night-shift'):
            return None
        c, r = _sai(['macbook-night-shift', 'estado'])
        for l in r.splitlines():
            if l.startswith('ligado='):
                return l.strip() == 'ligado=true'
        return None

    def set_night_shift(self, v):
        _sai(['macbook-night-shift', 'ativar', 'sim' if v else 'nao'], t=8)

    # brilho (PowerDevil)
    def _pd(self, acao, metodo, *args):
        try:
            import dbus
            o = dbus.SessionBus().get_object('org.kde.Solid.PowerManagement',
                                             f'/org/kde/Solid/PowerManagement/Actions/{acao}')
            return getattr(o, metodo)(*args, dbus_interface=f'org.kde.Solid.PowerManagement.Actions.{acao}')
        except Exception:
            return None

    def brilho(self):
        m, v = self._pd('BrightnessControl', 'brightnessMax'), self._pd('BrightnessControl', 'brightness')
        return None if not m else round(100 * int(v) / int(m))

    def set_brilho(self, pct):
        m = self._pd('BrightnessControl', 'brightnessMax')
        if m:
            self._pd('BrightnessControl', 'setBrightnessSilent', max(1, int(int(m) * pct / 100)))

    def teclado(self):
        m = self._pd('KeyboardBrightnessControl', 'keyboardBrightnessMax')
        v = self._pd('KeyboardBrightnessControl', 'keyboardBrightness')
        return None if not m else round(100 * int(v) / int(m))

    def set_teclado(self, pct):
        m = self._pd('KeyboardBrightnessControl', 'keyboardBrightnessMax')
        if m:
            self._pd('KeyboardBrightnessControl', 'setKeyboardBrightnessSilent', int(int(m) * pct / 100))

    # som (PipeWire)
    def volume(self):
        _, a = _sai(['wpctl', 'get-volume', '@DEFAULT_AUDIO_SINK@'])
        m = re.search(r'Volume: ([\d.]+)', a)
        return (round(float(m.group(1)) * 100), 'MUTED' in a) if m else (None, False)

    def set_volume(self, pct):
        _sai(['wpctl', 'set-volume', '-l', '1.0', '@DEFAULT_AUDIO_SINK@', f'{pct / 100:.2f}'])
        if pct > 0:
            _sai(['wpctl', 'set-mute', '@DEFAULT_AUDIO_SINK@', '0'])

    def set_mudo(self, v):
        _sai(['wpctl', 'set-mute', '@DEFAULT_AUDIO_SINK@', '1' if v else '0'])

    # Em Reprodução (MPRIS)
    def tocando(self):
        try:
            import dbus
            bus = dbus.SessionBus()
            nomes = [n for n in bus.list_names() if str(n).startswith('org.mpris.MediaPlayer2.')]
            melhor = None
            for n in nomes:
                o = bus.get_object(n, '/org/mpris/MediaPlayer2')
                props = dbus.Interface(o, 'org.freedesktop.DBus.Properties')
                st = str(props.Get('org.mpris.MediaPlayer2.Player', 'PlaybackStatus'))
                md = props.Get('org.mpris.MediaPlayer2.Player', 'Metadata')
                try:
                    app = str(props.Get('org.mpris.MediaPlayer2', 'Identity'))
                except Exception:
                    app = str(n).split('.')[3]
                art = md.get('xesam:artist', [])
                d = {'id': str(n), 'app': app, 'titulo': str(md.get('xesam:title', '')),
                     'artista': ', '.join(str(a) for a in art) if isinstance(art, (list, tuple)) else str(art),
                     'capa': str(md.get('mpris:artUrl', '')), 'tocando': st == 'Playing'}
                if d['titulo'] and (melhor is None or (d['tocando'] and not melhor['tocando'])):
                    melhor = d
            return melhor
        except Exception:
            return None

    def controlar(self, player, metodo):
        try:
            import dbus
            o = dbus.SessionBus().get_object(player, '/org/mpris/MediaPlayer2')
            getattr(o, metodo)(dbus_interface='org.mpris.MediaPlayer2.Player')
        except Exception:
            pass

    def abrir(self, args):
        QProcess.startDetached(args[0], args[1:])


# ---------------------------------------------------------------- desenho
def tema_escuro():
    try:          # a escolha do usuário (macbook-aparencia) manda; a paleta é o plano B
        with open(os.path.expanduser('~/.config/macbook-aparencia')) as f:
            return f.read().strip() == 'escuro'
    except OSError:
        return QApplication.palette().color(QPalette.Window).lightness() < 128


try:                                     # Aparência ▸ Reduzir transparência (arquivos/estilo)
    import pomar_estilo
except ImportError:
    pomar_estilo = None


def cores():
    c = _cores_tema()
    return pomar_estilo.opacas(c) if pomar_estilo else c


def _cores_tema():
    if tema_escuro():
        return {'fundo': QColor(36, 36, 38, 215), 'modulo': QColor(255, 255, 255, 26), 'texto': QColor(255, 255, 255),
                'sub': QColor(255, 255, 255, 150), 'circulo': QColor(255, 255, 255, 40),
                'trilho': QColor(255, 255, 255, 38), 'cheio': QColor(255, 255, 255, 230),
                'icone_cheio': QColor(60, 60, 62), 'borda': QColor(255, 255, 255, 30)}
    return {'fundo': QColor(236, 236, 238, 220), 'modulo': QColor(255, 255, 255, 150), 'texto': QColor(20, 20, 22),
            'sub': QColor(0, 0, 0, 130), 'circulo': QColor(0, 0, 0, 22), 'trilho': QColor(0, 0, 0, 22),
            'cheio': QColor(255, 255, 255), 'icone_cheio': QColor(90, 90, 92), 'borda': QColor(0, 0, 0, 25)}


ICONES = {'wifi': ['network-wireless-symbolic', 'network-wireless'],
          'bt': ['bluetooth-symbolic', 'preferences-system-bluetooth', 'bluetooth'],
          'aviao': ['airplane-mode-symbolic', 'network-flightmode-on', 'airplane-mode'],
          'lua': ['weather-clear-night-symbolic', 'notifications-disabled', 'weather-clear-night'],
          'escuro': ['contrast', 'color-mode-invert-text', 'preferences-desktop-color'],
          'cafe': ['caffeine-cup-full', 'system-suspend-inhibited', 'preferences-desktop-screensaver'],
          'sol': ['high-brightness', 'brightness-high', 'video-display-brightness', 'display-brightness-symbolic'],
          'teclado': ['input-keyboard-brightness', 'input-keyboard-symbolic', 'input-keyboard'],
          'som': ['audio-volume-high-symbolic', 'audio-volume-high'],
          'mudo': ['audio-volume-muted-symbolic', 'audio-volume-muted'],
          'play': ['media-playback-start-symbolic', 'media-playback-start'],
          'pausa': ['media-playback-pause-symbolic', 'media-playback-pause'],
          'prox': ['media-skip-forward-symbolic', 'media-skip-forward'],
          'ant': ['media-skip-backward-symbolic', 'media-skip-backward'],
          'captura': ['applets-screenshooter', 'spectacle', 'camera-photo'],
          'calc': ['accessories-calculator', 'org.kde.kcalc'],
          'ajustes': ['preferences-system', 'systemsettings'],
          'cadeado': ['object-locked', 'lock'], 'musica': ['org.kde.elisa', 'audio-x-generic'],
          'ok': ['checkmark', 'dialog-ok-apply', 'object-select-symbolic']}


def icone(nome):
    for n in ICONES.get(nome, [nome]):
        i = QIcon.fromTheme(n)
        if not i.isNull():
            return i
    return QIcon()


def simbolo(nome, cor, tam):
    """Símbolos de uma cor, desenhados aqui (no estilo dos SF Symbols), sem depender do tema de ícones."""
    px = QPixmap(tam, tam)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(tam / 24, tam / 24)
    lapis = QPen(cor, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(lapis)
    p.setBrush(Qt.NoBrush)
    cheio = lambda: (p.setPen(Qt.NoPen), p.setBrush(cor))
    if nome == 'wifi':
        for r in (9.5, 6.2):
            p.drawArc(QRectF(12 - r, 18 - r, 2 * r, 2 * r), 45 * 16, 90 * 16)
        p.drawArc(QRectF(12 - 13, 18 - 13, 26, 26), 45 * 16, 90 * 16)
        cheio()
        p.drawEllipse(QPointF(12, 18), 1.8, 1.8)
    elif nome == 'bt':
        cam = QPainterPath()
        cam.moveTo(7, 7.5); cam.lineTo(16.5, 16); cam.lineTo(12, 20.5); cam.lineTo(12, 3.5)
        cam.lineTo(16.5, 8); cam.lineTo(7, 16.5)
        p.drawPath(cam)
    elif nome == 'aviao':
        cheio()
        cam = QPainterPath()
        cam.moveTo(12, 2.5); cam.cubicTo(13.2, 2.5, 13.4, 4, 13.4, 5.5); cam.lineTo(13.4, 9.5); cam.lineTo(21, 14)
        cam.lineTo(21, 16); cam.lineTo(13.4, 13.6); cam.lineTo(13.2, 18.4); cam.lineTo(15.8, 20.3); cam.lineTo(15.8, 21.6)
        cam.lineTo(12, 20.6); cam.lineTo(8.2, 21.6); cam.lineTo(8.2, 20.3); cam.lineTo(10.8, 18.4); cam.lineTo(10.6, 13.6)
        cam.lineTo(3, 16); cam.lineTo(3, 14); cam.lineTo(10.6, 9.5); cam.lineTo(10.6, 5.5); cam.cubicTo(10.6, 4, 10.8, 2.5, 12, 2.5)
        p.drawPath(cam)
    elif nome == 'lua':
        cheio()
        a = QPainterPath(); a.addEllipse(QRectF(3.5, 3.5, 17, 17))
        b = QPainterPath(); b.addEllipse(QRectF(9, 0.5, 15, 15))
        p.drawPath(a.subtracted(b))
    elif nome == 'escuro':
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        cheio()
        cam = QPainterPath(); cam.moveTo(12, 3.5); cam.arcTo(QRectF(3.5, 3.5, 17, 17), 90, 180); cam.closeSubpath()
        p.drawPath(cam)
    elif nome == 'palco':                 # Stage Manager: o palco e três miniaturas à esquerda
        p.drawRoundedRect(QRectF(8.5, 5, 12.5, 14), 2.2, 2.2)
        cheio()
        for y in (5, 10.5, 16):
            p.drawRoundedRect(QRectF(3, y, 3.6, 3), 0.8, 0.8)
    elif nome == 'cafe':
        p.drawRoundedRect(QRectF(4, 9, 12, 10), 2.5, 2.5)
        p.drawArc(QRectF(13.5, 10.5, 6, 6), -90 * 16, 180 * 16)
        for x in (7.5, 11.5):
            p.drawLine(QPointF(x, 3.5), QPointF(x, 6))
    elif nome == 'sol':
        cheio()
        p.drawEllipse(QPointF(12, 12), 4.2, 4.2)
        p.setPen(lapis)
        import math
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(12 + 7 * math.cos(a), 12 + 7 * math.sin(a)),
                       QPointF(12 + 9.5 * math.cos(a), 12 + 9.5 * math.sin(a)))
    elif nome == 'nightshift':      # sol com a metade cheia, como o símbolo do Night Shift
        import math
        p.setPen(QPen(cor, 1.8))
        p.drawEllipse(QPointF(12, 12), 4.6, 4.6)
        cheio()
        cam = QPainterPath(); cam.moveTo(12, 7.4); cam.arcTo(QRectF(7.4, 7.4, 9.2, 9.2), 90, 180); cam.closeSubpath()
        p.drawPath(cam)
        p.setPen(lapis)
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(12 + 7.4 * math.cos(a), 12 + 7.4 * math.sin(a)),
                       QPointF(12 + 9.6 * math.cos(a), 12 + 9.6 * math.sin(a)))
    elif nome == 'teclado':
        p.setPen(QPen(cor, 1.6))
        p.drawRoundedRect(QRectF(2.5, 7, 19, 12), 2.5, 2.5)
        cheio()
        for y in (10, 13):
            for x in (5.5, 8.8, 12.1, 15.4, 18.5):
                p.drawRect(QRectF(x - 0.9, y - 0.9, 1.8, 1.8))
        p.drawRoundedRect(QRectF(8, 15.4, 8, 1.8), 0.9, 0.9)
    elif nome in ('som', 'mudo'):
        cheio()
        cam = QPainterPath(); cam.moveTo(3, 9); cam.lineTo(7, 9); cam.lineTo(12, 4.5); cam.lineTo(12, 19.5)
        cam.lineTo(7, 15); cam.lineTo(3, 15); cam.closeSubpath()
        p.drawPath(cam)
        p.setPen(lapis)
        p.setBrush(Qt.NoBrush)
        if nome == 'som':
            p.drawArc(QRectF(10, 8, 8, 8), -60 * 16, 120 * 16)
            p.drawArc(QRectF(9, 4.5, 13, 15), -60 * 16, 120 * 16)
        else:
            p.drawLine(QPointF(15, 9), QPointF(21, 15)); p.drawLine(QPointF(21, 9), QPointF(15, 15))
    elif nome == 'play':
        cheio()
        p.drawPolygon(QPolygonF([QPointF(7, 4), QPointF(20, 12), QPointF(7, 20)]))
    elif nome == 'pausa':
        cheio()
        p.drawRoundedRect(QRectF(6, 4, 4, 16), 1, 1); p.drawRoundedRect(QRectF(14, 4, 4, 16), 1, 1)
    elif nome in ('prox', 'ant'):
        cheio()
        if nome == 'ant':
            p.translate(24, 0); p.scale(-1, 1)
        p.drawPolygon(QPolygonF([QPointF(2, 6), QPointF(11, 12), QPointF(2, 18)]))
        p.drawPolygon(QPolygonF([QPointF(11, 6), QPointF(20, 12), QPointF(11, 18)]))
        p.drawRect(QRectF(20, 6, 2.2, 12))
    elif nome == 'cadeado':
        p.drawArc(QRectF(7.5, 3, 9, 10), 0, 180 * 16)
        p.drawLine(QPointF(7.5, 8), QPointF(7.5, 11)); p.drawLine(QPointF(16.5, 8), QPointF(16.5, 11))
        cheio()
        p.drawRoundedRect(QRectF(5, 11, 14, 10), 2, 2)
    else:
        p.end()
        return None
    p.end()
    return px


def tingido(nome, cor, tam):
    """Ícone de uma cor só (como os símbolos do macOS)."""
    s = simbolo(nome, cor, tam)
    if s is not None:
        return s
    px = icone(nome).pixmap(tam, tam)
    if px.isNull():
        px = QPixmap(tam, tam)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setPen(QPen(cor, 1.6))
        p.drawEllipse(QRectF(3, 3, tam - 6, tam - 6))
        p.end()
        return px
    p = QPainter(px)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(px.rect(), cor)
    p.end()
    return px


# ---------------------------------------------------------------- peças
class Modulo(QWidget):
    """Retângulo arredondado de fundo, como os blocos da Central de Controle."""
    clicado = pyqtSignal()

    def __init__(self, raio=14):
        super().__init__()
        self.raio = raio
        self.clicavel = False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        caminho = QPainterPath()
        caminho.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.raio, self.raio)
        p.fillPath(caminho, c['modulo'])
        p.setPen(QPen(c['borda'], 1))
        p.drawPath(caminho)

    def mousePressEvent(self, e):
        e.accept()             # o clique é deste bloco: não sobe para o painel (que leria como "fora")

    def mouseReleaseEvent(self, e):
        if self.clicavel and self.rect().contains(e.pos()):
            self.clicado.emit()


class Interruptor(QWidget):
    """Círculo (azul quando ligado) + nome + estado. Clicar no círculo liga/desliga; no texto, abre detalhes."""
    alternado = pyqtSignal(bool)
    detalhes = pyqtSignal()

    def __init__(self, chave, nome, icone_nome, circulo=30, vertical=False):
        super().__init__()
        self.chave, self.nome, self.icone_nome = chave, nome, icone_nome
        self.ligado = False
        self.sub = ''
        self.circulo = circulo
        self.vertical = vertical
        self.desativado = False
        self.setMinimumHeight(circulo + (30 if vertical else 6))
        self.setCursor(Qt.PointingHandCursor)

    def ret_circulo(self):
        if self.vertical:
            return QRectF((self.width() - self.circulo) / 2, 6, self.circulo, self.circulo)
        return QRectF(0, (self.height() - self.circulo) / 2, self.circulo, self.circulo)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        r = self.ret_circulo()
        p.setPen(Qt.NoPen)
        p.setBrush(AZUL if self.ligado else c['circulo'])
        p.drawEllipse(r)
        t = int(self.circulo * 0.55)
        cor = QColor(255, 255, 255) if self.ligado else c['texto']
        if self.desativado:
            cor.setAlpha(90)
        p.drawPixmap(QRectF(r.center().x() - t / 2, r.center().y() - t / 2, t, t).toRect(),
                     tingido(self.icone_nome, cor, t))
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setBold(True)
        if self.vertical:
            f.setPixelSize(10)
            f.setBold(False)
            p.setFont(f)
            p.setPen(c['texto'])
            p.drawText(QRectF(0, r.bottom() + 3, self.width(), 26), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                       self.nome)
            return
        p.setFont(f)
        p.setPen(c['texto'])
        x = r.right() + 8
        fm = QFontMetrics(f)
        if self.sub:
            p.drawText(QRectF(x, r.top() - 1, self.width() - x, 16), Qt.AlignLeft | Qt.AlignVCenter, self.nome)
            f.setBold(False)
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(c['sub'])
            sub = QFontMetrics(f).elidedText(self.sub, Qt.ElideRight, int(self.width() - x))
            p.drawText(QRectF(x, r.top() + 14, self.width() - x, 16), Qt.AlignLeft | Qt.AlignVCenter, sub)
        else:
            p.drawText(QRectF(x, r.top(), self.width() - x, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(self.nome, Qt.ElideRight, int(self.width() - x)))

    def mouseReleaseEvent(self, e):
        if not self.rect().contains(e.pos()) or self.desativado:
            return
        if self.ret_circulo().adjusted(-4, -4, 4, 4).contains(QPointF(e.pos())) or self.vertical:
            self.ligado = not self.ligado
            self.update()
            self.alternado.emit(self.ligado)
        else:
            self.detalhes.emit()


class Barra(QWidget):
    """Controle deslizante grosso, com o ícone dentro, como o de Tela e Som do macOS."""
    mudou = pyqtSignal(int)
    icone_clicado = pyqtSignal()

    def __init__(self, icone_nome):
        super().__init__()
        self.icone_nome = icone_nome
        self.valor = 50
        self.setFixedHeight(24)
        self.arrastando = False

    def definir(self, v):
        if not self.arrastando and v is not None:
            self.valor = max(0, min(100, int(v)))
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        h = r.height()
        trilho = QPainterPath()
        trilho.addRoundedRect(r, h / 2, h / 2)
        p.fillPath(trilho, c['trilho'])
        w = h + (r.width() - h) * self.valor / 100
        cheio = QPainterPath()
        cheio.addRoundedRect(QRectF(r.left(), r.top(), w, h), h / 2, h / 2)
        p.fillPath(cheio, c['cheio'])
        p.setPen(QPen(QColor(0, 0, 0, 30), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(r.left() + w - h, r.top(), h, h))
        t = 14
        p.drawPixmap(QRect(int(r.left() + 6), int(r.top() + (h - t) / 2), t, t),
                     tingido(self.icone_nome, c['icone_cheio'], t))

    def _de_x(self, x):
        h = self.height()
        return round(max(0, min(100, (x - h / 2) / max(1, self.width() - h) * 100)))

    def mousePressEvent(self, e):
        if e.pos().x() < 26 and self.icone_nome in ('som', 'mudo'):
            self.icone_clicado.emit()
            return
        self.arrastando = True
        self._mover(e.pos().x())

    def mouseMoveEvent(self, e):
        if self.arrastando:
            self._mover(e.pos().x())

    def mouseReleaseEvent(self, e):
        if self.arrastando:
            self.arrastando = False
            self.mudou.emit(self.valor)

    def wheelEvent(self, e):
        passo = 5 if e.angleDelta().y() > 0 else -5
        self.valor = max(0, min(100, self.valor + passo))
        self.update()
        self.mudou.emit(self.valor)

    def _mover(self, x):
        v = self._de_x(x)
        if v != self.valor:
            self.valor = v
            self.update()
            self.mudou.emit(v)


class Rotulo(QLabel):
    def __init__(self, texto='', tam=12, negrito=False, sub=False):
        super().__init__(texto)
        self.tam, self.negrito, self.sub = tam, negrito, sub
        self._estilo()

    def _estilo(self):
        c = cores()['sub' if self.sub else 'texto']
        self.setStyleSheet(f'color: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()}); font-size: {self.tam}px;'
                           f'font-weight: {"600" if self.negrito else "400"}; background: transparent;')


class Botao(QWidget):
    clicado = pyqtSignal()

    def __init__(self, icone_nome, tam=26, colorido=False, dica=''):
        super().__init__()
        self.icone_nome, self.tam, self.colorido = icone_nome, tam, colorido
        self.setFixedSize(tam + 8, tam + 8)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(dica)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRect(4, 4, self.tam, self.tam)
        if not self.isEnabled():
            p.setOpacity(0.35)
        if self.colorido:
            p.drawPixmap(r, icone(self.icone_nome).pixmap(self.tam, self.tam))
        else:
            p.drawPixmap(r, tingido(self.icone_nome, cores()['texto'], self.tam))

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()):
            self.clicado.emit()


# ---------------------------------------------------------------- o painel
class Central(QWidget):
    def __init__(self, sistema=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle('Central de Controle')
        self.sis = sistema or Sistema()
        self.pagina = 'principal'
        self.player = None
        self.rede_net = QNetworkAccessManager(self)
        self.capa_url = ''
        self.setFixedWidth(LARGURA)
        self.atraso_brilho = QTimer(self, singleShot=True, interval=60)
        self.atraso_brilho.timeout.connect(lambda: self.sis.set_brilho(self.tela.valor))
        self.atraso_teclado = QTimer(self, singleShot=True, interval=60)
        self.atraso_teclado.timeout.connect(lambda: self.sis.set_teclado(self.tecl.valor))
        self.atraso_som = QTimer(self, singleShot=True, interval=40)
        self.atraso_som.timeout.connect(lambda: self.sis.set_volume(self.som.valor))
        self.relogio = QTimer(self, interval=2000)
        self.relogio.timeout.connect(self.atualizar_midia)
        self._montar()

    # ---------- montagem
    def _montar(self):
        self.raiz = QVBoxLayout(self)
        self.raiz.setContentsMargins(10, 10, 10, 10)
        self.raiz.setSpacing(8)
        self.principal = QWidget()
        v = QVBoxLayout(self.principal)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        # linha 1: conectividade | Não Perturbe + dois quadrados
        l1 = QHBoxLayout()
        l1.setSpacing(8)
        con = Modulo()
        cv = QVBoxLayout(con)
        cv.setContentsMargins(10, 10, 8, 10)
        cv.setSpacing(6)
        self.wifi = Interruptor('wifi', 'Wi-Fi', 'wifi')
        self.bt = Interruptor('bt', 'Bluetooth', 'bt')
        self.aviao = Interruptor('aviao', 'Modo Avião', 'aviao')
        for w in (self.wifi, self.bt, self.aviao):
            cv.addWidget(w)
        self.wifi.alternado.connect(lambda v: self._fazer(self.sis.set_wifi, v))
        self.wifi.detalhes.connect(lambda: self.abrir_pagina('wifi'))
        self.bt.alternado.connect(lambda v: self._fazer(self.sis.set_bt, v))
        self.bt.detalhes.connect(lambda: self.abrir_pagina('bt'))
        self.aviao.alternado.connect(self.mudar_aviao)
        l1.addWidget(con, 1)
        dir_ = QVBoxLayout()
        dir_.setSpacing(8)
        np_mod = Modulo()
        nh = QHBoxLayout(np_mod)
        nh.setContentsMargins(10, 6, 8, 6)
        self.np = Interruptor('np', 'Não Perturbe', 'lua')
        self.np.alternado.connect(lambda v: self._fazer(self.sis.set_nao_perturbe, v))
        nh.addWidget(self.np)
        dir_.addWidget(np_mod)
        qd = QHBoxLayout()
        qd.setSpacing(8)
        self.escuro = Interruptor('escuro', 'Modo Escuro', 'escuro', 28, vertical=True)
        self.escuro.alternado.connect(lambda v: self._fazer(self.sis.set_escuro, v))
        self.acordado = Interruptor('acordado', 'Manter Acordado', 'cafe', 28, vertical=True)
        self.acordado.alternado.connect(lambda v: self._fazer(self.sis.set_acordado, v))
        for w in (self.escuro, self.acordado):
            m = Modulo()
            mv = QVBoxLayout(m)
            mv.setContentsMargins(2, 2, 2, 4)
            mv.addWidget(w)
            qd.addWidget(m)
        dir_.addLayout(qd)
        l1.addLayout(dir_, 1)
        v.addLayout(l1)
        # Palco (Stage Manager), um módulo pequeno como no Mac
        try:
            import marca
            nome_palco = marca.nome('stagemanager', 'Palco')
        except ImportError:
            nome_palco = 'Palco'
        self.mod_palco = Modulo()
        ph = QHBoxLayout(self.mod_palco)
        ph.setContentsMargins(10, 6, 8, 6)
        self.palco = Interruptor('palco', nome_palco, 'palco')
        self.palco.alternado.connect(lambda v: self._fazer(getattr(self.sis, 'set_palco', lambda _: None), v))
        ph.addWidget(self.palco)
        l2 = QHBoxLayout()
        l2.setSpacing(8)
        l2.addWidget(self.mod_palco, 1)
        l2.addStretch(1)
        v.addLayout(l2)
        # Tela, Teclado, Som
        self.tela, self.mod_tela = self._deslizante('Tela', 'sol')
        self.tela.mudou.connect(lambda _: self.atraso_brilho.start())
        self.ns = Interruptor('ns', '', 'nightshift', 22)      # Night Shift, à direita do título "Tela"
        self.ns.setFixedWidth(26)
        self.ns.setToolTip('Night Shift')
        self.ns.alternado.connect(lambda v: self._fazer(getattr(self.sis, 'set_night_shift', lambda _: None), v))
        self.mod_tela.cabecalho.addWidget(self.ns)
        self.tecl, self.mod_tecl = self._deslizante('Teclado', 'teclado')
        self.tecl.mudou.connect(lambda _: self.atraso_teclado.start())
        self.som, self.mod_som = self._deslizante('Som', 'som')
        self.som.mudou.connect(self._mudou_som)
        self.som.icone_clicado.connect(self.alternar_mudo)
        for m in (self.mod_tela, self.mod_tecl, self.mod_som):
            v.addWidget(m)
        # Em Reprodução
        self.mod_midia = Modulo()
        mh = QHBoxLayout(self.mod_midia)
        mh.setContentsMargins(10, 8, 8, 8)
        mh.setSpacing(10)
        self.capa = QLabel()
        self.capa.setFixedSize(40, 40)
        self.capa.setAlignment(Qt.AlignCenter)
        mh.addWidget(self.capa)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        self.titulo = Rotulo('Não Reproduzindo', 12, True)
        self.artista = Rotulo('', 11, sub=True)
        for w in (self.titulo, self.artista):
            w.setMinimumWidth(10)
            tv.addWidget(w)
        mh.addLayout(tv, 1)
        self.b_ant = Botao('ant', 18, dica='Anterior')
        self.b_play = Botao('play', 22, dica='Reproduzir/Pausar')
        self.b_prox = Botao('prox', 18, dica='Próxima')
        self.b_ant.clicado.connect(lambda: self._midia('Previous'))
        self.b_play.clicado.connect(lambda: self._midia('PlayPause'))
        self.b_prox.clicado.connect(lambda: self._midia('Next'))
        for b in (self.b_ant, self.b_play, self.b_prox):
            mh.addWidget(b)
        v.addWidget(self.mod_midia)
        # atalhos
        l3 = QHBoxLayout()
        l3.setSpacing(8)
        self.atalhos = {}
        for k, nome, cmd in (('captura', 'Captura de Tela', ['macbook-captura', '--barra']),
                             ('calc', 'Calculadora', ['macbook-calculadora']),
                             ('ajustes', 'Ajustes do Sistema', ['systemsettings'])):
            m = Modulo()
            m.clicavel = True
            m.setCursor(Qt.PointingHandCursor)
            m.setToolTip(nome)
            m.setFixedHeight(46)
            h = QHBoxLayout(m)
            h.setContentsMargins(0, 0, 0, 0)
            b = Botao(k, 28, colorido=True, dica=nome)
            b.clicado.connect(m.clicado.emit)
            h.addWidget(b, 0, Qt.AlignCenter)
            m.clicado.connect(lambda cmd=cmd: self.lancar(cmd))
            self.atalhos[k] = m
            l3.addWidget(m)
        v.addLayout(l3)
        self.raiz.addWidget(self.principal)
        # página de detalhes (Wi-Fi ou Bluetooth)
        self.detalhe = Modulo()
        dv = QVBoxLayout(self.detalhe)
        dv.setContentsMargins(12, 10, 12, 10)
        dv.setSpacing(4)
        cab = QHBoxLayout()
        self.det_titulo = Rotulo('', 13, True)
        cab.addWidget(self.det_titulo, 1)
        self.det_chave = Interruptor('det', '', 'wifi', 22)
        self.det_chave.setFixedWidth(26)
        self.det_chave.alternado.connect(self._alternar_detalhe)
        cab.addWidget(self.det_chave)
        dv.addLayout(cab)
        self.det_sub = Rotulo('', 11, sub=True)
        dv.addWidget(self.det_sub)
        self.lista = QWidget()
        self.lista_l = QVBoxLayout(self.lista)
        self.lista_l.setContentsMargins(0, 4, 0, 4)
        self.lista_l.setSpacing(0)
        rol = QScrollArea()
        rol.setWidget(self.lista)
        rol.setWidgetResizable(True)
        rol.setFrameShape(QScrollArea.NoFrame)
        rol.setStyleSheet('background: transparent;')
        rol.viewport().setAutoFillBackground(False)
        self.lista.setAutoFillBackground(False)
        self.rolagem = rol
        dv.addWidget(rol)
        self.det_ajustes = Rotulo('', 12)
        self.det_ajustes.setCursor(Qt.PointingHandCursor)
        self.det_ajustes.mouseReleaseEvent = lambda e: self._ajustes_detalhe()
        dv.addWidget(self.det_ajustes)
        self.detalhe.hide()
        self.raiz.addWidget(self.detalhe)

    def _deslizante(self, nome, ic):
        m = Modulo()
        v = QVBoxLayout(m)
        v.setContentsMargins(12, 8, 12, 10)
        v.setSpacing(6)
        cab = QHBoxLayout()
        cab.setContentsMargins(0, 0, 0, 0)
        cab.addWidget(Rotulo(nome, 12, True), 1)
        v.addLayout(cab)
        m.cabecalho = cab
        b = Barra(ic)
        v.addWidget(b)
        return b, m

    # ---------- estado
    def ler_estado(self):
        s = self.sis
        ligado, rede = s.wifi()
        self.wifi.ligado = ligado
        self.wifi.sub = rede if ligado and rede else ('Ligado' if ligado else 'Desligado')
        bt, quem = s.bt()
        self.bt.desativado = bt is None
        self.bt.ligado = bool(bt)
        self.bt.sub = 'Indisponível' if bt is None else (quem or ('Ligado' if bt else 'Desligado'))
        self.aviao.ligado = not ligado and not bt
        self.aviao.sub = 'Ligado' if self.aviao.ligado else ''
        self.np.ligado = s.nao_perturbe()
        self.np.sub = 'Ligado' if self.np.ligado else ''
        self.escuro.ligado = s.escuro()
        self.acordado.ligado = s.acordado()
        pl = getattr(s, 'palco', lambda: None)()
        self.mod_palco.setVisible(pl is not None)
        self.palco.ligado = bool(pl)
        self.palco.sub = 'Ligado' if pl else ''
        b = s.brilho()
        ns = getattr(s, 'night_shift', lambda: None)()
        self.ns.setVisible(ns is not None)
        self.ns.ligado = bool(ns)
        self.tela.setVisible(b is not None)
        self.mod_tela.setVisible(b is not None or ns is not None)
        self.tela.definir(b)
        t = s.teclado()
        self.mod_tecl.setVisible(t is not None)
        self.tecl.definir(t)
        vol, mudo = s.volume()
        self.mod_som.setVisible(vol is not None)
        self.som.definir(0 if mudo else vol)
        self.som.icone_nome = 'mudo' if mudo or not vol else 'som'
        self.mudo = mudo
        self.atualizar_midia()
        for w in self.findChildren(QWidget):
            if isinstance(w, Rotulo):
                w._estilo()
            w.update()

    def atualizar_midia(self):
        d = self.sis.tocando()
        self.player = d
        if not d:
            self.titulo.setText('Não Reproduzindo')
            self.artista.setText('')
            self.capa.setPixmap(icone('musica').pixmap(34, 34))
            self.capa_url = ''
            for b in (self.b_ant, self.b_play, self.b_prox):
                b.setEnabled(False)
            self.b_play.icone_nome = 'play'
            self.b_play.update()
            return
        for b in (self.b_ant, self.b_play, self.b_prox):
            b.setEnabled(True)
        fm = QFontMetrics(self.titulo.font())
        self.titulo.setText(fm.elidedText(d['titulo'], Qt.ElideRight, 150))
        self.artista.setText(fm.elidedText(d['artista'] or d['app'], Qt.ElideRight, 150))
        self.b_play.icone_nome = 'pausa' if d['tocando'] else 'play'
        self.b_play.update()
        if d['capa'] != self.capa_url:
            self.capa_url = d['capa']
            self._carregar_capa(d['capa'])

    def _carregar_capa(self, url):
        def pôr(img):
            if img.isNull():
                self.capa.setPixmap(icone('musica').pixmap(34, 34))
                return
            px = QPixmap.fromImage(img.scaled(40, 40, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            arred = QPixmap(40, 40)
            arred.fill(Qt.transparent)
            p = QPainter(arred)
            p.setRenderHint(QPainter.Antialiasing)
            cam = QPainterPath()
            cam.addRoundedRect(QRectF(0, 0, 40, 40), 7, 7)
            p.setClipPath(cam)
            p.drawPixmap(0, 0, px)
            p.end()
            self.capa.setPixmap(arred)
        if url.startswith('file://'):
            pôr(QImage(QUrl(url).toLocalFile()))
        elif url.startswith('http'):
            r = self.rede_net.get(QNetworkRequest(QUrl(url)))
            r.finished.connect(lambda: (pôr(QImage.fromData(r.readAll())), r.deleteLater()))
        else:
            pôr(QImage())

    # ---------- ações
    def _fazer(self, f, v):
        f(v)
        QTimer.singleShot(400, self.ler_estado)

    def mudar_aviao(self, v):
        self.sis.set_wifi(not v)
        if self.bt.ligado or not v:
            if not self.bt.desativado:
                self.sis.set_bt(not v)
        QTimer.singleShot(400, self.ler_estado)

    def _mudou_som(self, v):
        self.som.icone_nome = 'som' if v else 'mudo'
        self.atraso_som.start()

    def alternar_mudo(self):
        self.mudo = not self.mudo
        self.sis.set_mudo(self.mudo)
        self.som.icone_nome = 'mudo' if self.mudo else 'som'
        self.som.definir(0 if self.mudo else (self.sis.volume()[0] or 0))
        self.som.update()

    def _midia(self, metodo):
        if self.player:
            self.sis.controlar(self.player['id'], metodo)
            QTimer.singleShot(300, self.atualizar_midia)

    def lancar(self, cmd):
        self.esconder()
        self.sis.abrir(cmd)

    # ---------- detalhes
    def abrir_pagina(self, qual):
        self.pagina = qual
        self.principal.hide()
        self.detalhe.show()
        self.det_chave.icone_nome = qual
        self._encher_detalhe()
        if qual == 'wifi' and hasattr(self.sis, 'buscar_redes'):      # mostra as já vistas e busca novas
            self.sis.buscar_redes()
            QTimer.singleShot(3500, lambda: self.pagina == 'wifi' and self.isVisible() and self._encher_detalhe())
        self.adjustSize()
        self._posicionar()

    def voltar(self):
        self.pagina = 'principal'
        self.detalhe.hide()
        self.principal.show()
        self.adjustSize()
        self._posicionar()

    def _limpar_lista(self):
        while self.lista_l.count():
            w = self.lista_l.takeAt(0).widget()
            if w:
                w.deleteLater()

    def _item(self, texto, marcado, icone_dir, acao, sub=''):
        w = Modulo(6)
        w.clicavel = True
        w.setCursor(Qt.PointingHandCursor)
        w.paintEvent = lambda e, w=w: None
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 5, 2, 5)
        circ = QLabel()
        circ.setFixedSize(22, 22)
        px = QPixmap(22, 22)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(AZUL if marcado else cores()['circulo'])
        p.drawEllipse(QRectF(0, 0, 22, 22))
        p.drawPixmap(4, 4, tingido(self.pagina, QColor(255, 255, 255) if marcado else cores()['texto'], 14))
        p.end()
        circ.setPixmap(px)
        h.addWidget(circ)
        r = Rotulo(texto, 12)
        h.addWidget(r, 1)
        if sub:
            h.addWidget(Rotulo(sub, 11, sub=True))
        if icone_dir:
            ic = QLabel()
            ic.setPixmap(tingido(icone_dir, cores()['sub'], 12))
            h.addWidget(ic)
        w.clicado.connect(acao)
        w.texto = texto
        self.lista_l.addWidget(w)
        return w

    def _encher_detalhe(self):
        if self.pagina not in ('wifi', 'bt'):
            return
        self._limpar_lista()
        if self.pagina == 'wifi':
            ligado, rede = self.sis.wifi()
            self.det_titulo.setText('Wi-Fi')
            self.det_chave.ligado = ligado
            self.det_ajustes.setText('Ajustes de Wi-Fi…')
            if not ligado:
                self.det_sub.setText('Desligado')
                return
            self.det_sub.setText('Redes Conhecidas' if rede else 'Outras Redes')
            for r in sorted(self.sis.redes(), key=lambda r: (not r['ativa'], -r['sinal'])):
                self._item(r['ssid'], r['ativa'], 'cadeado' if r['segura'] else '',
                           lambda r=r: self.escolher_rede(r))
        else:
            ligado, _ = self.sis.bt()
            self.det_titulo.setText('Bluetooth')
            self.det_chave.ligado = bool(ligado)
            self.det_ajustes.setText('Ajustes de Bluetooth…')
            if not ligado:
                self.det_sub.setText('Desligado' if ligado is False else 'Indisponível')
                return
            ds = self.sis.bt_dispositivos()
            self.det_sub.setText('Dispositivos' if ds else 'Nenhum dispositivo emparelhado')
            for d in ds:
                self._item(d['nome'], d['conectado'], '', lambda d=d: self._bt_alternar(d),
                           'Conectado' if d['conectado'] else '')
        self.lista.adjustSize()
        n = self.lista_l.count()
        self.rolagem.setFixedHeight(min(320, n * 34 + 8) if n else 0)
        self.rolagem.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if n * 34 + 8 > 320 else Qt.ScrollBarAlwaysOff)

    def _alternar_detalhe(self, v):
        (self.sis.set_wifi if self.pagina == 'wifi' else self.sis.set_bt)(v)
        QTimer.singleShot(500, self._encher_detalhe)

    def escolher_rede(self, r):
        if r['ativa']:
            return
        senha = None
        if r['segura'] and r['ssid'] not in self.sis.salvas():
            self.pedindo_senha = True
            senha, ok = QInputDialog.getText(self, 'Wi-Fi', f'A rede “{r["ssid"]}” precisa de uma senha.',
                                             QLineEdit.Password)
            self.pedindo_senha = False
            if not ok:
                return
        self.det_sub.setText(f'Conectando a {r["ssid"]}…')
        QApplication.processEvents()
        ok = self.sis.conectar(r['ssid'], senha)
        self.det_sub.setText('' if ok else f'Não foi possível conectar a {r["ssid"]}.')
        self._encher_detalhe()
        if not ok:
            self.det_sub.setText(f'Não foi possível conectar a {r["ssid"]}.')

    def _bt_alternar(self, d):
        self.sis.bt_conectar(d['mac'], not d['conectado'])
        QTimer.singleShot(800, self._encher_detalhe)

    def _ajustes_detalhe(self):
        self.lancar(['systemsettings', 'kcm_networkmanagement' if self.pagina == 'wifi' else 'kcm_bluetooth'])

    # ---------- janela
    def _posicionar(self):
        tela = QApplication.primaryScreen().geometry()
        self.move(tela.right() - self.width() - 6, tela.top() + ALTURA_BARRA + 6)

    def mostrar(self):
        if self.pagina != 'principal':
            self.voltar()
        self.ler_estado()
        self.adjustSize()
        self._posicionar()
        self.teve_foco = False
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(80, self._forcar_foco)
        self._fora_da_dock()
        self._desfocar_fundo()
        self.relogio.start()

    def esconder(self, por_foco=False):
        self.relogio.stop()
        self.hide()
        self.escondido_por_foco = time.monotonic() if por_foco else 0

    def alternar(self):
        if self.isVisible():
            self.esconder()
        elif time.monotonic() - getattr(self, 'escondido_por_foco', 0) < 0.4:
            # o clique no ícone da barra tirou o foco e já fechou o painel: esse clique era para fechar
            self.escondido_por_foco = 0
        else:
            self.mostrar()

    def _fora_da_dock(self):
        if QApplication.platformName() == 'xcb' and shutil.which('wmctrl'):
            QProcess.startDetached('wmctrl', ['-i', '-r', hex(int(self.winId())), '-b', 'add,skip_taskbar,skip_pager'])

    def _forcar_foco(self):
        # pedido vindo do ícone da barra: o KWin respeita o _NET_ACTIVE_WINDOW enviado pelo wmctrl
        if self.isVisible() and not self.isActiveWindow() and QApplication.platformName() == 'xcb' and shutil.which('wmctrl'):
            QProcess.startDetached('wmctrl', ['-ia', hex(int(self.winId()))])

    def _desfocar_fundo(self):
        """Vidro do KWin por trás do painel (propriedade X11 do efeito Desfoque)."""
        if QApplication.platformName() != 'xcb' or not shutil.which('xprop'):
            return
        QProcess.startDetached('xprop', ['-id', str(int(self.winId())), '-f', '_KDE_NET_WM_BLUR_BEHIND_REGION',
                                         '32c', '-set', '_KDE_NET_WM_BLUR_BEHIND_REGION', '0'])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        p.fillPath(cam, c['fundo'])
        p.setPen(QPen(c['borda'], 1))
        p.drawPath(cam)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.pagina != 'principal':
                self.voltar()
            else:
                self.esconder()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if self.pagina != 'principal' and not self.detalhe.geometry().contains(e.pos()):
            self.voltar()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.teve_foco = True
        # só fecha ao perder o foco se chegou a tê-lo (o KWin pode abrir a janela sem foco)
        elif e.type() == QEvent.ActivationChange and getattr(self, 'teve_foco', False) and self.isVisible() \
                and not getattr(self, 'pedindo_senha', False) and not os.environ.get('MACBOOK_CENTRAL_FIXA'):
            QTimer.singleShot(120, lambda: None if self.isActiveWindow() else self.esconder(True))
        super().changeEvent(e)


def main():
    if '--version' in sys.argv:
        print(f'macbook-central {__version__}')
        return
    residente = '--residente' in sys.argv
    s = QLocalSocket()
    s.connectToServer(SERVIDOR)
    if s.waitForConnected(300):
        if not residente:
            s.write(b'alternar')
            s.flush()
            s.waitForBytesWritten(300)
        return
    for k, v in (('XDG_CURRENT_DESKTOP', 'KDE'), ('KDE_FULL_SESSION', 'true'), ('KDE_SESSION_VERSION', '5')):
        os.environ.setdefault(k, v)          # tema de ícones e cores do KDE mesmo se aberto fora da sessão
    app = QApplication(sys.argv)
    __import__('importlib.util').util.find_spec('macmenu') and __import__('macmenu').instalar(app)  # menu de texto do Mac
    app.setApplicationName('Central de Controle')
    app.setDesktopFileName('macbook-central')
    app.setQuitOnLastWindowClosed(False)
    c = Central()
    QLocalServer.removeServer(SERVIDOR)
    srv = QLocalServer()
    srv.listen(SERVIDOR)

    def nova():
        con = srv.nextPendingConnection()
        con.readyRead.connect(lambda: (con.readAll(), c.alternar()))
    srv.newConnection.connect(nova)
    if not residente:
        QTimer.singleShot(0, c.mostrar)
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
