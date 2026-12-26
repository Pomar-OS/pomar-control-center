#!/usr/bin/env python3
"""Central de Controle, como no macOS Tahoe: o ícone de dois interruptores na barra superior abre o painel.

O painel é uma grade de 4 colunas com controles de tamanhos diferentes (pequeno 1×1, médio 2×1, grande 2×2 e
largo 4×1), na ordem padrão do macOS: Conectividade (Wi-Fi e Bluetooth), Em Reprodução, Foco, Stage Manager,
Espelhamento de Tela, Tela, Som e, no MacBook, o Brilho do Teclado. "Editar Controles" (embaixo) abre a galeria:
acrescentar, tirar (−), mudar o tamanho (canto) e arrastar para reordenar. A escolha fica em
~/.config/macbook-central.json.

Clicar no círculo liga e desliga; clicar no nome (ou na seta ›, ou com o botão direito) abre os detalhes: redes,
dispositivos Bluetooth, modos de Foco com duração, Tela (brilho, Modo Escuro, Night Shift, telas), Som (volume e
saída), Em Reprodução (capa grande e posição), Espelhamento, Acessibilidade e Bateria.

Indicadores de privacidade: o processo residente vê a cada 2 s se a câmera ou o microfone estão em uso e grava
$XDG_RUNTIME_DIR/macbook-central-privacidade; o ícone da barra mostra o ponto verde (câmera) ou laranja
(microfone) e o painel diz qual app usa.

Fica residente (oculto) para abrir na hora: macbook-central --residente; macbook-central alterna o painel.
Wi-Fi pelo nmcli; Bluetooth pelo bluetoothctl; volume pelo wpctl (PipeWire) e saída pelo macbook-som, se ele
souber (senão wpctl); brilho pelo PowerDevil; Não Perturbe e Manter Acordado pelo kde-inhibit, num serviço do
usuário que dura até você desligar (ou até o fim da duração escolhida).
"""
import ctypes
import glob
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor


def _pedir_ao_residente():
    """Caminho rápido do clique na barra: só avisa o processo residente pelo soquete do QLocalServer
    (/tmp/macbook-central-UID), sem carregar o Qt (que levava uns 300 ms no MacBook)."""
    import socket
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as so:
            so.settimeout(0.3)
            so.connect(os.path.join('/tmp', 'macbook-central-' + str(os.getuid())))
            so.sendall(b'alternar')
        return True
    except OSError:
        return False


if __name__ == '__main__' and len(sys.argv) == 1 and _pedir_ao_residente():
    sys.exit(0)

try:
    import som                        # comum/som.py: sons do sistema (Ajustes ▸ Som)
except ImportError:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comum'))
    try:
        import som
    except ImportError:
        som = None

try:
    import marca
except ImportError:
    marca = None

from PyQt5.QtCore import (QEvent, QMimeData, QPoint, QPointF, QProcess, QRect, QRectF, QSocketNotifier, QTimer,
                          QUrl, Qt, pyqtSignal)
from PyQt5.QtGui import (QColor, QDrag, QFont, QFontMetrics, QIcon, QImage, QLinearGradient, QPainter, QPainterPath,
                         QPalette, QPen, QPixmap, QPolygonF)
from PyQt5.QtNetwork import QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkRequest
from PyQt5.QtWidgets import (QApplication, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QScrollArea,
                             QVBoxLayout, QWidget)

__version__ = '2.0.0'
SERVIDOR = 'macbook-central-' + str(os.getuid())
AZUL = QColor(10, 132, 255)
VERDE = QColor(48, 209, 88)
LARANJA = QColor(255, 159, 10)
VERMELHO = QColor(255, 69, 58)
COLUNAS = 4
CEL = 66                     # lado de uma célula da grade (o controle pequeno é um círculo deste tamanho)
ESP = 10                     # espaço entre células
MARGEM = 12
LARGURA = 2 * MARGEM + COLUNAS * CEL + (COLUNAS - 1) * ESP          # 318
GALERIA = 268                # largura da galeria de controles (Editar Controles)
ALTURA_BARRA = 26
TAMANHOS = {'p': (1, 1), 'm': (2, 1), 'g': (2, 2), 'l': (4, 1)}
NOME_TAMANHO = {'p': 'Pequeno', 'm': 'Médio', 'g': 'Grande', 'l': 'Largo'}
MIME = 'application/x-macbook-central'


def _sai(args, entrada=None, t=4):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, input=entrada)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ''


def nome_marca(chave, padrao):
    try:
        return marca.nome(chave, padrao) if marca else padrao
    except Exception:
        return padrao


def arquivo_config():
    return os.environ.get('MACBOOK_CENTRAL_CONFIG') or os.path.expanduser('~/.config/macbook-central.json')


def arquivo_privacidade():
    return os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/tmp', 'macbook-central-privacidade')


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

    def _segurar(self, nome, v, *o, segundos=None):
        _sai(['systemctl', '--user', 'stop', nome])
        if v:
            dur = [f'--property=RuntimeMaxSec={int(segundos)}'] if segundos else []
            _sai(['systemd-run', '--user', '--collect', '--quiet', '-u', nome, *dur, 'kde-inhibit', *o,
                  'sleep', 'infinity'])

    def nao_perturbe(self):
        return self._unidade('macbook-nao-perturbe')

    def set_nao_perturbe(self, v, segundos=None):
        self._segurar('macbook-nao-perturbe', v, '--notifications', segundos=segundos)

    def acordado(self):
        return self._unidade('macbook-acordado')

    def set_acordado(self, v):
        self._segurar('macbook-acordado', v, '--power', '--screenSaver')

    # Palco (Stage Manager): arquivos/palco, macbook-palco; sem ele o controle não aparece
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

    def saidas(self):
        """Saídas de som [{id, nome, padrao}]. Quem manda é o macbook-som (Ajustes ▸ Som), se souber listar;
        senão a lista do wpctl (a mesma do PipeWire que ele usa)."""
        if shutil.which('macbook-som'):
            c, r = _sai(['macbook-som', 'saidas', '--json'])
            if c == 0:
                try:
                    return [{'id': str(d['id']), 'nome': d['nome'], 'padrao': bool(d.get('padrao'))}
                            for d in json.loads(r)]
                except (ValueError, KeyError, TypeError):
                    pass
        _, a = _sai(['wpctl', 'status'])
        return saidas_do_wpctl(a)

    def set_saida(self, ident):
        if shutil.which('macbook-som') and _sai(['macbook-som', 'saida', str(ident)])[0] == 0:
            return
        _sai(['wpctl', 'set-default', str(ident)])

    # Espelhamento de Tela: as telas externas ligadas (xrandr)
    def telas(self):
        _, a = _sai(['xrandr', '--current'])     # sem sondar as saídas (rápido)
        r, interna = [], None
        for l in a.splitlines():
            m = re.match(r'(\S+) connected( primary)?(?: (\d+)x(\d+)\+(\d+)\+(\d+))?', l)
            if not m:
                continue
            nome = m.group(1)
            d = {'id': nome, 'interna': nome.startswith(('LVDS', 'eDP', 'DSI')), 'pos': (m.group(5), m.group(6)),
                 'ativa': m.group(3) is not None}
            if d['interna']:
                interna = d
            r.append(d)
        for d in r:
            d['espelhada'] = bool(interna and not d['interna'] and d['ativa'] and d['pos'] == interna['pos'])
        return r

    def espelhar(self, saida, v):
        interna = next((t['id'] for t in self.telas() if t['interna']), None)
        if not interna:
            return
        if v:
            _sai(['xrandr', '--output', saida, '--auto', '--same-as', interna], t=10)
        else:
            _sai(['xrandr', '--output', saida, '--auto', '--right-of', interna], t=10)

    # Bateria (/sys/class/power_supply): None sem bateria (como num Mac de mesa: o controle não aparece)
    def bateria(self):
        for d in sorted(glob.glob('/sys/class/power_supply/BAT*')):
            try:
                pct = int(open(os.path.join(d, 'capacity')).read().strip())
                st = open(os.path.join(d, 'status')).read().strip()
            except (OSError, ValueError):
                continue
            return pct, st in ('Charging', 'Full')
        return None

    # Modo de Pouca Energia (power-profiles-daemon): None se não houver
    def pouca_energia(self):
        if not shutil.which('powerprofilesctl'):
            return None
        return _sai(['powerprofilesctl', 'get'])[1].strip() == 'power-saver'

    def set_pouca_energia(self, v):
        _sai(['powerprofilesctl', 'set', 'power-saver' if v else 'balanced'])

    # Gravação de Tela (macbook-captura grava pelo ffmpeg x11grab)
    def gravando(self):
        return _sai(['pgrep', '-u', str(os.getuid()), '-f', 'ffmpeg.*x11grab'])[0] == 0

    # Acessibilidade
    def transparencia_reduzida(self):
        if not shutil.which('macbook-estilo'):
            return None
        return _sai(['macbook-estilo', 'reduzir-transparencia', 'estado'])[1].strip() == 'sim'

    def set_transparencia_reduzida(self, v):
        _sai(['macbook-estilo', 'reduzir-transparencia', 'sim' if v else 'nao'], t=10)

    def _kwin_atalho(self, nome):
        _sai(['qdbus', 'org.kde.kglobalaccel', '/component/kwin', 'org.kde.kglobalaccel.Component.invokeShortcut',
              nome])

    def cores_invertidas(self):
        return os.path.exists(os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/tmp', 'macbook-central-invertido'))

    def set_cores_invertidas(self, v):
        _sai(['qdbus', 'org.kde.KWin', '/Effects', 'org.kde.kwin.Effects.loadEffect', 'invert'])
        self._kwin_atalho('Invert')
        marca_ = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/tmp', 'macbook-central-invertido')
        if v:
            open(marca_, 'w').close()
        elif os.path.exists(marca_):
            os.remove(marca_)

    def zoom(self, mais):
        self._kwin_atalho('view_zoom_in' if mais else 'view_actual_size')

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
                try:
                    pos = int(props.Get('org.mpris.MediaPlayer2.Player', 'Position'))
                except Exception:
                    pos = 0
                art = md.get('xesam:artist', [])
                d = {'id': str(n), 'app': app, 'titulo': str(md.get('xesam:title', '')),
                     'artista': ', '.join(str(a) for a in art) if isinstance(art, (list, tuple)) else str(art),
                     'capa': str(md.get('mpris:artUrl', '')), 'tocando': st == 'Playing',
                     'duracao': int(md.get('mpris:length', 0) or 0), 'posicao': pos,
                     'faixa': str(md.get('mpris:trackid', '/'))}
                if d['titulo'] and (melhor is None or (d['tocando'] and not melhor['tocando'])):
                    melhor = d
            return melhor
        except Exception:
            return None

    def controlar(self, player, metodo, *args):
        try:
            import dbus
            o = dbus.SessionBus().get_object(player, '/org/mpris/MediaPlayer2')
            if metodo == 'SetPosition':
                args = (dbus.ObjectPath(args[0]), dbus.Int64(args[1]))
            getattr(o, metodo)(*args, dbus_interface='org.mpris.MediaPlayer2.Player')
        except Exception:
            pass

    def privacidade(self):
        return estado_privacidade()

    # Compartilhar (AirDrop na marca apple): o Tossbox. None = não instalado; True = recebendo (núcleo aberto)
    def compartilhar(self):
        if not shutil.which('macbook-compartilhar') or not shutil.which('tossbox'):
            return None
        x = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.3)
        try:
            s.connect(os.path.join(os.environ.get('TOSSBOX_RUNTIME_DIR') or os.path.join(x, 'tossbox'), 'control.sock'))
            return True
        except OSError:
            return False
        finally:
            s.close()

    def abrir(self, args):
        QProcess.startDetached(args[0], args[1:])


# o que o painel lê ao abrir: em paralelo (cada leitura é um processo; em série passava de 1 s no MacBook)
LEITURAS = ('wifi', 'bt', 'nao_perturbe', 'acordado', 'palco', 'escuro', 'night_shift', 'brilho', 'teclado',
            'volume', 'tocando', 'telas', 'bateria', 'pouca_energia', 'gravando', 'compartilhar')


def ler_tudo(sis, nomes=LEITURAS):
    nomes = [n for n in nomes if hasattr(sis, n)]
    with ThreadPoolExecutor(max_workers=8) as ex:
        fut = {n: ex.submit(getattr(sis, n)) for n in nomes}
    r = {}
    for n, f in fut.items():
        try:
            r[n] = f.result()
        except Exception:
            pass
    return r


class Lido:
    """O sistema visto através das leituras já feitas: os métodos lidos devolvem o valor guardado; o resto
    (as ações) vai direto para o sistema."""

    def __init__(self, sis, valores):
        self._s, self._v = sis, valores

    def __getattr__(self, nome):
        if nome in self._v:
            v = self._v[nome]
            return lambda *a, **k: v if not a and not k else getattr(self._s, nome)(*a, **k)
        return getattr(self._s, nome)


