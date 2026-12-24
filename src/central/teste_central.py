#!/usr/bin/env python3
"""Testes da Central de Controle, sem tela e sem mexer na máquina (sistema falso).
Uso: python3 teste_central.py [caminho/do/central]     SO=trecho filtra os casos."""
import os
import sys
import time
import traceback
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['MACBOOK_CENTRAL_FIXA'] = '1'      # sem tela não há foco: não esconder ao "perder o foco"
CEN = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name('central.py'))
casos = []


def caso(f):
    casos.append(f)
    return f


class Falso:
    def __init__(self):
        self.log = []
        self.w = [True, 'Casa']
        self.b = True
        self.np = False
        self.esc = False
        self.ac = False
        self.br = 70
        self.tk = 0
        self.vol = [40, False]
        self.midia = {'id': 'org.mpris.MediaPlayer2.chrome', 'app': 'Google Chrome', 'titulo': 'Música boa',
                      'artista': 'Banda', 'capa': '', 'tocando': True}
        self.lista = [{'ssid': 'Casa', 'sinal': 80, 'segura': True, 'ativa': True},
                      {'ssid': 'Vizinho', 'sinal': 60, 'segura': True, 'ativa': False},
                      {'ssid': 'Café', 'sinal': 40, 'segura': False, 'ativa': False}]
        self.guardadas = {'Casa'}
        self.disp = [{'mac': 'AA', 'nome': 'Fone', 'conectado': False}]

    def wifi(self): return tuple(self.w)
    def set_wifi(self, v): self.log.append(('wifi', v)); self.w = [v, 'Casa' if v else '']
    def redes(self): return self.lista
    def salvas(self): return self.guardadas
    def conectar(self, s, senha=None): self.log.append(('conectar', s, senha)); return True
    def bt(self): return self.b, ('Fone' if self.b and self.disp[0]['conectado'] else '')
    def set_bt(self, v): self.log.append(('bt', v)); self.b = v
    def bt_dispositivos(self): return self.disp
    def bt_conectar(self, mac, v): self.log.append(('btcon', mac, v)); self.disp[0]['conectado'] = v
    def nao_perturbe(self): return self.np
    def set_nao_perturbe(self, v): self.log.append(('np', v)); self.np = v
    def acordado(self): return self.ac
    def set_acordado(self, v): self.log.append(('acordado', v)); self.ac = v
    def escuro(self): return self.esc
    def set_escuro(self, v): self.log.append(('escuro', v)); self.esc = v
    def brilho(self): return self.br
    def set_brilho(self, v): self.log.append(('brilho', v)); self.br = v
    def teclado(self): return self.tk
    def set_teclado(self, v): self.log.append(('teclado', v)); self.tk = v
    def volume(self): return tuple(self.vol)
    def set_volume(self, v): self.log.append(('volume', v)); self.vol = [v, False]
    def set_mudo(self, v): self.log.append(('mudo', v)); self.vol[1] = v
    def tocando(self): return self.midia
    def controlar(self, p, m): self.log.append(('midia', p, m))
    def abrir(self, a): self.log.append(('abrir', a))


