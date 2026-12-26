#!/usr/bin/env python3
"""Testes da Central de Controle, sem tela e sem mexer na máquina (sistema falso, configuração temporária).
Uso: python3 teste_central.py [caminho/do/central]     SO=trecho filtra os casos."""
import json
import os
import sys
import tempfile
import time
import traceback
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['MACBOOK_CENTRAL_FIXA'] = '1'      # sem tela não há foco: não esconder ao "perder o foco"
os.environ['POMAR_SOM_MUDO'] = '1'
os.environ['MACBOOK_CENTRAL_SINCRONO'] = '1'     # reler o estado na hora (no app, numa linha à parte)
TMP = tempfile.mkdtemp(prefix='teste-central-')
os.environ['MACBOOK_CENTRAL_CONFIG'] = os.path.join(TMP, 'central.json')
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
        self.ns = False
        self.pl = False
        self.vol = [40, False]
        self.bat = None
        self.priv = {'camera': [], 'microfone': []}
        self.ext = []
        self.midia = {'id': 'org.mpris.MediaPlayer2.chrome', 'app': 'Google Chrome', 'titulo': 'Música boa',
                      'artista': 'Banda', 'capa': '', 'tocando': True, 'duracao': 200_000_000, 'posicao': 50_000_000,
                      'faixa': '/t/1'}
        self.lista = [{'ssid': 'Casa', 'sinal': 80, 'segura': True, 'ativa': True},
                      {'ssid': 'Vizinho', 'sinal': 60, 'segura': True, 'ativa': False},
                      {'ssid': 'Café', 'sinal': 40, 'segura': False, 'ativa': False}]
        self.guardadas = {'Casa'}
        self.cp = None              # Compartilhar (Tossbox): None = não instalado
        self.disp = [{'mac': 'AA', 'nome': 'Fone', 'conectado': False}]
        self.sinks = [{'id': '33', 'nome': 'Alto-falantes Internos', 'padrao': True},
                      {'id': '70', 'nome': 'Fone USB', 'padrao': False}]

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
    def set_nao_perturbe(self, v, segundos=None): self.log.append(('np', v) + ((segundos,) if segundos else ())); self.np = v
    def acordado(self): return self.ac
    def set_acordado(self, v): self.log.append(('acordado', v)); self.ac = v
    def palco(self): return self.pl
    def set_palco(self, v): self.log.append(('palco', v)); self.pl = v
    def escuro(self): return self.esc
    def set_escuro(self, v): self.log.append(('escuro', v)); self.esc = v
    def night_shift(self): return self.ns
    def set_night_shift(self, v): self.log.append(('ns', v)); self.ns = v
    def brilho(self): return self.br
    def set_brilho(self, v): self.log.append(('brilho', v)); self.br = v
    def teclado(self): return self.tk
    def set_teclado(self, v): self.log.append(('teclado', v)); self.tk = v
    def volume(self): return tuple(self.vol)
    def set_volume(self, v): self.log.append(('volume', v)); self.vol = [v, False]
    def set_mudo(self, v): self.log.append(('mudo', v)); self.vol[1] = v
    def saidas(self): return self.sinks
    def set_saida(self, i):
        self.log.append(('saida', i))
        for s in self.sinks:
            s['padrao'] = s['id'] == i
    def telas(self):
        return [{'id': 'LVDS-1', 'interna': True, 'ativa': True, 'espelhada': False}] + self.ext
    def espelhar(self, saida, v):
        self.log.append(('espelhar', saida, v))
        for t in self.ext:
            t['espelhada'] = v
    def bateria(self): return self.bat
    def pouca_energia(self): return None
    def gravando(self): return False
    def transparencia_reduzida(self): return False
    def set_transparencia_reduzida(self, v): self.log.append(('transp', v))
    def cores_invertidas(self): return False
    def set_cores_invertidas(self, v): self.log.append(('inverter', v))
    def zoom(self, mais): self.log.append(('zoom', mais))
    def privacidade(self): return self.priv
    def tocando(self): return self.midia
    def controlar(self, p, m, *a): self.log.append(('midia', p, m) + a)
    def abrir(self, a): self.log.append(('abrir', a))
    def compartilhar(self): return self.cp