def saidas_do_wpctl(texto):
    """Os "Sinks" da seção Audio do `wpctl status`: [{id, nome, padrao}]."""
    r, audio, sinks = [], False, False
    for l in texto.splitlines():
        if re.match(r'^\S', l):
            audio = l.strip() == 'Audio'
            sinks = False
            continue
        if not audio:
            continue
        s = l.replace('│', ' ').replace('├', ' ').replace('└', ' ').replace('─', ' ')
        if s.strip().endswith(':'):
            sinks = s.strip() == 'Sinks:'
            continue
        m = re.match(r'\s*(\*)?\s*(\d+)\.\s+(.+?)\s*(\[vol:.*\])?\s*$', s)
        if sinks and m:
            r.append({'id': m.group(2), 'nome': m.group(3), 'padrao': bool(m.group(1))})
    return r


def _uid_do_processo(pid):
    try:
        return os.stat(f'/proc/{pid}').st_uid
    except OSError:
        return None


def estado_privacidade_camera(uid=None):
    """Apps do usuário com /dev/video* aberto."""
    uid = os.getuid() if uid is None else uid
    cam = []
    for pid in os.listdir('/proc'):
        if not pid.isdigit() or _uid_do_processo(pid) != uid:
            continue
        d = f'/proc/{pid}/fd'
        try:
            fds = os.listdir(d)
        except OSError:
            continue
        for fd in fds:
            try:
                alvo = os.readlink(f'{d}/{fd}')
            except OSError:
                continue
            if alvo.startswith('/dev/video'):
                try:
                    cam.append(open(f'/proc/{pid}/comm').read().strip())
                except OSError:
                    cam.append('?')
                break
    return sorted(set(cam))


def microfone_ativo():
    """Alguma captura de som do ALSA rodando (o PipeWire só abre o microfone enquanto alguém grava)."""
    for st in glob.glob('/proc/asound/card*/pcm*c/sub*/status'):
        try:
            if 'RUNNING' in open(st).read():
                return st
        except OSError:
            pass
    return None


def estado_privacidade(uid=None):
    """{'camera': [apps], 'microfone': [apps]} agora (o residente usa o Vigia, que não varre tudo a cada vez)."""
    mic = []
    if microfone_ativo():
        _, a = _sai(['wpctl', 'status'], t=2)
        mic = streams_de_entrada(a)
    return {'camera': estado_privacidade_camera(uid), 'microfone': mic}


def streams_de_entrada(texto):
    """Apps com fluxo de captura (input) na seção Streams do `wpctl status`."""
    r, streams, app, nivel = [], False, None, None
    for l in texto.splitlines():
        s = l.replace('│', ' ').replace('├', ' ').replace('└', ' ').replace('─', ' ')
        if s.strip() == 'Streams:':
            streams = True
            continue
        if streams and (re.match(r'^\S', l) or (s.strip().endswith(':') and 'Streams' not in s)):
            if re.match(r'^\S', l):
                streams = False
            continue
        if not streams:
            continue
        m = re.match(r'\s*(\d+)\.\s+(.+?)\s*$', s)
        recuo = len(s) - len(s.lstrip())
        if m and (nivel is None or recuo <= nivel):     # linha de app (as portas vêm mais recuadas)
            nivel = recuo
            app = m.group(2)
            continue
        if m and ('input' in m.group(2).lower() or '<' in m.group(2)):
            # só conta quem lê do microfone (capture_*); medidores de volume (o do Plasma deixa o microfone aberto
            # o tempo todo para desenhar o nível) não são "gravar": sem isso o ponto laranja nunca apagava
            if app and app not in r and ':capture' in m.group(2) and app not in MEDIDORES:
                r.append(app)
    return r


MEDIDORES = {'Plasma PA', 'PlasmaPA-VolumeMeter'}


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
    return pomar_estilo.opacas(c, ('fundo', 'galeria')) if pomar_estilo else c


def _cores_tema():
    # vidro do Tahoe: o painel bem translúcido (o KWin desfoca por trás) e os controles um tom mais claros
    if tema_escuro():
        return {'fundo': QColor(30, 30, 32, 178), 'galeria': QColor(36, 36, 38, 200),
                'modulo': QColor(255, 255, 255, 30), 'brilho': QColor(255, 255, 255, 40),
                'texto': QColor(255, 255, 255), 'sub': QColor(255, 255, 255, 150),
                'circulo': QColor(255, 255, 255, 36), 'trilho': QColor(255, 255, 255, 38),
                'cheio': QColor(255, 255, 255, 235), 'icone_cheio': QColor(60, 60, 62),
                'borda': QColor(255, 255, 255, 34), 'linha': QColor(255, 255, 255, 30)}
    return {'fundo': QColor(244, 244, 246, 168), 'galeria': QColor(244, 244, 246, 205),
            'modulo': QColor(255, 255, 255, 135), 'brilho': QColor(255, 255, 255, 200),
            'texto': QColor(20, 20, 22), 'sub': QColor(0, 0, 0, 130),
            'circulo': QColor(0, 0, 0, 20), 'trilho': QColor(0, 0, 0, 22),
            'cheio': QColor(255, 255, 255), 'icone_cheio': QColor(90, 90, 92),
            'borda': QColor(0, 0, 0, 22), 'linha': QColor(0, 0, 0, 22)}


def vidro(p, caminho, c, destaque=True):
    """Fundo de um controle: o vidro claro, com a borda de luz em cima (o "Liquid Glass" sem custo de GPU)."""
    p.fillPath(caminho, c['modulo'])
    if destaque:
        r = caminho.boundingRect()
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, c['brilho'])
        g.setColorAt(0.5, QColor(0, 0, 0, 0))
        g.setColorAt(1, c['borda'])
        p.setPen(QPen(g, 1))
    else:
        p.setPen(QPen(c['borda'], 1))
    p.setBrush(Qt.NoBrush)
    p.drawPath(caminho)