def main():
    from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication, QInputDialog
    app = QApplication(sys.argv)
    spec = spec_from_file_location('central', CEN, loader=SourceFileLoader('central', str(CEN)))
    cen = module_from_spec(spec)
    spec.loader.exec_module(cen)

    def esperar(cond, t=3.0):
        fim = time.time() + t
        while time.time() < fim:
            app.processEvents()
            if cond():
                return True
            time.sleep(0.01)
        app.processEvents()
        return bool(cond())

    def ev(w, tipo, pos, b=Qt.LeftButton):
        botoes = Qt.LeftButton if tipo != QEvent.MouseButtonRelease else Qt.NoButton
        app.sendEvent(w, QMouseEvent(tipo, QPointF(pos), QPointF(w.mapToGlobal(pos)), b, botoes, Qt.NoModifier))

    def clicar(w, pos=None):
        pos = pos if pos is not None else w.rect().center()
        ev(w, QEvent.MouseButtonPress, pos)
        ev(w, QEvent.MouseButtonRelease, pos)

    def circulo(i):
        return i.ret_circulo().center().toPoint()

    def nova():
        f = Falso()
        c = cen.Central(f)
        c.mostrar()
        esperar(lambda: c.isVisible())
        return c, f

    @caso
    def abre_no_canto_abaixo_da_barra():
        c, f = nova()
        tela = app.primaryScreen().geometry()
        g = c.frameGeometry()
        assert g.top() == tela.top() + cen.ALTURA_BARRA + 6 and abs(g.right() - (tela.right() - 6)) <= 1, g
        assert c.width() == cen.LARGURA
        c.esconder()

    @caso
    def mostra_o_estado_da_maquina():
        c, f = nova()
        assert c.wifi.ligado and c.wifi.sub == 'Casa', (c.wifi.ligado, c.wifi.sub)
        assert c.bt.ligado and not c.aviao.ligado and not c.np.ligado
        assert c.tela.valor == 70 and c.som.valor == 40 and c.tecl.valor == 0
        assert c.titulo.text() == 'Música boa' and c.artista.text() == 'Banda' and c.b_play.icone_nome == 'pausa'
        c.esconder()

    @caso
    def clicar_no_circulo_liga_e_desliga():
        c, f = nova()
        clicar(c.wifi, circulo(c.wifi))
        clicar(c.bt, circulo(c.bt))
        clicar(c.np, circulo(c.np))
        clicar(c.escuro)
        clicar(c.acordado)
        assert f.log == [('wifi', False), ('bt', False), ('np', True), ('escuro', True), ('acordado', True)], f.log
        assert esperar(lambda: c.aviao.ligado, 2), 'sem Wi-Fi e Bluetooth o Modo Avião deveria aparecer ligado'
        c.esconder()

    @caso
    def modo_aviao_desliga_os_radios():
        c, f = nova()
        clicar(c.aviao, circulo(c.aviao))
        assert ('wifi', False) in f.log and ('bt', False) in f.log, f.log
        f.log.clear()
        esperar(lambda: c.aviao.ligado, 2)
        clicar(c.aviao, circulo(c.aviao))
        assert ('wifi', True) in f.log and ('bt', True) in f.log, f.log
        c.esconder()

    @caso
    def lista_de_redes_e_conexao():
        c, f = nova()
        clicar(c.wifi, QPoint(c.wifi.width() - 10, c.wifi.height() // 2))     # no nome, não no círculo
        assert c.pagina == 'wifi' and c.detalhe.isVisible() and not c.principal.isVisible()
        itens = [c.lista_l.itemAt(i).widget() for i in range(c.lista_l.count())]
        assert [i.texto for i in itens] == ['Casa', 'Vizinho', 'Café'], [i.texto for i in itens]
        clicar(itens[2])                                                        # aberta: sem senha
        assert f.log[-1] == ('conectar', 'Café', None), f.log
        cen.QInputDialog.getText = staticmethod(lambda *a, **k: ('segredo', True))
        itens = [c.lista_l.itemAt(i).widget() for i in range(c.lista_l.count())]
        clicar([i for i in itens if i.texto == 'Vizinho'][0])                   # segura e nova: pede a senha
        assert f.log[-1] == ('conectar', 'Vizinho', 'segredo'), f.log
        QTest.keyClick(c, Qt.Key_Escape)
        assert c.pagina == 'principal' and c.principal.isVisible(), 'Esc não voltou'
        c.esconder()

    @caso
    def bluetooth_conecta_dispositivo():
        c, f = nova()
        c.bt.detalhes.emit()
        assert c.pagina == 'bt' and c.det_titulo.text() == 'Bluetooth'
        item = c.lista_l.itemAt(0).widget()
        assert item.texto == 'Fone'
        clicar(item)
        assert f.log[-1] == ('btcon', 'AA', True), f.log
        c.det_ajustes.mouseReleaseEvent(None)
        assert f.log[-1] == ('abrir', ['systemsettings', 'kcm_bluetooth']) and not c.isVisible(), f.log

    @caso
    def brilho_arrastando():
        c, f = nova()
        b = c.tela
        ev(b, QEvent.MouseButtonPress, QPoint(b.width() - 2, 10))
        ev(b, QEvent.MouseMove, QPoint(b.width() // 2, 10))
        ev(b, QEvent.MouseButtonRelease, QPoint(b.width() // 2, 10))
        assert 45 <= b.valor <= 55, b.valor
        assert esperar(lambda: f.log and f.log[-1][0] == 'brilho', 1), f.log
        assert 45 <= f.log[-1][1] <= 55 and sum(1 for x in f.log if x[0] == 'brilho') == 1, f.log
        c.esconder()

    @caso
    def volume_e_mudo():
        c, f = nova()
        s = c.som
        ev(s, QEvent.MouseButtonPress, QPoint(s.width() - 1, 10))
        ev(s, QEvent.MouseButtonRelease, QPoint(s.width() - 1, 10))
        assert esperar(lambda: ('volume', 100) in f.log, 1), f.log
        ev(s, QEvent.MouseButtonPress, QPoint(8, 10))                # o alto-falante silencia
        assert ('mudo', True) in f.log and s.valor == 0 and s.icone_nome == 'mudo', (f.log, s.valor)
        ev(s, QEvent.MouseButtonPress, QPoint(8, 10))
        assert ('mudo', False) in f.log and s.valor == 100, (f.log, s.valor)
        c.esconder()

    @caso
    def teclado_e_tela_somem_sem_controle():
        f = Falso()
        f.tk = None
        f.br = None
        c = cen.Central(f)
        c.mostrar()
        assert not c.mod_tecl.isVisible() and not c.mod_tela.isVisible() and c.mod_som.isVisible()
        c.esconder()

    @caso
    def em_reproducao_controla_o_player():
        c, f = nova()
        clicar(c.b_play)
        clicar(c.b_prox)
        clicar(c.b_ant)
        assert [x[2] for x in f.log if x[0] == 'midia'] == ['PlayPause', 'Next', 'Previous'], f.log
        f.midia = None
        c.atualizar_midia()
        assert c.titulo.text() == 'Não Reproduzindo' and not c.b_play.isEnabled()
        c.esconder()

    @caso
    def atalhos_abrem_apps_e_fecham_o_painel():
        c, f = nova()
        clicar(c.atalhos['captura'])
        assert f.log[-1] == ('abrir', ['macbook-captura', '--barra']) and not c.isVisible(), f.log
        c.mostrar()
        clicar(c.atalhos['ajustes'])
        assert f.log[-1] == ('abrir', ['systemsettings']), f.log

    @caso
    def alternar_e_esc():
        c, f = nova()
        c.alternar()
        assert not c.isVisible()
        c.alternar()
        assert c.isVisible()
        QTest.keyClick(c, Qt.Key_Escape)
        assert not c.isVisible()
        c.mostrar()
        c.esconder(por_foco=True)        # o clique no ícone tirou o foco: o mesmo clique não reabre
        c.alternar()
        assert not c.isVisible(), 'reabriu depois de fechar pelo clique no ícone'

    @caso
    def bluetooth_ausente_fica_cinza():
        f = Falso()
        f.b = None
        c = cen.Central(f)
        c.mostrar()
        assert c.bt.desativado and c.bt.sub == 'Indisponível'
        clicar(c.bt, circulo(c.bt))
        assert not any(x[0] == 'bt' for x in f.log), f.log
        c.esconder()

    @caso
    def sistema_real_le_sem_erro():
        s = cen.Sistema()
        for m in ('wifi', 'bt', 'nao_perturbe', 'acordado', 'escuro', 'brilho', 'teclado', 'volume', 'tocando'):
            getattr(s, m)()          # sem mudar nada: só leitura, e sem exceção mesmo sem os programas

    so = os.environ.get('SO', '')
    sel = [c for c in casos if so in c.__name__]
    ok = 0
    for c in sel:
        try:
            c()
            ok += 1
            print(f'OK    central: {c.__name__.replace("_", " ")}')
        except Exception as e:
            print(f'FALHA central: {c.__name__.replace("_", " ")}\n        → {e}')
            if os.environ.get('DEPURAR'):
                traceback.print_exc()
    print(f'== Central de Controle: {ok}/{len(sel)} OK')
    return 0 if ok == len(sel) else 1


if __name__ == '__main__':
    sys.exit(main())