def main():
    from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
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
        botoes = b if tipo != QEvent.MouseButtonRelease else Qt.NoButton
        app.sendEvent(w, QMouseEvent(tipo, QPointF(pos), QPointF(w.mapToGlobal(pos)), b, botoes, Qt.NoModifier))

    def clicar(w, pos=None, b=Qt.LeftButton):
        pos = pos if pos is not None else w.rect().center()
        ev(w, QEvent.MouseButtonPress, pos, b)
        ev(w, QEvent.MouseButtonRelease, pos, b)

    def circulo(i):
        return i.ret_circulo().center().toPoint()

    def itens(c):
        return [c.lista_l.itemAt(i).widget() for i in range(c.lista_l.count())]

    def nova(f=None):
        if os.path.exists(os.environ['MACBOOK_CENTRAL_CONFIG']):
            os.remove(os.environ['MACBOOK_CENTRAL_CONFIG'])
        f = f or Falso()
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
    def grade_na_ordem_do_macos():
        c, f = nova()
        pos, linhas = cen.encaixar(c._visiveis())
        assert pos['conectividade'] == (0, 0, 2, 2) and pos['midia'] == (2, 0, 2, 2), pos
        assert pos['foco'] == (0, 2, 2, 1) and pos['palco'] == (2, 2, 1, 1) and pos['espelhamento'] == (3, 2, 1, 1), pos
        assert pos['tela'] == (0, 3, 4, 1) and pos['som'] == (0, 4, 4, 1) and pos['teclado'] == (0, 5, 4, 1), pos
        b = c.blocos['palco']
        assert b.width() == cen.CEL and b.height() == cen.CEL, b.geometry()
        assert c.blocos['tela'].width() == cen.LARGURA - 2 * cen.MARGEM
        c.esconder()

    @caso
    def encaixe_preenche_buracos():
        pos, linhas = cen.encaixar([('a', 'p'), ('b', 'l'), ('c', 'm'), ('d', 'p'), ('e', 'g'), ('f', 'p')])
        assert pos['a'] == (0, 0, 1, 1) and pos['b'] == (0, 1, 4, 1) and pos['c'] == (1, 0, 2, 1), pos
        assert pos['d'] == (3, 0, 1, 1) and pos['e'] == (0, 2, 2, 2) and pos['f'] == (2, 2, 1, 1), pos
        assert linhas == 4

    @caso
    def mostra_o_estado_da_maquina():
        c, f = nova()
        assert c.wifi.ligado and c.wifi.sub == 'Casa', (c.wifi.ligado, c.wifi.sub)
        assert c.bt.ligado and not c.blocos['foco'].ligado
        assert c.tela.valor == 70 and c.som.valor == 40 and c.tecl.valor == 0
        m = c.blocos['midia']
        assert m.titulo.text() == 'Música boa' and m.artista.text() == 'Banda' and m.b_play.icone_nome == 'pausa'
        c.esconder()

    @caso
    def compartilhar_tossbox_na_conectividade_e_controle_proprio():
        c, f = nova()
        con = c.blocos['conectividade']
        assert not con.comp.isVisibleTo(con), 'sem o Tossbox instalado, a linha do Tossbox aparece'
        assert not c.blocos.get('compartilhar') and not c._disponivel_catalogo('compartilhar')
        c.esconder()
        f = Falso()
        f.cp = False
        c, f = nova(f)
        con = c.blocos['conectividade']
        nome = cen.nome_marca('compartilhar', 'Tossbox')
        assert con.comp.isVisibleTo(con) and con.comp.nome == nome and con.comp.sub == 'Desligado', con.comp.sub
        assert con.comp.geometry().bottom() <= con.height() - 4, (con.comp.geometry(), con.height())
        clicar(con.comp, circulo(con.comp))
        assert ('abrir', ['macbook-compartilhar']) in f.log, f.log
        f.log.clear()
        c.mostrar()
        esperar(lambda: c.isVisible())
        clicar(con.comp, QPoint(con.comp.width() - 10, con.comp.height() // 2))
        assert ('abrir', ['macbook-compartilhar']) in f.log, f.log
        # o controle avulso (Editar Controles ▸ Rede)
        assert c._disponivel_catalogo('compartilhar') and cen.CATALOGO['compartilhar']['secao'] == 'Rede'
        c.adicionar_controle('compartilhar')
        f.cp = True
        c.ler_estado()
        b = c.blocos['compartilhar']
        assert b.visivel and b.ligado and b.sub == 'Ligado' and b.nome() == nome, (b.ligado, b.sub)
        f.log.clear()
        clicar(b, b.ret_circulo().center().toPoint())
        assert ('abrir', ['macbook-compartilhar']) in f.log, f.log
        c.remover_controle('compartilhar')
        c.esconder()

    @caso
    def clicar_no_circulo_liga_e_desliga():
        c, f = nova()
        clicar(c.wifi, circulo(c.wifi))
        clicar(c.bt, circulo(c.bt))
        foco = c.blocos['foco']
        clicar(foco, circulo(foco))
        clicar(c.blocos['palco'])
        assert f.log == [('wifi', False), ('bt', False), ('np', True), ('palco', True)], f.log
        assert esperar(lambda: c.blocos['foco'].ligado and c.blocos['foco'].sub == 'Não Perturbe', 2)
        c.esconder()

    @caso
    def lista_de_redes_e_conexao():
        c, f = nova()
        clicar(c.wifi, QPoint(c.wifi.width() - 10, c.wifi.height() // 2))     # no nome, não no círculo
        assert c.pagina == 'wifi' and c.detalhe.isVisible() and not c.principal.isVisible()
        assert [i.texto for i in itens(c)] == ['Casa', 'Vizinho', 'Café'], [i.texto for i in itens(c)]
        clicar(itens(c)[2])                                                       # aberta: sem senha
        assert f.log[-1] == ('conectar', 'Café', None), f.log
        cen.QInputDialog.getText = staticmethod(lambda *a, **k: ('segredo', True))
        clicar([i for i in itens(c) if i.texto == 'Vizinho'][0])                 # segura e nova: pede a senha
        assert f.log[-1] == ('conectar', 'Vizinho', 'segredo'), f.log
        QTest.keyClick(c, Qt.Key_Escape)
        assert c.pagina == 'principal' and c.principal.isVisible(), 'Esc não voltou'
        c.esconder()

    @caso
    def botao_direito_abre_detalhes():
        c, f = nova()
        clicar(c.wifi, circulo(c.wifi), Qt.RightButton)
        assert c.pagina == 'wifi' and not f.log, (c.pagina, f.log)
        c.voltar()
        clicar(c.blocos['espelhamento'], None, Qt.RightButton)
        assert c.pagina == 'espelhamento', c.pagina
        c.esconder()

    @caso
    def bluetooth_conecta_dispositivo():
        c, f = nova()
        c.bt.detalhes.emit()
        assert c.pagina == 'bt' and c.det_titulo.text() == 'Bluetooth'
        item = itens(c)[0]
        assert item.texto == 'Fone'
        clicar(item)
        assert f.log[-1] == ('btcon', 'AA', True), f.log
        c.det_ajustes.mouseReleaseEvent(None)
        assert f.log[-1] == ('abrir', ['systemsettings', 'kcm_bluetooth']) and not c.isVisible(), f.log

    @caso
    def foco_com_duracao():
        c, f = nova()
        foco = c.blocos['foco']
        clicar(foco, QPoint(foco.width() - 20, foco.height() // 2))         # no nome: abre os modos
        assert c.pagina == 'foco' and c.det_titulo.text() == 'Foco'
        nomes = [i.texto for i in itens(c)]
        assert nomes == ['Não Perturbe', 'Por 1 hora', 'Até esta noite', 'Até amanhã de manhã'], nomes
        clicar(itens(c)[1])
        assert f.log[-1] == ('np', True, 3600), f.log
        assert 0 < c._ate(21) <= 86400 and 0 < c._ate(7) <= 86400
        c.det_ajustes.mouseReleaseEvent(None)
        assert f.log[-1] == ('abrir', ['systemsettings', 'kcm_notifications']), f.log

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
    def tela_detalhe_brilho_escuro_night_shift():
        c, f = nova()
        c.blocos['tela'].seta.clicado.emit()
        assert c.pagina == 'tela' and c.det_barra is not None and c.det_barra.valor == 70
        nomes = [i.texto for i in itens(c)]
        assert nomes[:2] == ['Modo Escuro', 'Night Shift'] and 'Tela Interna' in nomes, nomes
        clicar(itens(c)[0])
        clicar(itens(c)[1])
        assert ('escuro', True) in f.log and ('ns', True) in f.log, f.log
        c.det_barra.mudou.emit(30)
        assert esperar(lambda: ('brilho', 30) in f.log, 1) and c.tela.valor == 30, f.log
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
    def som_detalhe_troca_a_saida():
        c, f = nova()
        c.blocos['som'].seta.clicado.emit()
        assert c.pagina == 'som' and c.det_secao.text() == 'Saída'
        it = itens(c)
        assert [(i.texto, i.marcado) for i in it] == [('Alto-falantes Internos', True), ('Fone USB', False)]
        clicar(it[1])
        assert f.log[-1] == ('saida', '70'), f.log
        assert esperar(lambda: [i.marcado for i in itens(c)] == [False, True], 2)
        c.det_barra.mudou.emit(25)
        assert esperar(lambda: ('volume', 25) in f.log, 1) and c.som.valor == 25, f.log
        c.esconder()

    @caso
    def espelhamento_de_tela():
        c, f = nova()
        c.abrir_pagina('espelhamento')
        assert not itens(c) and 'Nenhuma tela' in c.det_sub.text(), c.det_sub.text()
        c.voltar()
        f.ext = [{'id': 'HDMI-1', 'interna': False, 'ativa': True, 'espelhada': False}]
        c.abrir_pagina('espelhamento')
        clicar(itens(c)[0])
        assert f.log[-1] == ('espelhar', 'HDMI-1', True), f.log
        c.voltar()
        assert c.blocos['espelhamento'].ligado
        c.esconder()

    @caso
    def teclado_e_tela_somem_sem_controle():
        f = Falso()
        f.tk = None
        f.br = None
        c, f = nova(f)
        assert not c.blocos['teclado'].isVisible() and not c.blocos['tela'].isVisible()
        assert c.blocos['som'].isVisible()
        pos, _ = cen.encaixar(c._visiveis())
        assert pos['som'] == (0, 3, 4, 1), pos          # sem buraco onde estaria a Tela
        c.esconder()

    @caso
    def em_reproducao_controla_o_player():
        c, f = nova()
        m = c.blocos['midia']
        clicar(m.b_play)
        clicar(m.b_prox)
        clicar(m.b_ant)
        assert [x[2] for x in f.log if x[0] == 'midia'] == ['PlayPause', 'Next', 'Previous'], f.log
        clicar(m, QPoint(20, 20))                       # na capa: a reprodução grande
        assert c.pagina == 'midia' and c.det_mtit.text() == 'Música boa' and c.det_pos.valor == 25, c.pagina
        c.det_pos.mudou.emit(50)
        assert f.log[-1] == ('midia', f.midia['id'], 'SetPosition', '/t/1', 100_000_000), f.log
        c.voltar()
        f.midia = None
        c.atualizar_midia()
        assert m.titulo.text() == 'Não Reproduzindo' and not m.b_play.isEnabled()
        c.esconder()

    @caso
    def editar_controles_acrescenta_tira_e_redimensiona():
        c, f = nova()
        clicar(c.b_editar)
        assert c.editando and c.galeria.isVisible() and c.width() == cen.LARGURA + cen.GALERIA
        assert all(b.capa is not None and b.capa.isVisible() for b in c.blocos.values() if b.isVisible())
        gal = {w.ident: w for w in c.gal_itens}
        assert 'conectividade' in gal and gal['conectividade'].presente() and not gal['calculadora'].presente()
        assert 'bateria' not in gal and 'pouca_energia' not in gal     # sem bateria nem perfil de energia
        clicar(gal['calculadora'])
        assert ('calculadora', 'p') in c.controles and 'calculadora' in c.blocos
        capa = c.blocos['palco'].capa                  # o − tira
        clicar(capa, QPoint(8, 8))
        assert 'palco' not in c.blocos and 'palco' not in [x[0] for x in c.controles]
        capa = c.blocos['foco'].capa                   # o canto muda o tamanho
        clicar(capa, QPoint(capa.width() - 6, capa.height() - 6))
        assert dict(c.controles)['foco'] == 'p' and c.blocos['foco'].width() == cen.CEL
        c.mover_controle('calculadora', 'conectividade')
        assert c.controles[0] == ('calculadora', 'p'), c.controles
        c.soltar_controle('+escuro', 'som')
        ids = [x[0] for x in c.controles]
        assert ids.index('escuro') == ids.index('som') - 1, ids
        clicar(c.b_concluido)
        assert not c.editando and not c.galeria.isVisible() and c.width() == cen.LARGURA
        salvo = json.load(open(os.environ['MACBOOK_CENTRAL_CONFIG']))['controles']
        assert salvo[0] == ['calculadora', 'p'] and ['foco', 'p'] in salvo and not any(x[0] == 'palco' for x in salvo)
        c2 = cen.Central(f)                             # lido de novo na próxima vez
        assert c2.controles == [tuple(x) for x in salvo], c2.controles
        clicar(c2.blocos['calculadora'])
        assert f.log[-1] == ('abrir', ['macbook-calculadora']), f.log
        c.editar(True)
        c.restaurar_padrao()
        assert c.controles == cen.PADRAO
        QTest.keyClick(c, Qt.Key_Escape)                # Esc sai da edição e grava
        assert not c.editando and c.isVisible()
        c.esconder()

    @caso
    def configuracao_estragada_volta_ao_padrao():
        open(os.environ['MACBOOK_CENTRAL_CONFIG'], 'w').write('{"controles": [["xyz", "p"], ["tela", "g"], "lixo"')
        assert cen.ler_layout() == cen.PADRAO
        open(os.environ['MACBOOK_CENTRAL_CONFIG'], 'w').write('{"controles": [["xyz", "p"], ["tela", "g"], ["som", "l"]]}')
        assert cen.ler_layout() == [('som', 'l')]

    @caso
    def controles_opcionais_da_galeria():
        c, f = nova()
        c.editar(True)
        for i in ('acessibilidade', 'gravacao', 'captura', 'aviao', 'acordado', 'nightshift'):
            c.adicionar_controle(i)
        c.editar(False)
        clicar(c.blocos['acordado'])
        assert f.log[-1] == ('acordado', True), f.log
        clicar(c.blocos['nightshift'])
        assert f.log[-1] == ('ns', True), f.log
        clicar(c.blocos['aviao'])
        assert ('wifi', False) in f.log and ('bt', False) in f.log, f.log
        assert esperar(lambda: c.blocos['aviao'].ligado, 2)
        c.blocos['acessibilidade'].mouseReleaseEvent(
            QMouseEvent(QEvent.MouseButtonRelease, QPointF(10, 10), Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
        assert c.pagina == 'acessibilidade'
        nomes = [i.texto for i in itens(c)]
        assert nomes == ['Zoom', 'Tamanho Real', 'Inverter Cores', 'Reduzir Transparência'], nomes
        clicar(itens(c)[0])
        assert f.log[-1] == ('zoom', True), f.log
        c.voltar()
        c.esconder()
        c.mostrar()
        clicar(c.blocos['gravacao'])
        assert f.log[-1] == ('abrir', ['macbook-captura', '--barra']) and not c.isVisible(), f.log

    @caso
    def bateria_so_com_bateria():
        c, f = nova()
        c.editar(True)
        assert 'bateria' not in [w.ident for w in c.gal_itens]
        c.editar(False)
        f.bat = (64, True)
        c.editar(True)
        c.adicionar_controle('bateria')
        c.editar(False)
        b = c.blocos['bateria']
        assert b.isVisible() and b.sub == '64% · Carregando', b.sub
        clicar(b, QPoint(b.width() - 20, b.height() // 2))
        assert c.pagina == 'bateria' and '64%' in c.det_sub.text()
        c.esconder()

    @caso
    def privacidade_camera_e_microfone():
        f = Falso()
        f.priv = {'camera': ['photobooth'], 'microfone': ['Chrome']}
        c, f = nova(f)
        assert c.aviso.isVisible() and 'Câmera em uso: photobooth' in c.aviso.text() and 'Microfone' in c.aviso.text()
        c.esconder()
        texto = """PipeWire 'pipewire-0'
Audio
 ├─ Devices:
 │      52. Built-in Audio                      [alsa]
 ├─ Sinks:
 │  *   33. Built-in Audio Estéreo analógico  [vol: 1.00]
 │      71. Fone USB                          [vol: 0.50]
 ├─ Sources:
 │  *   45. Built-in Audio Estéreo analógico  [vol: 1.00]
 └─ Streams:
        80. Google Chrome
             81. input_FL        < Built-in Audio:capture_FL
        90. Firefox
             91. output_FL       > Built-in Audio:playback_FL

Video
 ├─ Devices:
 │      56. FaceTime HD Camera
"""
        s = cen.saidas_do_wpctl(texto)
        assert s == [{'id': '33', 'nome': 'Built-in Audio Estéreo analógico', 'padrao': True},
                     {'id': '71', 'nome': 'Fone USB', 'padrao': False}], s
        assert cen.streams_de_entrada(texto) == ['Google Chrome'], cen.streams_de_entrada(texto)
        e = cen.estado_privacidade()
        assert set(e) == {'camera', 'microfone'}

    @caso
    def abre_na_hora_e_atualiza_depois():
        c, f = nova()
        c.esconder()
        f.br = 20
        del os.environ['MACBOOK_CENTRAL_SINCRONO']
        try:
            c.mostrar()
            assert c.isVisible() and c.tela.valor == 70, c.tela.valor          # o último estado, na hora
            assert esperar(lambda: c.tela.valor == 20, 3), c.tela.valor        # e o novo logo depois
        finally:
            os.environ['MACBOOK_CENTRAL_SINCRONO'] = '1'
        c.esconder()

    @caso
    def vigia_grava_privacidade_para_a_barra():
        os.environ['XDG_RUNTIME_DIR'] = TMP
        c, f = nova()
        orig_mic, orig_sai = cen.microfone_ativo, cen._sai
        try:
            cen.microfone_ativo = lambda: None
            v = cen.Vigia(c)
            c.vigia = v
            arq = cen.arquivo_privacidade()
            assert open(arq).read() == 'camera=0\nmicrofone=0\n' or 'camera=1' in open(arq).read(), open(arq).read()
            cen.microfone_ativo = lambda: '/proc/asound/card0/pcm0c/sub0/status'
            cen._sai = lambda *a, **k: (0, ' └─ Streams:\n        80. Gravador\n             81. input_FL  < Built-in Audio:capture_FL\n'
                                             '        82. Plasma PA\n             83. input_FL  < Built-in Audio:capture_FL\n')
            v.ver_microfone()
            assert 'microfone=1' in open(arq).read() and v.estado['microfone'] == ['Gravador'], v.estado
            assert 'Microfone em uso: Gravador' in c.aviso.text(), c.aviso.text()
            cen.microfone_ativo = lambda: None
            v.ver_microfone()
            assert 'microfone=0' in open(arq).read() and not c.aviso.isVisible()
            # só o medidor de volume do Plasma com o microfone aberto: nada de ponto laranja
            cen.microfone_ativo = lambda: '/proc/asound/card0/pcm0c/sub0/status'
            cen._sai = lambda *a, **k: (0, ' └─ Streams:\n        82. Plasma PA\n             83. input_FL  < Built-in Audio:capture_FL\n')
            v.mic_ativo = None
            v.ver_microfone()
            assert 'microfone=0' in open(arq).read() and v.estado['microfone'] == [], v.estado
            v.t.stop()
        finally:
            cen.microfone_ativo, cen._sai = orig_mic, orig_sai
        c.esconder()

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
        c, f = nova(f)
        assert c.bt.desativado and c.bt.sub == 'Indisponível'
        clicar(c.bt, circulo(c.bt))
        assert not any(x[0] == 'bt' for x in f.log), f.log
        c.esconder()

    @caso
    def tema_claro_e_escuro_desenham():
        c, f = nova()
        for escuro in (False, True):
            cen.tema_escuro = lambda e=escuro: e
            c.ler_estado()
            img = c.grab().toImage()
            assert not img.isNull() and img.width() == cen.LARGURA

    @caso
    def sistema_real_le_sem_erro():
        s = cen.Sistema()
        for m in ('wifi', 'bt', 'nao_perturbe', 'acordado', 'escuro', 'brilho', 'teclado', 'volume', 'tocando',
                  'saidas', 'telas', 'bateria', 'pouca_energia', 'gravando', 'transparencia_reduzida',
                  'cores_invertidas', 'privacidade'):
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