ICONES = {'captura': ['applets-screenshooter', 'spectacle', 'camera-photo'],
          'calc': ['accessories-calculator', 'org.kde.kcalc'],
          'ajustes': ['preferences-system', 'systemsettings'],
          'musica': ['org.kde.elisa', 'audio-x-generic']}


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

    def cheio():
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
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
    elif nome == 'airdrop':               # ondas abertas embaixo e o ponto (AirDrop/Compartilhar)
        p.setPen(QPen(cor, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for r in (4.2, 7.4, 10.6):
            p.drawArc(QRectF(12 - r, 12.5 - r, 2 * r, 2 * r), -60 * 16, 300 * 16)
        cheio()
        p.drawEllipse(QPointF(12, 12.5), 1.9, 1.9)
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
    elif nome in ('escuro', 'inverter'):
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        cheio()
        cam = QPainterPath(); cam.moveTo(12, 3.5); cam.arcTo(QRectF(3.5, 3.5, 17, 17), 90, 180); cam.closeSubpath()
        p.drawPath(cam)
    elif nome == 'palco':                 # Stage Manager: o palco e três miniaturas à esquerda
        p.drawRoundedRect(QRectF(8.5, 5, 12.5, 14), 2.2, 2.2)
        cheio()
        for y in (5, 10.5, 16):
            p.drawRoundedRect(QRectF(3, y, 3.6, 3), 0.8, 0.8)
    elif nome == 'espelhamento':          # duas telas sobrepostas
        p.setPen(QPen(cor, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawRoundedRect(QRectF(2.5, 4, 13, 10), 1.8, 1.8)
        cheio()
        p.drawRoundedRect(QRectF(8.5, 9.5, 13, 10), 1.8, 1.8)
    elif nome == 'cafe':
        p.drawRoundedRect(QRectF(4, 9, 12, 10), 2.5, 2.5)
        p.drawArc(QRectF(13.5, 10.5, 6, 6), -90 * 16, 180 * 16)
        for x in (7.5, 11.5):
            p.drawLine(QPointF(x, 3.5), QPointF(x, 6))
    elif nome == 'sol':
        cheio()
        p.drawEllipse(QPointF(12, 12), 4.2, 4.2)
        p.setPen(lapis)
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(12 + 7 * math.cos(a), 12 + 7 * math.sin(a)),
                       QPointF(12 + 9.5 * math.cos(a), 12 + 9.5 * math.sin(a)))
    elif nome == 'nightshift':      # sol com a metade cheia, como o símbolo do Night Shift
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
    elif nome == 'alto-falante':          # a caixa de som (saída de áudio)
        p.setPen(QPen(cor, 1.8))
        p.drawRoundedRect(QRectF(5.5, 2.5, 13, 19), 2.5, 2.5)
        p.drawEllipse(QPointF(12, 14.5), 3.6, 3.6)
        cheio()
        p.drawEllipse(QPointF(12, 7), 1.5, 1.5)
    elif nome == 'tela-ext':
        p.setPen(QPen(cor, 1.8))
        p.drawRoundedRect(QRectF(2.5, 4, 19, 12.5), 1.8, 1.8)
        p.drawLine(QPointF(9, 20), QPointF(15, 20))
        p.drawLine(QPointF(12, 16.5), QPointF(12, 20))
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
    elif nome == 'cadeado':
        p.drawArc(QRectF(7.5, 3, 9, 10), 0, 180 * 16)
        p.drawLine(QPointF(7.5, 8), QPointF(7.5, 11)); p.drawLine(QPointF(16.5, 8), QPointF(16.5, 11))
        cheio()
        p.drawRoundedRect(QRectF(5, 11, 14, 10), 2, 2)
    elif nome == 'acessibilidade':        # a figura de braços abertos no círculo
        p.setPen(QPen(cor, 1.7))
        p.drawEllipse(QRectF(2.5, 2.5, 19, 19))
        cheio()
        p.drawEllipse(QPointF(12, 7.3), 1.7, 1.7)
        p.setPen(QPen(cor, 1.7, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(7, 10), QPointF(17, 10))
        p.drawLine(QPointF(12, 10), QPointF(12, 14))
        p.drawLine(QPointF(12, 14), QPointF(9.5, 18)); p.drawLine(QPointF(12, 14), QPointF(14.5, 18))
    elif nome == 'bateria':
        p.setPen(QPen(cor, 1.6))
        p.drawRoundedRect(QRectF(2, 7, 18, 10), 2.5, 2.5)
        cheio()
        p.drawRoundedRect(QRectF(21, 10, 1.8, 4), 0.8, 0.8)
        p.drawRoundedRect(QRectF(4, 9, 10, 6), 1.2, 1.2)
    elif nome == 'energia':               # Modo de Pouca Energia: a bateria com o raio
        p.setPen(QPen(cor, 1.6))
        p.drawRoundedRect(QRectF(2, 7, 18, 10), 2.5, 2.5)
        cheio()
        p.drawRoundedRect(QRectF(21, 10, 1.8, 4), 0.8, 0.8)
        p.drawPolygon(QPolygonF([QPointF(12, 8), QPointF(8, 12.6), QPointF(11, 12.6), QPointF(10, 16),
                                 QPointF(14, 11.4), QPointF(11, 11.4)]))
    elif nome == 'gravacao':              # círculo com o ponto (Gravação de Tela)
        p.setPen(QPen(cor, 1.8))
        p.drawEllipse(QRectF(3, 3, 18, 18))
        cheio()
        p.drawEllipse(QPointF(12, 12), 5, 5)
    elif nome == 'captura-s':             # o retângulo tracejado da captura
        p.setPen(QPen(cor, 1.8, Qt.DashLine, Qt.RoundCap))
        p.drawRoundedRect(QRectF(3, 5, 18, 14), 2, 2)
        cheio()
        p.drawEllipse(QPointF(12, 12), 3, 3)
    elif nome == 'calc-s':
        p.setPen(QPen(cor, 1.7))
        p.drawRoundedRect(QRectF(5, 2.5, 14, 19), 2.5, 2.5)
        cheio()
        p.drawRoundedRect(QRectF(7.5, 5, 9, 4), 1, 1)
        for y in (12, 15.5, 19):
            for x in (8.5, 12, 15.5):
                p.drawEllipse(QPointF(x, y - 0.5), 1.1, 1.1)
    elif nome == 'lupa':
        p.drawEllipse(QRectF(3.5, 3.5, 12, 12))
        p.drawLine(QPointF(14, 14), QPointF(20.5, 20.5))
    elif nome == 'transparencia':
        p.setPen(QPen(cor, 1.7))
        p.drawRoundedRect(QRectF(3, 3, 12, 12), 2, 2)
        cheio()
        p.drawRoundedRect(QRectF(9, 9, 12, 12), 2, 2)
    elif nome == 'seta':                  # a seta › dos módulos que abrem detalhes
        p.drawPolyline(QPolygonF([QPointF(9, 5), QPointF(16, 12), QPointF(9, 19)]))
    elif nome == 'ok':
        p.drawPolyline(QPolygonF([QPointF(5, 12.5), QPointF(10, 17.5), QPointF(19.5, 6.5)]))
    elif nome == 'relogio':
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawPolyline(QPolygonF([QPointF(12, 7), QPointF(12, 12), QPointF(15.5, 14)]))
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


def fonte(base, px, peso=QFont.Normal):
    f = QFont(base)
    f.setPixelSize(px)
    f.setWeight(peso)
    return f


# ---------------------------------------------------------------- peças
class Modulo(QWidget):
    """Retângulo arredondado de fundo (vidro), como os blocos da Central de Controle."""
    clicado = pyqtSignal()

    def __init__(self, raio=18):
        super().__init__()
        self.raio = raio
        self.clicavel = False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        caminho = QPainterPath()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        raio = min(self.raio, r.height() / 2)
        caminho.addRoundedRect(r, raio, raio)
        vidro(p, caminho, cores())

    def mousePressEvent(self, e):
        e.accept()             # o clique é deste bloco: não sobe para o painel (que leria como "fora")

    def mouseReleaseEvent(self, e):
        if self.clicavel and self.rect().contains(e.pos()):
            self.clicado.emit()


class Interruptor(QWidget):
    """Círculo (azul quando ligado) + nome + estado. Clicar no círculo liga/desliga; no texto, abre detalhes."""
    alternado = pyqtSignal(bool)
    detalhes = pyqtSignal()

    def __init__(self, chave, nome, icone_nome, circulo=32, vertical=False):
        super().__init__()
        self.chave, self.nome, self.icone_nome = chave, nome, icone_nome
        self.ligado = False
        self.sub = ''
        self.circulo = circulo
        self.vertical = vertical
        self.desativado = False
        self.cor_ligado = AZUL
        self.setMinimumHeight(circulo + (30 if vertical else 4))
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
        p.setBrush(self.cor_ligado if self.ligado else c['circulo'])
        p.drawEllipse(r)
        t = int(self.circulo * 0.52)
        cor = QColor(255, 255, 255) if self.ligado else QColor(c['texto'])
        if self.desativado:
            cor.setAlpha(90)
        p.drawPixmap(QRectF(r.center().x() - t / 2, r.center().y() - t / 2, t, t).toRect(),
                     tingido(self.icone_nome, cor, t))
        if self.vertical:
            p.setFont(fonte(self.font(), 10))
            p.setPen(c['texto'])
            p.drawText(QRectF(0, r.bottom() + 3, self.width(), 26), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                       self.nome)
            return
        if not self.nome:
            return
        f = fonte(self.font(), 13, QFont.DemiBold)
        p.setFont(f)
        p.setPen(c['texto'])
        x = r.right() + 9
        larg = int(self.width() - x)
        if self.sub:
            p.drawText(QRectF(x, r.center().y() - 16, larg, 17), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(f).elidedText(self.nome, Qt.ElideRight, larg))
            f2 = fonte(self.font(), 11)
            p.setFont(f2)
            p.setPen(c['sub'])
            p.drawText(QRectF(x, r.center().y() + 1, larg, 15), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(f2).elidedText(self.sub, Qt.ElideRight, larg))
        else:
            p.drawText(QRectF(x, r.top(), larg, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(f).elidedText(self.nome, Qt.ElideRight, larg))

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if not self.rect().contains(e.pos()) or self.desativado:
            return
        if e.button() == Qt.RightButton:
            self.detalhes.emit()
        elif self.ret_circulo().adjusted(-4, -4, 4, 4).contains(QPointF(e.pos())) or self.vertical:
            self.ligado = not self.ligado
            self.update()
            self.alternado.emit(self.ligado)
        else:
            self.detalhes.emit()


class Chave(QWidget):
    """O interruptor deslizante do cabeçalho dos detalhes (Wi-Fi, Bluetooth), como no macOS."""
    alternado = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.ligado = False
        self.icone_nome = ''
        self.setFixedSize(34, 20)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(AZUL if self.ligado else c['trilho'])
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.right() - d - 2 if self.ligado else r.left() + 2
        p.setPen(QPen(QColor(0, 0, 0, 30), 0.8))
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()):
            self.ligado = not self.ligado
            self.update()
            self.alternado.emit(self.ligado)


class Barra(QWidget):
    """Controle deslizante grosso, com o ícone dentro, como o de Tela e Som do macOS."""
    mudou = pyqtSignal(int)
    icone_clicado = pyqtSignal()

    def __init__(self, icone_nome, altura=24):
        super().__init__()
        self.icone_nome = icone_nome
        self.valor = 50
        self.setFixedHeight(altura)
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
        p.setPen(QPen(QColor(0, 0, 0, 34), 1))      # o botão do controle, com a sombra fina
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QRectF(r.left() + w - h, r.top(), h, h).adjusted(0.5, 0.5, -0.5, -0.5))
        t = int(h * 0.6)
        p.drawPixmap(QRect(int(r.left() + (h - t) / 2 + 1), int(r.top() + (h - t) / 2), t, t),
                     tingido(self.icone_nome, c['icone_cheio'], t))

    def _de_x(self, x):
        h = self.height()
        return round(max(0, min(100, (x - h / 2) / max(1, self.width() - h) * 100)))

    def mousePressEvent(self, e):
        e.accept()
        if e.pos().x() < self.height() + 2 and self.icone_nome in ('som', 'mudo'):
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

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()):
            self.clicado.emit()


class Link(QLabel):
    """Texto clicável do rodapé ("Ajustes de Wi-Fi…", "Editar Controles")."""
    clicado = pyqtSignal()

    def __init__(self, texto='', tam=13, centro=False):
        super().__init__(texto)
        self.tam = tam
        self.setCursor(Qt.PointingHandCursor)
        if centro:
            self.setAlignment(Qt.AlignCenter)
        self._estilo()

    def _estilo(self):
        c = cores()['texto']
        self.setStyleSheet(f'color: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()}); font-size: {self.tam}px;'
                           'background: transparent; padding: 3px 2px;')

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if e is None or self.rect().contains(e.pos()):
            self.clicado.emit()


class Pilula(QWidget):
    """Botão em cápsula de vidro ("Editar Controles", "Concluído")."""
    clicado = pyqtSignal()

    def __init__(self, texto, destaque=False):
        super().__init__()
        self.texto, self.destaque = texto, destaque
        self.setFixedHeight(28)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(QFontMetrics(fonte(self.font(), 12, QFont.Medium)).horizontalAdvance(texto) + 32)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        if self.destaque:
            p.fillPath(cam, AZUL)
        else:
            vidro(p, cam, c)
        p.setFont(fonte(self.font(), 12, QFont.Medium))
        p.setPen(QColor(255, 255, 255) if self.destaque else c['texto'])
        p.drawText(self.rect(), Qt.AlignCenter, self.texto)

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()):
            self.clicado.emit()


# ---------------------------------------------------------------- os controles da grade
class Bloco(QWidget):
    """Um controle da grade. Subclasses: ler() (estado da máquina) e o desenho. No modo de edição uma capa
    por cima recebe os cliques: − tira, o canto muda o tamanho, arrastar reordena."""

    def __init__(self, central, ident, tamanho):
        super().__init__()
        self.c, self.ident, self.tamanho = central, ident, tamanho
        self.capa = None

    @property
    def spec(self):
        return CATALOGO[self.ident]

    def nome(self):
        return self.spec['nome']()

    def disponivel(self):
        return True

    def ler(self):
        pass

    def definir_tamanho(self, t):
        self.tamanho = t
        self.montar()
        self.update()

    def montar(self):
        pass

    def editar(self, v):
        if v and self.capa is None:
            self.capa = CapaEdicao(self)
        if self.capa:
            self.capa.setVisible(v)
            if v:
                self.capa.setGeometry(self.rect())
                self.capa.raise_()

    def resizeEvent(self, e):
        if self.capa:
            self.capa.setGeometry(self.rect())
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        e.accept()


class CapaEdicao(QWidget):
    """Por cima de cada controle no modo de edição: o − (tirar), o canto (tamanho) e o arraste."""

    def __init__(self, bloco):
        super().__init__(bloco)
        self.b = bloco
        self.inicio = None
        self.setCursor(Qt.OpenHandCursor)

    def ret_menos(self):
        return QRectF(0, 0, 20, 20)

    def ret_canto(self):
        return QRectF(self.width() - 20, self.height() - 20, 20, 20)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        p.setPen(QPen(c['sub'], 1, Qt.DashLine))       # o contorno tracejado: está em edição
        p.setBrush(Qt.NoBrush)
        raio = min(18, self.height() / 2)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), raio, raio)
        r = self.ret_menos().adjusted(1, 1, -1, -1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(110, 110, 115, 235))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(255, 255, 255), 2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(r.left() + 5, r.center().y()), QPointF(r.right() - 5, r.center().y()))
        if len(self.b.spec['tamanhos']) > 1:      # o canto de redimensionar
            k = self.ret_canto()
            p.setPen(QPen(c['texto'], 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(k.left() - 6, k.top() - 6, 20, 20), 270 * 16, 90 * 16)

    def mousePressEvent(self, e):
        e.accept()
        self.inicio = e.pos()

    def mouseMoveEvent(self, e):
        if self.inicio is None or (e.pos() - self.inicio).manhattanLength() < 8:
            return
        self.inicio = None
        self.b.c.arrastar_bloco(self.b, self)

    def mouseReleaseEvent(self, e):
        if self.inicio is None:
            return
        self.inicio = None
        pos = QPointF(e.pos())
        if self.ret_menos().adjusted(-3, -3, 3, 3).contains(pos):
            self.b.c.remover_controle(self.b.ident)
        elif e.button() == Qt.RightButton:
            self.b.c.menu_tamanho(self.b, self.mapToGlobal(e.pos()))
        elif self.ret_canto().adjusted(-4, -4, 2, 2).contains(pos) and len(self.b.spec['tamanhos']) > 1:
            self.b.c.proximo_tamanho(self.b.ident)


class BlocoConectividade(Bloco):
    """Wi-Fi, Bluetooth e, com o Tossbox instalado, o AirDrop/Compartilhar, um embaixo do outro (como no Mac).
    O AirDrop/Compartilhar abre o Tossbox (no círculo ou no nome); "Ligado" = o núcleo está recebendo."""

    def __init__(self, central, ident, tamanho):
        super().__init__(central, ident, tamanho)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 8, 10, 8)
        v.setSpacing(2)
        self.wifi = Interruptor('wifi', 'Wi-Fi', 'wifi')
        self.bt = Interruptor('bt', 'Bluetooth', 'bt')
        self.comp = Interruptor('compartilhar', nome_marca('compartilhar', 'Compartilhar'), 'airdrop')
        v.addStretch(1)
        v.addWidget(self.wifi)
        v.addStretch(1)
        v.addWidget(self.bt)
        v.addStretch(1)
        v.addWidget(self.comp)
        v.addStretch(1)
        self.comp.alternado.connect(lambda _: central.lancar(['macbook-compartilhar']))
        self.comp.detalhes.connect(lambda: central.lancar(['macbook-compartilhar']))
        self.wifi.alternado.connect(lambda x: central._fazer(central.sis.set_wifi, x))
        self.wifi.detalhes.connect(lambda: central.abrir_pagina('wifi'))
        self.bt.alternado.connect(lambda x: central._fazer(central.sis.set_bt, x))
        self.bt.detalhes.connect(lambda: central.abrir_pagina('bt'))

    def ler(self):
        s = self.c.leit
        ligado, rede = s.wifi()
        self.wifi.ligado = ligado
        self.wifi.sub = rede if ligado and rede else ('Ligado' if ligado else 'Desligado')
        bt, quem = s.bt()
        self.bt.desativado = bt is None
        self.bt.ligado = bool(bt)
        self.bt.sub = 'Indisponível' if bt is None else (quem or ('Ligado' if bt else 'Desligado'))
        cp = getattr(s, 'compartilhar', lambda: None)()
        self.comp.setVisible(cp is not None)
        self.comp.ligado = bool(cp)
        self.comp.sub = 'Ligado' if cp else 'Desligado'
        self.estado = (ligado, bt, cp)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 22, 22)
        vidro(p, cam, cores())


class BlocoBotao(Bloco):
    """Controle de um botão: pequeno (o círculo de vidro sozinho) ou médio (círculo + nome + estado, em
    cápsula). Clicar no círculo liga/desliga (ou faz a ação); no nome ou com o botão direito, abre detalhes."""

    def __init__(self, central, ident, tamanho):
        super().__init__(central, ident, tamanho)
        self.ligado = False
        self.sub = ''
        self.setCursor(Qt.PointingHandCursor)
        self.montar()

    def montar(self):
        self.setToolTip(self.nome() if self.tamanho == 'p' else '')

    def disponivel(self):
        f = self.spec.get('disponivel')
        return f(self.c.leit) if f else True

    def ler(self):
        f = self.spec.get('estado')
        r = f(self.c.leit) if f else None
        if isinstance(r, tuple):
            self.ligado, self.sub = bool(r[0]), r[1]
        else:
            self.ligado = bool(r)
            self.sub = ('Ligado' if self.ligado else 'Desligado') if 'alternar' in self.spec else ''

    def ret_circulo(self):
        if self.tamanho == 'p':
            return QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        d = 38
        return QRectF(14, (self.height() - d) / 2, d, d)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        cor_on = self.spec.get('cor', AZUL)
        r = self.ret_circulo()
        if self.tamanho == 'p':
            cam = QPainterPath()
            cam.addEllipse(r)
            if self.ligado:
                p.fillPath(cam, cor_on)
            else:
                vidro(p, cam, c)
            t = 24
        else:
            cam = QPainterPath()
            cam.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.height() / 2,
                               self.height() / 2)
            vidro(p, cam, c)
            p.setPen(Qt.NoPen)
            p.setBrush(cor_on if self.ligado else c['circulo'])
            p.drawEllipse(r)
            t = 19
        cor = QColor(255, 255, 255) if self.ligado else c['texto']
        ic = self.spec['icone'](self) if callable(self.spec['icone']) else self.spec['icone']
        p.drawPixmap(QRectF(r.center().x() - t / 2, r.center().y() - t / 2, t, t).toRect(), tingido(ic, cor, t))
        if self.tamanho == 'p':
            return
        x = r.right() + 9
        larg = int(self.width() - x - 10)
        f = fonte(self.font(), 13, QFont.DemiBold)
        p.setFont(f)
        p.setPen(c['texto'])
        nome = QFontMetrics(f).elidedText(self.nome(), Qt.ElideRight, larg)
        if self.sub:
            p.drawText(QRectF(x, self.height() / 2 - 17, larg, 17), Qt.AlignLeft | Qt.AlignVCenter, nome)
            f2 = fonte(self.font(), 11)
            p.setFont(f2)
            p.setPen(c['sub'])
            p.drawText(QRectF(x, self.height() / 2, larg, 15), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(f2).elidedText(self.sub, Qt.ElideRight, larg))
        else:
            p.drawText(QRectF(x, 0, larg, self.height()), Qt.AlignLeft | Qt.AlignVCenter, nome)

    def mouseReleaseEvent(self, e):
        if not self.rect().contains(e.pos()):
            return
        detalhe = self.spec.get('detalhe')
        no_circulo = self.ret_circulo().adjusted(-4, -4, 4, 4).contains(QPointF(e.pos()))
        if e.button() == Qt.RightButton or (detalhe and not no_circulo and self.tamanho != 'p'):
            if detalhe:
                self.c.abrir_pagina(detalhe)
            return
        if 'alternar' in self.spec:
            self.ligado = not self.ligado
            self.update()
            self.c._fazer(lambda v: self.spec['alternar'](self.c.sis, v), self.ligado)
        elif 'acao' in self.spec:
            self.spec['acao'](self.c)
        elif detalhe:
            self.c.abrir_pagina(detalhe)


class BlocoDeslizante(Bloco):
    """Tela, Som, Brilho do Teclado: o título (com a seta › se houver detalhes) e o controle deslizante."""

    def __init__(self, central, ident, tamanho):
        super().__init__(central, ident, tamanho)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 9, 12, 12)
        v.setSpacing(7)
        cab = QHBoxLayout()
        cab.setContentsMargins(0, 0, 0, 0)
        self.rotulo = Rotulo(self.nome(), 13, True)
        cab.addWidget(self.rotulo, 1)
        self.seta = None
        if self.spec.get('detalhe'):
            self.seta = Botao('seta', 12, dica='Mostrar mais')
            self.seta.clicado.connect(lambda: central.abrir_pagina(self.spec['detalhe']))
            cab.addWidget(self.seta)
        v.addLayout(cab)
        self.cabecalho = cab
        self.barra = Barra(self.spec['icone'])
        v.addWidget(self.barra)
        self.setCursor(Qt.PointingHandCursor)

    def disponivel(self):
        self.lido = self.spec['ler'](self.c.leit)       # lido uma vez só (cada leitura é um processo)
        return (self.lido[0] if isinstance(self.lido, tuple) else self.lido) is not None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 20, 20)
        vidro(p, cam, cores())

    def mouseReleaseEvent(self, e):      # o título (fora do controle deslizante) também abre os detalhes
        if self.spec.get('detalhe') and self.rect().contains(e.pos()) and e.pos().y() < self.barra.y():
            self.c.abrir_pagina(self.spec['detalhe'])


class BlocoMidia(Bloco):
    """Em Reprodução: grande (capa em cima, título, artista e botões), largo (tudo numa linha) ou médio."""

    def __init__(self, central, ident, tamanho):
        super().__init__(central, ident, tamanho)
        self.capa_lbl = QLabel(self)
        self.capa_lbl.setAlignment(Qt.AlignCenter)
        self.titulo = Rotulo('Não Reproduzindo', 13, True)
        self.artista = Rotulo('', 11, sub=True)
        self.b_ant = Botao('ant', 16, dica='Anterior')
        self.b_play = Botao('play', 20, dica='Reproduzir/Pausar')
        self.b_prox = Botao('prox', 16, dica='Próxima')
        self.b_ant.clicado.connect(lambda: central._midia('Previous'))
        self.b_play.clicado.connect(lambda: central._midia('PlayPause'))
        self.b_prox.clicado.connect(lambda: central._midia('Next'))
        for w in (self.titulo, self.artista, self.b_ant, self.b_play, self.b_prox):
            w.setParent(self)
        self.titulo.setMinimumWidth(10)
        self.artista.setMinimumWidth(10)
        self.capa_px = None
        self.setCursor(Qt.PointingHandCursor)
        self.montar()

    def lado_capa(self):
        return {'g': 54, 'l': 42, 'm': 40}[self.tamanho]

    def montar(self):
        self._posicionar()

    def resizeEvent(self, e):
        self._posicionar()
        super().resizeEvent(e)

    def _posicionar(self):
        w, h, t = self.width(), self.height(), self.lado_capa()
        bts = (self.b_ant, self.b_play, self.b_prox)
        if self.tamanho == 'g':
            self.capa_lbl.setGeometry(14, 14, t, t)
            self.titulo.setGeometry(14, 14 + t + 6, w - 26, 18)
            self.artista.setGeometry(14, 14 + t + 24, w - 26, 16)
            x = (w - sum(b.width() for b in bts)) // 2
            for b in bts:
                b.setGeometry(x, h - b.height() - 6, b.width(), b.height())
                x += b.width()
                b.show()
            self.titulo.show(); self.artista.show()
        elif self.tamanho == 'l':
            self.capa_lbl.setGeometry(12, (h - t) // 2, t, t)
            x = w - 8
            for b in reversed(bts):
                x -= b.width()
                b.setGeometry(x, (h - b.height()) // 2, b.width(), b.height())
                b.show()
            self.titulo.setGeometry(12 + t + 10, h // 2 - 18, x - 12 - t - 14, 18)
            self.artista.setGeometry(12 + t + 10, h // 2, x - 12 - t - 14, 16)
            self.titulo.show(); self.artista.show()
        else:          # médio: capa e o botão de tocar
            self.capa_lbl.setGeometry(12, (h - t) // 2, t, t)
            self.b_play.setGeometry(w - self.b_play.width() - 12, (h - self.b_play.height()) // 2,
                                    self.b_play.width(), self.b_play.height())
            self.b_play.show()
            self.b_ant.hide(); self.b_prox.hide()
            self.titulo.setGeometry(12 + t + 8, h // 2 - 18, w - t - 70, 18)
            self.artista.setGeometry(12 + t + 8, h // 2, w - t - 70, 16)
            self.titulo.show(); self.artista.show()
        if self.capa_px is not None:
            self.capa_lbl.setPixmap(self._arredondar(self.capa_px))

    def ler(self):
        self.mostrar(self.c.player)

    def mostrar(self, d):
        if not d:
            self.titulo.setText('Não Reproduzindo')
            self.artista.setText('')
            self.capa_px = None
            self.capa_lbl.setPixmap(self._sem_capa())
            for b in (self.b_ant, self.b_play, self.b_prox):
                b.setEnabled(False)
            self.b_play.icone_nome = 'play'
            self.b_play.update()
            return
        for b in (self.b_ant, self.b_play, self.b_prox):
            b.setEnabled(True)
        lg = max(40, self.titulo.width())
        fm = QFontMetrics(fonte(self.font(), 13, QFont.DemiBold))
        self.titulo.setText(fm.elidedText(d['titulo'], Qt.ElideRight, lg))
        self.artista.setText(fm.elidedText(d['artista'] or d['app'], Qt.ElideRight, lg))
        self.b_play.icone_nome = 'pausa' if d['tocando'] else 'play'
        self.b_play.update()
        if self.c.capa_img is not None:
            self.capa_px = self.c.capa_img
            self.capa_lbl.setPixmap(self._arredondar(self.capa_px))
        else:
            self.capa_px = None
            self.capa_lbl.setPixmap(self._sem_capa())

    def _sem_capa(self):
        t = self.lado_capa()
        px = QPixmap(t, t)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(cores()['circulo'])
        p.drawRoundedRect(QRectF(0, 0, t, t), 8, 8)
        nota = icone('musica').pixmap(int(t * 0.6), int(t * 0.6))
        p.drawPixmap(int(t * 0.2), int(t * 0.2), nota)
        p.end()
        return px

    def _arredondar(self, img):
        t = self.lado_capa()
        px = QPixmap.fromImage(img.scaled(t, t, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        arred = QPixmap(t, t)
        arred.fill(Qt.transparent)
        p = QPainter(arred)
        p.setRenderHint(QPainter.Antialiasing)
        cam = QPainterPath()
        cam.addRoundedRect(QRectF(0, 0, t, t), 8, 8)
        p.setClipPath(cam)
        p.drawPixmap(0, 0, px)
        p.end()
        return arred

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cam = QPainterPath()
        raio = 22 if self.tamanho == 'g' else self.height() / 2 if self.tamanho == 'm' else 20
        cam.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), raio, raio)
        vidro(p, cam, cores())

    def mouseReleaseEvent(self, e):          # clicar na capa ou no título abre a reprodução grande
        if self.rect().contains(e.pos()):
            self.c.abrir_pagina('midia')


# ---------------------------------------------------------------- catálogo
def _np_estado(s):
    v = s.nao_perturbe()
    return v, ('Não Perturbe' if v else '')


def _bateria_estado(s):
    b = s.bateria()
    if not b:
        return False, ''
    return False, f'{b[0]}%' + (' · Carregando' if b[1] else '')


def _gravacao_acao(c):
    c.lancar(['macbook-captura', '--parar'] if c.sis.gravando() else ['macbook-captura', '--barra'])


def _espelh_estado(s):
    t = [x for x in s.telas() if not x['interna']]
    on = any(x['espelhada'] for x in t)
    return on, ('Espelhando' if on else '')


CATALOGO = {
    'conectividade': {'nome': lambda: 'Conectividade', 'tamanhos': ['g'], 'secao': 'Rede', 'classe': BlocoConectividade},
    'midia': {'nome': lambda: 'Em Reprodução', 'tamanhos': ['g', 'l', 'm'], 'secao': 'Som', 'classe': BlocoMidia},
    'foco': {'nome': lambda: 'Foco', 'tamanhos': ['m', 'p'], 'secao': 'Sistema', 'icone': 'lua', 'cor': QColor(94, 92, 230),
             'estado': _np_estado, 'alternar': lambda s, v: s.set_nao_perturbe(v), 'detalhe': 'foco'},
    'palco': {'nome': lambda: nome_marca('stagemanager', 'Palco'), 'tamanhos': ['p', 'm'], 'secao': 'Janelas',
              'icone': 'palco', 'disponivel': lambda s: getattr(s, 'palco', lambda: None)() is not None,
              'estado': lambda s: bool(getattr(s, 'palco', lambda: None)()),
              'alternar': lambda s, v: getattr(s, 'set_palco', lambda _: None)(v)},
    'espelhamento': {'nome': lambda: 'Espelhamento de Tela', 'tamanhos': ['p', 'm'], 'secao': 'Tela',
                     'icone': 'espelhamento', 'estado': lambda s: _espelh_estado(s) if hasattr(s, 'telas') else False,
                     'detalhe': 'espelhamento'},
    'tela': {'nome': lambda: 'Tela', 'tamanhos': ['l'], 'secao': 'Tela', 'icone': 'sol', 'classe': BlocoDeslizante,
             'detalhe': 'tela', 'ler': lambda s: s.brilho()},
    'som': {'nome': lambda: 'Som', 'tamanhos': ['l'], 'secao': 'Som', 'icone': 'som', 'classe': BlocoDeslizante,
            'detalhe': 'som', 'ler': lambda s: s.volume()},
    'teclado': {'nome': lambda: 'Brilho do Teclado', 'tamanhos': ['l'], 'secao': 'Tela', 'icone': 'teclado',
                'classe': BlocoDeslizante, 'ler': lambda s: s.teclado()},
    'bateria': {'nome': lambda: 'Bateria', 'tamanhos': ['m', 'p'], 'secao': 'Sistema', 'icone': 'bateria',
                'cor': VERDE, 'disponivel': lambda s: getattr(s, 'bateria', lambda: None)() is not None,
                'estado': _bateria_estado, 'detalhe': 'bateria'},
    'pouca_energia': {'nome': lambda: 'Modo de Pouca Energia', 'tamanhos': ['p', 'm'], 'secao': 'Sistema',
                      'icone': 'energia', 'cor': QColor(255, 204, 0),
                      'disponivel': lambda s: getattr(s, 'pouca_energia', lambda: None)() is not None,
                      'estado': lambda s: bool(s.pouca_energia()), 'alternar': lambda s, v: s.set_pouca_energia(v)},
    'acessibilidade': {'nome': lambda: 'Atalhos de Acessibilidade', 'tamanhos': ['p', 'm'], 'secao': 'Acessibilidade',
                       'icone': 'acessibilidade', 'detalhe': 'acessibilidade'},
    'gravacao': {'nome': lambda: 'Gravação de Tela', 'tamanhos': ['p', 'm'], 'secao': 'Apps', 'icone': 'gravacao',
                 'cor': VERMELHO, 'estado': lambda s: (bool(getattr(s, 'gravando', lambda: False)()), ''),
                 'acao': _gravacao_acao},
    'captura': {'nome': lambda: 'Captura de Tela', 'tamanhos': ['p', 'm'], 'secao': 'Apps', 'icone': 'captura-s',
                'acao': lambda c: c.lancar(['macbook-captura', '--barra'])},
    'calculadora': {'nome': lambda: 'Calculadora', 'tamanhos': ['p', 'm'], 'secao': 'Apps', 'icone': 'calc-s',
                    'acao': lambda c: c.lancar(['macbook-calculadora'])},
    'compartilhar': {'nome': lambda: nome_marca('compartilhar', 'Compartilhar'), 'tamanhos': ['p', 'm'], 'secao': 'Rede',
                     'icone': 'airdrop', 'disponivel': lambda s: getattr(s, 'compartilhar', lambda: None)() is not None,
                     'estado': lambda s: (bool(s.compartilhar()), 'Ligado' if s.compartilhar() else 'Desligado'),
                     'acao': lambda c: c.lancar(['macbook-compartilhar'])},
    'aviao': {'nome': lambda: 'Modo Avião', 'tamanhos': ['p', 'm'], 'secao': 'Rede', 'icone': 'aviao',
              'cor': LARANJA, 'estado': lambda s: not s.wifi()[0] and not s.bt()[0], 'acao': lambda c: c.mudar_aviao(not c.aviao_ligado())},
    'escuro': {'nome': lambda: 'Modo Escuro', 'tamanhos': ['p', 'm'], 'secao': 'Tela', 'icone': 'escuro',
               'estado': lambda s: s.escuro(), 'alternar': lambda s, v: s.set_escuro(v)},
    'acordado': {'nome': lambda: 'Manter Acordado', 'tamanhos': ['p', 'm'], 'secao': 'Sistema', 'icone': 'cafe',
                 'estado': lambda s: s.acordado(), 'alternar': lambda s, v: s.set_acordado(v)},
    'nightshift': {'nome': lambda: 'Night Shift', 'tamanhos': ['p', 'm'], 'secao': 'Tela', 'icone': 'nightshift',
                   'cor': LARANJA, 'disponivel': lambda s: getattr(s, 'night_shift', lambda: None)() is not None,
                   'estado': lambda s: bool(s.night_shift()), 'alternar': lambda s, v: s.set_night_shift(v)},
}
# a ordem do macOS Tahoe; o Brilho do Teclado (opcional no Mac) já vem, porque este MacBook tem a luz das teclas
PADRAO = [('conectividade', 'g'), ('midia', 'g'), ('foco', 'm'), ('palco', 'p'), ('espelhamento', 'p'),
          ('tela', 'l'), ('som', 'l'), ('teclado', 'l')]
SECOES = ['Rede', 'Sistema', 'Tela', 'Som', 'Janelas', 'Acessibilidade', 'Apps']


def ler_layout():
    try:
        with open(arquivo_config(), encoding='utf-8') as f:
            d = json.load(f)
        r = []
        for i, t in d.get('controles', []):
            if i in CATALOGO and t in CATALOGO[i]['tamanhos'] and i not in [x[0] for x in r]:
                r.append((i, t))
        return r
    except (OSError, ValueError, TypeError, AttributeError):
        return list(PADRAO)


def gravar_layout(lay):
    arq = arquivo_config()
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    tmp = arq + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'versao': 1, 'controles': [list(x) for x in lay]}, f, ensure_ascii=False)
    os.replace(tmp, arq)


def encaixar(itens, colunas=COLUNAS):
    """Põe os controles na grade, na ordem, cada um no primeiro lugar livre (de cima para baixo, da esquerda
    para a direita). itens: [(id, tamanho)] → {id: (coluna, linha, largura, altura)}, linhas usadas."""
    ocupado = set()
    pos = {}
    linhas = 0
    for ident, t in itens:
        w, h = TAMANHOS[t]
        lin = 0
        while ident not in pos:
            for col in range(0, colunas - w + 1):
                if all((col + i, lin + j) not in ocupado for i in range(w) for j in range(h)):
                    pos[ident] = (col, lin, w, h)
                    ocupado.update((col + i, lin + j) for i in range(w) for j in range(h))
                    linhas = max(linhas, lin + h)
                    break
            lin += 1
    return pos, linhas


class Grade(QWidget):
    """Os controles, posicionados à mão na grade de 4 colunas; aceita o arraste do modo de edição."""

    def __init__(self, central):
        super().__init__()
        self.c = central
        self.setAcceptDrops(True)
        self.marca_soltar = None

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        ident = bytes(e.mimeData().data(MIME)).decode()
        alvo = self.c.bloco_em(e.pos())
        self.c.soltar_controle(ident, alvo.ident if alvo else None, e.pos())
        e.acceptProposedAction()


class ItemGaleria(QWidget):
    """Um controle na galeria (Editar Controles): clicar acrescenta; também dá para arrastar para o painel."""

    def __init__(self, central, ident):
        super().__init__()
        self.c, self.ident = central, ident
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        self.inicio = None

    def presente(self):
        return self.ident in [x[0] for x in self.c.controles]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        spec = CATALOGO[self.ident]
        r = QRectF(4, 6, 28, 28)
        p.setPen(Qt.NoPen)
        p.setBrush(c['circulo'])
        p.drawEllipse(r)
        ic = spec.get('icone', {'conectividade': 'wifi', 'midia': 'play'}.get(self.ident, 'ok'))
        if callable(ic):
            ic = 'ok'
        p.drawPixmap(QRect(int(r.left() + 6), int(r.top() + 6), 16, 16), tingido(ic, c['texto'], 16))
        p.setFont(fonte(self.font(), 12, QFont.Medium))
        p.setPen(c['sub'] if self.presente() else c['texto'])
        p.drawText(QRectF(40, 0, self.width() - 76, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   spec['nome']())
        k = QRectF(self.width() - 30, 10, 20, 20)
        if self.presente():
            p.drawPixmap(k.toRect(), tingido('ok', c['sub'], 20))
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(VERDE)
            p.drawEllipse(k)
            p.setPen(QPen(QColor(255, 255, 255), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(k.center().x() - 5, k.center().y()), QPointF(k.center().x() + 5, k.center().y()))
            p.drawLine(QPointF(k.center().x(), k.center().y() - 5), QPointF(k.center().x(), k.center().y() + 5))

    def mousePressEvent(self, e):
        e.accept()
        self.inicio = e.pos()

    def mouseMoveEvent(self, e):
        if self.inicio is None or self.presente() or (e.pos() - self.inicio).manhattanLength() < 8:
            return
        self.inicio = None
        self.c.arrastar_galeria(self.ident, self)

    def mouseReleaseEvent(self, e):
        if self.inicio is not None and self.rect().contains(e.pos()) and not self.presente():
            self.c.adicionar_controle(self.ident)
        self.inicio = None


# ---------------------------------------------------------------- o painel
class Central(QWidget):
    def __init__(self, sistema=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle('Central de Controle')
        self.sis = sistema or Sistema()
        self.pagina = 'principal'
        self.editando = False
        self.player = None
        self.capa_img = None
        self.capa_url = ''
        self.mudo = False
        self.privado = {'camera': [], 'microfone': []}
        self.rede_net = QNetworkAccessManager(self)
        self.setFixedWidth(LARGURA)
        self.controles = ler_layout()
        self.blocos = {}
        self.atraso_brilho = QTimer(self, singleShot=True, interval=60)
        self.atraso_brilho.timeout.connect(lambda: self.sis.set_brilho(self._valor_brilho))
        self.atraso_teclado = QTimer(self, singleShot=True, interval=60)
        self.atraso_teclado.timeout.connect(lambda: self.sis.set_teclado(self.tecl.valor))
        self.atraso_som = QTimer(self, singleShot=True, interval=40)
        self.atraso_som.timeout.connect(self._aplicar_volume)
        self.relogio = QTimer(self, interval=2000)
        self.relogio.timeout.connect(self.atualizar_midia)
        self._valor_brilho = 50
        self._valor_som = 0
        self.leit = self.sis
        self.vigia = None
        self.lendo = None
        self.lido_uma_vez = False
        self.espera_leitura = QTimer(self, interval=25)
        self.espera_leitura.timeout.connect(self._leitura_pronta)
        self._montar()

    # atalhos para os controles mais usados (e para os testes)
    def _b(self, ident):
        return self.blocos.get(ident)

    @property
    def wifi(self):
        return self._b('conectividade').wifi

    @property
    def bt(self):
        return self._b('conectividade').bt

    @property
    def tela(self):
        return self._b('tela').barra

    @property
    def som(self):
        return self._b('som').barra

    @property
    def tecl(self):
        return self._b('teclado').barra

    def _aplicar_volume(self):
        v = self._valor_som
        self.sis.set_volume(v)
        if som is not None and v > 0:     # o "plóc" do volume novo (Ajustes ▸ Som ▸ retorno)
            som.tocar('audio-volume-change')

    # ---------- montagem
    def _montar(self):
        self.raiz = QHBoxLayout(self)
        self.raiz.setContentsMargins(0, 0, 0, 0)
        self.raiz.setSpacing(0)
        # a galeria (só no modo de edição), à esquerda
        self.galeria = QWidget()
        self.galeria.setFixedWidth(GALERIA)
        gv = QVBoxLayout(self.galeria)
        gv.setContentsMargins(14, 14, 10, 14)
        gv.setSpacing(6)
        self.gal_titulo = Rotulo('Controles', 15, True)
        gv.addWidget(self.gal_titulo)
        self.gal_busca = QLineEdit()
        self.gal_busca.setPlaceholderText('Buscar Controles')
        self.gal_busca.setClearButtonEnabled(True)
        self.gal_busca.textChanged.connect(self._filtrar_galeria)
        self.gal_busca.setFixedHeight(28)
        gv.addWidget(self.gal_busca)
        self.gal_lista = QWidget()
        self.gal_l = QVBoxLayout(self.gal_lista)
        self.gal_l.setContentsMargins(0, 0, 0, 0)
        self.gal_l.setSpacing(0)
        rg = QScrollArea()
        rg.setWidget(self.gal_lista)
        rg.setWidgetResizable(True)
        rg.setFrameShape(QScrollArea.NoFrame)
        rg.setStyleSheet('QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }')
        gv.addWidget(rg, 1)
        self.gal_padrao = Link('Restaurar Padrão', 12)
        self.gal_padrao.clicado.connect(self.restaurar_padrao)
        gv.addWidget(self.gal_padrao)
        self.galeria.hide()
        self.raiz.addWidget(self.galeria)
        # o painel
        self.painel = QWidget()
        self.painel.setFixedWidth(LARGURA)
        pv = QVBoxLayout(self.painel)
        pv.setContentsMargins(MARGEM, MARGEM, MARGEM, MARGEM)
        pv.setSpacing(10)
        self.aviso = Rotulo('', 11, sub=True)       # câmera/microfone em uso
        self.aviso.setWordWrap(True)
        self.aviso.hide()
        pv.addWidget(self.aviso)
        self.principal = QWidget()
        prv = QVBoxLayout(self.principal)
        prv.setContentsMargins(0, 0, 0, 0)
        prv.setSpacing(10)
        self.grade = Grade(self)
        self.rol_grade = QScrollArea()
        self.rol_grade.setWidget(self.grade)
        self.rol_grade.setWidgetResizable(False)
        self.rol_grade.setFrameShape(QScrollArea.NoFrame)
        self.rol_grade.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rol_grade.setStyleSheet('QScrollArea { background: transparent; }')
        self.rol_grade.viewport().setAutoFillBackground(False)
        self.grade.setAutoFillBackground(False)
        prv.addWidget(self.rol_grade)
        rod = QHBoxLayout()
        rod.setContentsMargins(0, 0, 0, 0)
        self.b_editar = Pilula('Editar Controles')
        self.b_editar.clicado.connect(lambda: self.editar(True))
        self.b_concluido = Pilula('Concluído', destaque=True)
        self.b_concluido.clicado.connect(lambda: self.editar(False))
        self.b_concluido.hide()
        rod.addStretch(1)
        rod.addWidget(self.b_editar)
        rod.addWidget(self.b_concluido)
        rod.addStretch(1)
        prv.addLayout(rod)
        pv.addWidget(self.principal)
        self._montar_detalhe(pv)
        self.raiz.addWidget(self.painel)
        self._criar_blocos()

    def _montar_detalhe(self, pv):
        self.detalhe = Modulo(20)
        dv = QVBoxLayout(self.detalhe)
        dv.setContentsMargins(14, 12, 14, 10)
        dv.setSpacing(4)
        cab = QHBoxLayout()
        self.det_titulo = Rotulo('', 15, True)
        cab.addWidget(self.det_titulo, 1)
        self.det_chave = Chave()
        self.det_chave.alternado.connect(self._alternar_detalhe)
        cab.addWidget(self.det_chave)
        dv.addLayout(cab)
        self.det_sub = Rotulo('', 11, sub=True)
        dv.addWidget(self.det_sub)
        self.det_corpo = QWidget()          # o conteúdo próprio de cada página (controles deslizantes, capa…)
        self.det_corpo_l = QVBoxLayout(self.det_corpo)
        self.det_corpo_l.setContentsMargins(0, 4, 0, 4)
        self.det_corpo_l.setSpacing(6)
        dv.addWidget(self.det_corpo)
        self.det_secao = Rotulo('', 11, True, sub=True)
        dv.addWidget(self.det_secao)
        self.lista = QWidget()
        self.lista_l = QVBoxLayout(self.lista)
        self.lista_l.setContentsMargins(0, 2, 0, 2)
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
        self.det_linha = QWidget()
        self.det_linha.setFixedHeight(1)
        dv.addWidget(self.det_linha)
        self.det_ajustes = Link('', 13)
        self.det_ajustes.clicado.connect(self._ajustes_detalhe)
        dv.addWidget(self.det_ajustes)
        self.detalhe.hide()
        pv.addWidget(self.detalhe)

    def _criar_blocos(self):
        for b in self.blocos.values():
            b.setParent(None)
            b.deleteLater()
        self.blocos = {}
        for ident, t in self.controles:
            spec = CATALOGO[ident]
            b = spec.get('classe', BlocoBotao)(self, ident, t)
            b.setParent(self.grade)
            self.blocos[ident] = b
            if ident == 'tela':
                b.barra.mudou.connect(self._mudou_brilho)
            elif ident == 'teclado':
                b.barra.mudou.connect(lambda _: self.atraso_teclado.start())
            elif ident == 'som':
                b.barra.mudou.connect(self._mudou_som)
                b.barra.icone_clicado.connect(self.alternar_mudo)
        self._reposicionar()

    def _visiveis(self):
        return [(i, t) for i, t in self.controles if i in self.blocos and
                (self.editando or getattr(self.blocos[i], 'visivel', True))]

    def _reposicionar(self):
        itens = self._visiveis()
        pos, linhas = encaixar(itens)
        for ident, b in self.blocos.items():
            if ident not in pos:
                b.hide()
                continue
            col, lin, w, h = pos[ident]
            b.setGeometry(col * (CEL + ESP), lin * (CEL + ESP), w * CEL + (w - 1) * ESP, h * CEL + (h - 1) * ESP)
            b.show()
            b.editar(self.editando)
        alt = max(0, linhas * CEL + max(0, linhas - 1) * ESP)
        self.grade.setFixedSize(LARGURA - 2 * MARGEM, alt)
        tela = QApplication.primaryScreen().availableGeometry()
        maximo = max(200, tela.height() - ALTURA_BARRA - 120)     # mais alto que a tela: rola (como no Tahoe)
        self.rol_grade.setFixedHeight(min(alt, maximo))
        self.rol_grade.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if alt > maximo else Qt.ScrollBarAlwaysOff)
        self.rol_grade.setFixedWidth(LARGURA - 2 * MARGEM + (12 if alt > maximo else 0))

    def bloco_em(self, pos):
        for b in self.blocos.values():
            if b.isVisible() and b.geometry().contains(pos):
                return b
        return None

    # ---------- estado
    def ler_estado(self, valores=None):
        self.leit = Lido(self.sis, ler_tudo(self.sis) if valores is None else valores)
        self.lido_uma_vez = True
        self._aplicar_estado()
        self.leit = self.sis

    def ler_estado_depois(self):
        """Lê numa linha de execução à parte e aplica quando chegar (o painel já está na tela)."""
        if self.lendo is not None:
            return
        caixa = {}
        self.lendo = (threading.Thread(target=lambda: caixa.update(ler_tudo(self.sis)), daemon=True), caixa)
        self.lendo[0].start()
        self.espera_leitura.start()

    def _leitura_pronta(self):
        t, caixa = self.lendo
        if t.is_alive():
            return
        self.espera_leitura.stop()
        self.lendo = None
        if self.isVisible() and self.pagina == 'principal' and not self.editando \
                and not any(b.barra.arrastando for b in self.blocos.values() if hasattr(b, 'barra')):
            self.ler_estado(caixa)
            self._ajustar()

    def _aplicar_estado(self):
        self.atualizar_midia(reler_blocos=False)
        for ident, b in self.blocos.items():
            try:
                b.visivel = b.disponivel()
                if b.visivel:
                    b.ler()
            except Exception:
                b.visivel = False
        if 'som' in self.blocos and self.blocos['som'].visivel:
            vol, mudo = self.blocos['som'].lido
            self.som.definir(0 if mudo else vol)
            self.som.icone_nome = 'mudo' if mudo or not vol else 'som'
            self.mudo = mudo
        for k in ('tela', 'teclado'):
            if k in self.blocos and self.blocos[k].visivel:
                self.blocos[k].barra.definir(self.blocos[k].lido)
        self.ler_privacidade()
        self._estilo_janela()
        self._reposicionar()
        for w in self.findChildren(QWidget):
            if isinstance(w, (Rotulo, Link)):
                w._estilo()
            w.update()

    def ler_privacidade(self):
        if self.vigia is not None:          # o processo residente já vigia: usa o que ele viu
            self.privado = self.vigia.estado
        else:
            f = getattr(self.sis, 'privacidade', None)
            self.privado = f() if f else {'camera': [], 'microfone': []}
        partes = []
        if self.privado.get('camera'):
            partes.append('<span style="color:#30d158">●</span> Câmera em uso' +
                          (f': {", ".join(self.privado["camera"])}' if any(self.privado['camera']) else ''))
        if self.privado.get('microfone'):
            apps = [a for a in self.privado['microfone'] if a]
            partes.append('<span style="color:#ff9f0a">●</span> Microfone em uso' +
                          (f': {", ".join(apps)}' if apps else ''))
        self.aviso.setText('<br>'.join(partes))
        self.aviso.setVisible(bool(partes) and self.pagina == 'principal')

    def atualizar_midia(self, reler_blocos=True):
        d = self.leit.tocando()
        self.player = d
        url = d['capa'] if d else ''
        if url != self.capa_url:
            self.capa_url = url
            self.capa_img = None
            self._carregar_capa(url)
        b = self.blocos.get('midia')
        if b is not None:
            b.mostrar(d)
        if self.pagina == 'midia' and self.isVisible():
            self._midia_detalhe_atualizar()

    def _carregar_capa(self, url):
        def pôr(img):
            self.capa_img = None if img.isNull() else img
            b = self.blocos.get('midia')
            if b is not None:
                b.mostrar(self.player)
            if self.pagina == 'midia':
                self._midia_detalhe_atualizar()
        if url.startswith('file://'):
            pôr(QImage(QUrl(url).toLocalFile()))
        elif url.startswith('http'):
            r = self.rede_net.get(QNetworkRequest(QUrl(url)))
            r.finished.connect(lambda: (pôr(QImage.fromData(r.readAll())), r.deleteLater()))
        else:
            self.capa_img = None

    # ---------- ações
    def _fazer(self, f, v):
        f(v)
        QTimer.singleShot(400, self._reler)

    def _reler(self):
        if self.lido_uma_vez and not os.environ.get('MACBOOK_CENTRAL_SINCRONO'):
            self.ler_estado_depois()
        else:
            self.ler_estado()

    def aviao_ligado(self):
        b = self.blocos.get('conectividade')
        if b is not None and hasattr(b, 'estado'):
            w, bt = b.estado[:2]
        else:
            w, bt = self.sis.wifi()[0], self.sis.bt()[0]
        return not w and not bt

    def mudar_aviao(self, v):
        self.sis.set_wifi(not v)
        bt = self.sis.bt()[0]
        if bt is not None and (bt or not v):
            self.sis.set_bt(not v)
        QTimer.singleShot(400, self._reler)

    def _mudou_brilho(self, v):
        self._valor_brilho = v
        self.atraso_brilho.start()

    def _mudou_som(self, v):
        self._valor_som = v
        for b in self._barras_som():
            b.icone_nome = 'som' if v else 'mudo'
            b.definir(v)
        self.atraso_som.start()

    def _barras_som(self):
        r = [self.som] if 'som' in self.blocos else []
        if getattr(self, 'det_barra', None) is not None and self.pagina == 'som':
            r.append(self.det_barra)
        return r

    def alternar_mudo(self):
        self.mudo = not self.mudo
        self.sis.set_mudo(self.mudo)
        for b in self._barras_som():
            b.icone_nome = 'mudo' if self.mudo else 'som'
            b.definir(0 if self.mudo else (self.sis.volume()[0] or 0))
            b.update()

    def _midia(self, metodo, *args):
        if self.player:
            self.sis.controlar(self.player['id'], metodo, *args)
            QTimer.singleShot(300, self.atualizar_midia)

    def lancar(self, cmd):
        self.esconder()
        self.sis.abrir(cmd)

    # ---------- edição (Editar Controles)
    def editar(self, v):
        self.editando = v
        if v and self.pagina != 'principal':
            self.voltar()
        self._papel('editar' if v else 'principal')
        self.galeria.setVisible(v)
        self.b_editar.setVisible(not v)
        self.b_concluido.setVisible(v)
        self.setFixedWidth(LARGURA + (GALERIA if v else 0))
        if v:
            self._encher_galeria()
        else:
            gravar_layout(self.controles)
            self._reler()
        self._reposicionar()
        self._ajustar()
        self.update()

    def _estilo_janela(self):
        c = cores()
        t, m = c['texto'], c['circulo']
        rgba = lambda q: f'rgba({q.red()},{q.green()},{q.blue()},{q.alpha()})'      # noqa: E731
        self.setStyleSheet(
            'QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }'
            'QScrollBar::handle:vertical { background: rgba(128,128,128,130); border-radius: 2px; min-height: 24px; }'
            'QScrollBar::add-line, QScrollBar::sub-line { height: 0; }'
            'QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }'
            f'QLineEdit {{ background: {rgba(m)}; color: {rgba(t)}; border: none; border-radius: 8px;'
            ' padding: 2px 8px; font-size: 12px; }')

    def _encher_galeria(self):
        while self.gal_l.count():
            it = self.gal_l.takeAt(0)
            if it.widget():
                self._jogar_fora(it.widget())
        self.gal_itens = []
        filtro = self.gal_busca.text().strip().lower()
        for sec in SECOES:
            ids = [i for i, s in CATALOGO.items() if s['secao'] == sec and self._disponivel_catalogo(i)
                   and (not filtro or filtro in s['nome']().lower())]
            if not ids:
                continue
            t = Rotulo(sec, 11, True, sub=True)
            t.setContentsMargins(4, 8, 0, 2)
            self.gal_l.addWidget(t)
            for i in ids:
                w = ItemGaleria(self, i)
                self.gal_l.addWidget(w)
                self.gal_itens.append(w)
        self.gal_l.addStretch(1)

    def _filtrar_galeria(self, _=None):
        if self.editando:
            self._encher_galeria()

    def _disponivel_catalogo(self, ident):
        f = CATALOGO[ident].get('disponivel')
        try:
            return f(self.sis) if f else True
        except Exception:
            return False

    def adicionar_controle(self, ident, antes=None):
        if ident in [x[0] for x in self.controles] or ident not in CATALOGO:
            return
        item = (ident, CATALOGO[ident]['tamanhos'][0])
        ids = [x[0] for x in self.controles]
        if antes in ids:
            self.controles.insert(ids.index(antes), item)
        else:
            self.controles.append(item)
        self._mudou_layout()

    def remover_controle(self, ident):
        self.controles = [x for x in self.controles if x[0] != ident]
        self._mudou_layout()

    def mover_controle(self, ident, antes=None):
        """Leva o controle para antes de outro (None: para o fim)."""
        if ident == antes:
            return
        item = next((x for x in self.controles if x[0] == ident), None)
        if item is None:
            return
        self.controles.remove(item)
        ids = [x[0] for x in self.controles]
        self.controles.insert(ids.index(antes) if antes in ids else len(self.controles), item)
        self._mudou_layout()

    def mudar_tamanho(self, ident, t):
        if t not in CATALOGO[ident]['tamanhos']:
            return
        self.controles = [(i, t if i == ident else tt) for i, tt in self.controles]
        self._mudou_layout()

    def proximo_tamanho(self, ident):
        atual = dict(self.controles).get(ident)
        tams = CATALOGO[ident]['tamanhos']
        self.mudar_tamanho(ident, tams[(tams.index(atual) + 1) % len(tams)])

    def menu_tamanho(self, b, onde):
        m = QMenu(self)
        for t in b.spec['tamanhos']:
            a = m.addAction(NOME_TAMANHO[t])
            a.setCheckable(True)
            a.setChecked(t == b.tamanho)
            a.triggered.connect(lambda _=False, t=t: self.mudar_tamanho(b.ident, t))
        m.addSeparator()
        m.addAction('Remover da Central de Controle').triggered.connect(lambda: self.remover_controle(b.ident))
        self.menu_aberto = True
        m.exec_(onde)
        self.menu_aberto = False

    def restaurar_padrao(self):
        self.controles = list(PADRAO)
        self._mudou_layout()

    def _mudou_layout(self):
        self._criar_blocos()
        self.ler_estado()
        if self.editando:
            self._encher_galeria()
            gravar_layout(self.controles)
        self._ajustar()

    def soltar_controle(self, ident, alvo, pos=None):
        if ident.startswith('+'):
            self.adicionar_controle(ident[1:], alvo)
        else:
            if alvo is not None and pos is not None and alvo in self.blocos:    # na metade direita: depois dele
                g = self.blocos[alvo].geometry()
                if pos.x() > g.center().x():
                    ids = [x[0] for x in self.controles]
                    i = ids.index(alvo) + 1
                    alvo = ids[i] if i < len(ids) else None
                    if alvo == ident:
                        return
            self.mover_controle(ident, alvo)

    def _arrastar(self, texto, origem, px):
        d = QDrag(origem)
        md = QMimeData()
        md.setData(MIME, texto.encode())
        d.setMimeData(md)
        d.setPixmap(px)
        d.setHotSpot(QPoint(px.width() // 2, px.height() // 2))
        self.arrastando_bloco = True
        try:
            d.exec_(Qt.MoveAction)
        finally:
            self.arrastando_bloco = False

    def arrastar_bloco(self, b, origem):
        self._arrastar(b.ident, origem, b.grab())

    def arrastar_galeria(self, ident, origem):
        self._arrastar('+' + ident, origem, origem.grab())

    # ---------- detalhes
    def abrir_pagina(self, qual):
        if self.editando:
            return
        self.pagina = qual
        self.principal.hide()
        self.aviso.hide()
        self.detalhe.show()
        self._papel(qual)
        self._encher_detalhe()
        if qual == 'wifi' and hasattr(self.sis, 'buscar_redes'):      # mostra as já vistas e busca novas
            self.sis.buscar_redes()
            QTimer.singleShot(3500, lambda: self.pagina == 'wifi' and self.isVisible() and self._encher_detalhe())
        self._ajustar()

    def voltar(self):
        self.pagina = 'principal'
        self.detalhe.hide()
        self.principal.show()
        self._papel('principal')
        self.aviso.setVisible(bool(self.aviso.text()))
        self._reler()
        self._ajustar()

    @staticmethod
    def _jogar_fora(w):
        w.hide()                 # some na hora; o deleteLater só roda na volta do laço de eventos
        w.setParent(None)
        w.deleteLater()

    def _limpar_lista(self):
        while self.lista_l.count():
            w = self.lista_l.takeAt(0).widget()
            if w:
                self._jogar_fora(w)
        while self.det_corpo_l.count():
            it = self.det_corpo_l.takeAt(0)
            w = it.widget()
            if w:
                self._jogar_fora(w)
            elif it.layout():
                while it.layout().count():
                    x = it.layout().takeAt(0).widget()
                    if x:
                        self._jogar_fora(x)
        self.det_capa = None
        self.det_barra = None
        self.det_secao.setText('')
        self.det_secao.hide()
        self.det_corpo.setVisible(False)

    def _item(self, texto, marcado, icone_dir, acao, sub='', ic=None, cor=None):
        w = Modulo(8)
        w.clicavel = True
        w.setCursor(Qt.PointingHandCursor)
        w.paintEvent = lambda e, w=w: None
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 5, 2, 5)
        circ = QLabel()
        circ.setFixedSize(26, 26)
        px = QPixmap(26, 26)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush((cor or AZUL) if marcado else cores()['circulo'])
        p.drawEllipse(QRectF(0, 0, 26, 26))
        p.drawPixmap(5, 5, tingido(ic or self.pagina, QColor(255, 255, 255) if marcado else cores()['texto'], 16))
        p.end()
        circ.setPixmap(px)
        h.addWidget(circ)
        r = Rotulo(texto, 13)
        h.addWidget(r, 1)
        if sub:
            h.addWidget(Rotulo(sub, 11, sub=True))
        if icone_dir:
            ic_ = QLabel()
            ic_.setPixmap(tingido(icone_dir, cores()['sub'], 13))
            h.addWidget(ic_)
        w.clicado.connect(acao)
        w.texto = texto
        w.marcado = marcado
        self.lista_l.addWidget(w)
        return w

    def _secao(self, texto):
        self.det_secao.setText(texto)
        self.det_secao.setVisible(bool(texto))

    def _encher_detalhe(self):
        self._limpar_lista()
        self.det_chave.show()
        self.det_sub.show()
        c = cores()
        self.det_linha.setStyleSheet(f'background: rgba({c["linha"].red()},{c["linha"].green()},'
                                     f'{c["linha"].blue()},{c["linha"].alpha()});')
        getattr(self, '_pag_' + self.pagina, lambda: None)()
        self.det_corpo.setVisible(self.det_corpo_l.count() > 0)
        self.det_ajustes.setVisible(bool(self.det_ajustes.text()))
        self.det_linha.setVisible(bool(self.det_ajustes.text()))
        self.lista.adjustSize()
        n = self.lista_l.count()
        self.rolagem.setFixedHeight(min(320, n * 38 + 6) if n else 0)
        self.rolagem.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if n * 38 + 6 > 320 else Qt.ScrollBarAlwaysOff)
        self.det_sub.setVisible(bool(self.det_sub.text()))

    def _pag_wifi(self):
        ligado, rede = self.sis.wifi()
        self.det_titulo.setText('Wi-Fi')
        self.det_chave.ligado = ligado
        self.det_ajustes.setText('Ajustes de Wi-Fi…')
        if not ligado:
            self.det_sub.setText('Desligado')
            return
        self.det_sub.setText('')
        self._secao('Redes Conhecidas' if rede else 'Outras Redes')
        for r in sorted(self.sis.redes(), key=lambda r: (not r['ativa'], -r['sinal'])):
            self._item(r['ssid'], r['ativa'], 'cadeado' if r['segura'] else '', lambda r=r: self.escolher_rede(r))

    def _pag_bt(self):
        ligado, _ = self.sis.bt()
        self.det_titulo.setText('Bluetooth')
        self.det_chave.ligado = bool(ligado)
        self.det_ajustes.setText('Ajustes de Bluetooth…')
        if not ligado:
            self.det_sub.setText('Desligado' if ligado is False else 'Indisponível')
            return
        ds = self.sis.bt_dispositivos()
        self.det_sub.setText('' if ds else 'Nenhum dispositivo emparelhado')
        self._secao('Dispositivos' if ds else '')
        for d in ds:
            self._item(d['nome'], d['conectado'], '', lambda d=d: self._bt_alternar(d),
                       'Conectado' if d['conectado'] else '')

    def _pag_foco(self):
        v = self.sis.nao_perturbe()
        self.det_titulo.setText('Foco')
        self.det_chave.hide()
        self.det_sub.setText('')
        self.det_ajustes.setText('Ajustes de Foco…')
        self._item('Não Perturbe', v, '', lambda: self._foco(not v), 'Ligado' if v else '', ic='lua',
                   cor=QColor(94, 92, 230))
        for rot, seg in (('Por 1 hora', 3600), ('Até esta noite', self._ate(21)), ('Até amanhã de manhã', self._ate(7))):
            self._item(rot, False, '', lambda seg=seg: self._foco(True, seg), ic='relogio')

    @staticmethod
    def _ate(hora):
        t = time.localtime()
        agora = t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec
        alvo = hora * 3600
        return (alvo - agora) % 86400 or 86400

    def _foco(self, v, segundos=None):
        try:
            self.sis.set_nao_perturbe(v, segundos) if segundos else self.sis.set_nao_perturbe(v)
        except TypeError:
            self.sis.set_nao_perturbe(v)
        QTimer.singleShot(300, self._encher_detalhe)

    def _pag_tela(self):
        self.det_titulo.setText('Tela')
        self.det_chave.hide()
        self.det_ajustes.setText('Ajustes de Tela…')
        b = self.sis.brilho()
        if b is not None:
            self.det_barra = Barra('sol', 28)
            self.det_barra.definir(b)
            self.det_barra.mudou.connect(self._mudou_brilho)
            self.det_barra.mudou.connect(lambda v: 'tela' in self.blocos and self.tela.definir(v))
            self.det_corpo_l.addWidget(self.det_barra)
        esc = self.sis.escuro()
        self._item('Modo Escuro', esc, '', lambda: self._fazer_det(self.sis.set_escuro, not esc), ic='escuro')
        ns = getattr(self.sis, 'night_shift', lambda: None)()
        if ns is not None:
            self._item('Night Shift', ns, '', lambda: self._fazer_det(self.sis.set_night_shift, not ns),
                       ic='nightshift', cor=LARANJA)
        for t in getattr(self.sis, 'telas', lambda: [])():
            self._item('Tela Interna' if t['interna'] else t['id'], t['ativa'], '', lambda: None, ic='tela-ext')

    def _pag_som(self):
        self.det_titulo.setText('Som')
        self.det_chave.hide()
        self.det_ajustes.setText('Ajustes de Som…')
        vol, mudo = self.sis.volume()
        if vol is not None:
            self.det_barra = Barra('mudo' if mudo or not vol else 'som', 28)
            self.det_barra.definir(0 if mudo else vol)
            self.det_barra.mudou.connect(self._mudou_som)
            self.det_barra.icone_clicado.connect(self.alternar_mudo)
            self.det_corpo_l.addWidget(self.det_barra)
        saidas = getattr(self.sis, 'saidas', lambda: [])()
        self._secao('Saída' if saidas else '')
        for s in saidas:
            self._item(s['nome'], s['padrao'], '', lambda s=s: self._escolher_saida(s), ic='alto-falante')

    def _escolher_saida(self, s):
        if not s['padrao']:
            self.sis.set_saida(s['id'])
        QTimer.singleShot(300, self._encher_detalhe)

    def _pag_espelhamento(self):
        self.det_titulo.setText('Espelhamento de Tela')
        self.det_chave.hide()
        self.det_ajustes.setText('Ajustes de Tela…')
        ext = [t for t in getattr(self.sis, 'telas', lambda: [])() if not t['interna']]
        self.det_sub.setText('' if ext else 'Nenhuma tela externa encontrada. Conecte um monitor ou TV.')
        self._secao('Telas' if ext else '')
        for t in ext:
            self._item(t['id'], t['espelhada'], '', lambda t=t: self._fazer_det(
                lambda v: self.sis.espelhar(t['id'], v), not t['espelhada']), ic='tela-ext')

    def _pag_acessibilidade(self):
        self.det_titulo.setText('Atalhos de Acessibilidade')
        self.det_chave.hide()
        self.det_ajustes.setText('Ajustes de Acessibilidade…')
        s = self.sis
        self._item('Zoom', False, '', lambda: s.zoom(True), 'Aumentar', ic='lupa')
        self._item('Tamanho Real', False, '', lambda: s.zoom(False), ic='lupa')
        inv = getattr(s, 'cores_invertidas', lambda: False)()
        self._item('Inverter Cores', inv, '', lambda: self._fazer_det(s.set_cores_invertidas, not inv), ic='inverter')
        rt = getattr(s, 'transparencia_reduzida', lambda: None)()
        if rt is not None:
            self._item('Reduzir Transparência', rt, '',
                       lambda: self._fazer_det(s.set_transparencia_reduzida, not rt), ic='transparencia')

    def _pag_bateria(self):
        b = self.sis.bateria() if hasattr(self.sis, 'bateria') else None
        self.det_titulo.setText('Bateria')
        self.det_chave.hide()
        self.det_ajustes.setText('Ajustes de Bateria…')
        if b:
            self.det_sub.setText(f'{b[0]}% · Fonte de Energia: ' + ('Adaptador de Energia' if b[1] else 'Bateria'))

    def _pag_midia(self):
        self.det_titulo.setText('Em Reprodução')
        self.det_chave.hide()
        self.det_ajustes.setText('')
        self.det_capa = QLabel()
        self.det_capa.setFixedSize(LARGURA - 2 * MARGEM - 28, 180)
        self.det_capa.setAlignment(Qt.AlignCenter)
        self.det_corpo_l.addWidget(self.det_capa)
        self.det_mtit = Rotulo('', 14, True)
        self.det_mart = Rotulo('', 12, sub=True)
        self.det_corpo_l.addWidget(self.det_mtit)
        self.det_corpo_l.addWidget(self.det_mart)
        self.det_pos = Barra('play', 8)
        self.det_pos.mudou.connect(self._buscar_posicao)
        self.det_corpo_l.addWidget(self.det_pos)
        h = QHBoxLayout()
        h.addStretch(1)
        self.det_bts = {}
        for k, t, m in (('ant', 22, 'Previous'), ('play', 30, 'PlayPause'), ('prox', 22, 'Next')):
            b = Botao(k, t)
            b.clicado.connect(lambda m=m: self._midia(m))
            h.addWidget(b)
            self.det_bts[k] = b
        h.addStretch(1)
        self.det_corpo_l.addLayout(h)
        self._midia_detalhe_atualizar()

    def _midia_detalhe_atualizar(self):
        if getattr(self, 'det_capa', None) is None or self.pagina != 'midia':
            return
        d = self.player
        try:
            self.det_capa.width()
        except RuntimeError:          # a página já foi desmontada
            return
        if not d:
            self.det_mtit.setText('Não Reproduzindo')
            self.det_mart.setText('')
            self.det_capa.setPixmap(self._nota(120))
            for b in self.det_bts.values():
                b.setEnabled(False)
            return
        for b in self.det_bts.values():
            b.setEnabled(True)
        self.det_mtit.setText(d['titulo'])
        self.det_mart.setText(d['artista'] or d['app'])
        self.det_bts['play'].icone_nome = 'pausa' if d['tocando'] else 'play'
        self.det_bts['play'].update()
        if self.capa_img is not None:
            w, h = self.det_capa.width(), self.det_capa.height()
            img = self.capa_img.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            arred = QPixmap(img.size())
            arred.fill(Qt.transparent)
            p = QPainter(arred)
            p.setRenderHint(QPainter.Antialiasing)
            cam = QPainterPath()
            cam.addRoundedRect(QRectF(0, 0, img.width(), img.height()), 12, 12)
            p.setClipPath(cam)
            p.drawImage(0, 0, img)
            p.end()
            self.det_capa.setPixmap(arred)
        else:
            self.det_capa.setPixmap(self._nota(120))
        dur = d.get('duracao') or 0
        self.det_pos.setVisible(dur > 0)
        if dur:
            self.det_pos.definir(100 * d.get('posicao', 0) / dur)

    @staticmethod
    def _nota(t):
        px = QPixmap(t, t)
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(cores()['circulo'])
        p.drawRoundedRect(QRectF(0, 0, t, t), 14, 14)
        p.drawPixmap(int(t * 0.25), int(t * 0.25), icone('musica').pixmap(int(t * 0.5), int(t * 0.5)))
        p.end()
        return px

    def _buscar_posicao(self, v):
        d = self.player
        if d and d.get('duracao') and not self.det_pos.arrastando:
            self._midia('SetPosition', d.get('faixa', '/'), int(d['duracao'] * v / 100))

    def _fazer_det(self, f, v):
        f(v)
        QTimer.singleShot(400, self._encher_detalhe)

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
        self.det_sub.show()
        QApplication.processEvents()
        ok = self.sis.conectar(r['ssid'], senha)
        self._encher_detalhe()
        if not ok:
            self.det_sub.setText(f'Não foi possível conectar a {r["ssid"]}.')
            self.det_sub.show()

    def _bt_alternar(self, d):
        self.sis.bt_conectar(d['mac'], not d['conectado'])
        QTimer.singleShot(800, self._encher_detalhe)

    def _ajustes_detalhe(self):
        kcm = {'wifi': 'kcm_networkmanagement', 'bt': 'kcm_bluetooth', 'tela': 'kcm_kscreen',
               'espelhamento': 'kcm_kscreen', 'foco': 'kcm_notifications', 'acessibilidade': 'kcm_access',
               'bateria': 'kcm_powerdevilprofilesconfig', 'som': self._kcm_som()}.get(self.pagina)
        if kcm:
            self.lancar(['systemsettings', kcm])

    @staticmethod
    def _kcm_som():
        """O painel de Som nosso (Ajustes ▸ Som), se instalado; senão o do Plasma."""
        for base in glob.glob('/usr/lib/*/qt5/plugins/plasma/kcms/systemsettings/'):
            for k in ('kcm_macbook_som_ajustes', 'kcm_macbook_som'):
                if os.path.exists(os.path.join(base, k + '.so')):
                    return k
        return 'kcm_pulseaudio'

    # ---------- janela
    def _papel(self, pagina):
        """A página aberta, no WM_WINDOW_ROLE da janela (o teste completo confere os detalhes por ele)."""
        self.setWindowRole('macbook-central-' + pagina)

    def _ajustar(self):
        """Altura certa para a página atual: ativa os layouts antes (senão o tamanho pedido é o da página
        anterior) e repete na volta do laço, depois que as peças novas se acomodam."""
        def fazer():
            for w in (self.gal_lista, self.lista, self.det_corpo, self.detalhe, self.principal, self.painel):
                if w.layout():
                    w.layout().activate()
            self.raiz.activate()
            self.setFixedHeight(max(60, self.raiz.sizeHint().height()))
            self._posicionar()
        fazer()
        QTimer.singleShot(0, fazer)

    def _posicionar(self):
        tela = QApplication.primaryScreen().geometry()
        self.move(tela.right() - self.width() - 6, tela.top() + ALTURA_BARRA + 6)

    def mostrar(self):
        if self.editando:
            self.editar(False)
        if self.pagina != 'principal':
            self.pagina = 'principal'
            self.detalhe.hide()
            self.principal.show()
        self._papel('principal')
        if self.lido_uma_vez:           # abre na hora com o último estado e atualiza logo em seguida
            self.ler_privacidade()
            self._reler()
        else:
            self.ler_estado()
        self._ajustar()
        self.teve_foco = False
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(80, self._forcar_foco)
        self._fora_da_dock()
        self._desfocar_fundo()
        self.relogio.start()

    def esconder(self, por_foco=False):
        if self.editando:
            self.editar(False)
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
        """Vidro do KWin por trás do painel (propriedade X11 do efeito Desfoque); a região é a janela inteira,
        e no modo de edição o KWin desfoca também a galeria."""
        if QApplication.platformName() != 'xcb' or not shutil.which('xprop'):
            return
        QProcess.startDetached('xprop', ['-id', str(int(self.winId())), '-f', '_KDE_NET_WM_BLUR_BEHIND_REGION',
                                         '32c', '-set', '_KDE_NET_WM_BLUR_BEHIND_REGION', '0'])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        r = QRectF(self.painel.geometry()).adjusted(0.5, 0.5, -0.5, -0.5)
        cam = QPainterPath()
        cam.addRoundedRect(r, 26, 26)
        p.fillPath(cam, c['fundo'])
        p.setPen(QPen(c['borda'], 1))
        p.drawPath(cam)
        if self.editando:
            g = QRectF(self.galeria.geometry()).adjusted(0.5, 0.5, -8.5, -0.5)
            cam = QPainterPath()
            cam.addRoundedRect(g, 22, 22)
            p.fillPath(cam, c['galeria'])
            p.drawPath(cam)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.editando:
                self.editar(False)
            elif self.pagina != 'principal':
                self.voltar()
            else:
                self.esconder()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if self.pagina != 'principal' and not self.detalhe.geometry().translated(self.painel.pos()).contains(e.pos()):
            self.voltar()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.teve_foco = True
        # só fecha ao perder o foco se chegou a tê-lo (o KWin pode abrir a janela sem foco)
        elif e.type() == QEvent.ActivationChange and getattr(self, 'teve_foco', False) and self.isVisible() \
                and not getattr(self, 'pedindo_senha', False) and not getattr(self, 'arrastando_bloco', False) \
                and not getattr(self, 'menu_aberto', False) and not os.environ.get('MACBOOK_CENTRAL_FIXA'):
            QTimer.singleShot(120, lambda: None if self.isActiveWindow() or getattr(self, 'menu_aberto', False)
                              else self.esconder(True))
        super().changeEvent(e)


class Vigia:
    """No processo residente: câmera e microfone em uso → arquivo lido pelo ícone da barra.
    A câmera é vista pelo inotify (abrir/fechar /dev/video*): só então procura quem a abriu. O microfone, pelo
    estado das capturas do ALSA a cada 2 s (ler 2 arquivos do kernel; quase nada de CPU)."""
    IN_OPEN, IN_CLOSE = 0x20, 0x18

    def __init__(self, central):
        self.c = central
        self.estado = {'camera': [], 'microfone': []}
        self.ultimo = None
        self.mic_ativo = None
        self.n = None
        self.atraso = QTimer(singleShot=True, interval=400)
        self.atraso.timeout.connect(self.ver_camera)
        self._inotify()
        self.t = QTimer(interval=2000)
        self.t.timeout.connect(self.ver_microfone)
        self.t.start()
        self.ver_camera()
        self.ver_microfone()

    def _inotify(self):
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
            if fd < 0:
                return
            for dev in glob.glob('/dev/video*'):
                libc.inotify_add_watch(fd, dev.encode(), self.IN_OPEN | self.IN_CLOSE)
            self.fd = fd
            self.n = QSocketNotifier(fd, QSocketNotifier.Read)
            self.n.activated.connect(self._evento)
        except (OSError, AttributeError):
            self.n = None

    def _evento(self, *_):
        try:
            while os.read(self.fd, 4096):
                pass
        except OSError:
            pass
        self.atraso.start()

    def ver_camera(self):
        try:
            self.estado = dict(self.estado, camera=estado_privacidade_camera())
        except Exception:
            return
        self._gravar()

    def ver_microfone(self):
        ativo = microfone_ativo()
        if not ativo:
            apps = []
        elif ativo != self.mic_ativo or not self.estado['microfone']:
            _, a = _sai(['wpctl', 'status'], t=2)        # quem grava: só quando começa
            apps = streams_de_entrada(a)
        else:
            apps = self.estado['microfone']
        self.mic_ativo = ativo
        self.estado = dict(self.estado, microfone=apps)
        self._gravar()

    def _gravar(self):
        e = self.estado
        texto = f'camera={1 if e["camera"] else 0}\nmicrofone={1 if e["microfone"] else 0}\n'
        if texto == self.ultimo:
            return
        self.ultimo = texto
        arq = arquivo_privacidade()
        try:
            with open(arq + '.tmp', 'w') as f:
                f.write(texto)
            os.replace(arq + '.tmp', arq)
        except OSError:
            pass
        if self.c.isVisible():
            self.c.ler_privacidade()


def main():
    if '--version' in sys.argv:
        print(f'macbook-central {__version__}')
        return
    if '--privacidade' in sys.argv:          # para scripts e testes: o que está em uso agora
        e = estado_privacidade()
        print(f'camera={",".join(e["camera"]) or 0}\nmicrofone={",".join(a or "?" for a in e["microfone"]) or 0}')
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
    c.vigia = Vigia(c)
    if residente:
        QTimer.singleShot(1500, c.ler_estado)      # o primeiro estado já pronto: o painel abre na hora

    def nova():
        con = srv.nextPendingConnection()
        con.readyRead.connect(lambda: (con.readAll(), c.alternar()))
    srv.newConnection.connect(nova)
    if not residente:
        QTimer.singleShot(0, c.mostrar)
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
