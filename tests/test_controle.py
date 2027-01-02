"""Pedidos de microfone entre PC e celular: mensagens, máquina de estados, receptor real por UDP, barra e menu."""
import importlib.util
import os
import re
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

_pasta = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = _pasta  # nunca a pasta real do app
RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RAIZ, "app"))
import celular  # noqa: E402
import controle as c  # noqa: E402
import luz  # noqa: E402
import microfone as m  # noqa: E402

TEM_CRYPTO = importlib.util.find_spec("cryptography") is not None
CHAVE = bytes(range(32))
ID = bytes(range(16))


@unittest.skipUnless(TEM_CRYPTO, "cryptography não instalado (só Windows)")
class Mensagens(unittest.TestCase):
    def setUp(self):
        self.k = c.chave_controle(CHAVE)

    def test_vetor_compartilhado_com_o_android(self):
        with open(os.path.join(RAIZ, "docs", "features", "microfone-pc", "vetor-controle.txt"), encoding="utf-8") as f:
            v = dict(x.strip().split("=", 1) for x in f if "=" in x and not x.startswith("#"))
        self.assertEqual(self.k.hex(), v["chave_controle"])
        msg = c.Mensagem(int(v["tipo"]), int(v["origem"]), bytes.fromhex(v["ident"]), int(v["sessao"]), v["nome"])
        self.assertEqual(c.montar(self.k, msg, bytes.fromhex(v["nonce"])).hex(), v["pacote"])
        self.assertEqual(c.abrir(self.k, bytes.fromhex(v["pacote"])), msg)

    def test_recusa_o_que_nao_e_do_celular_pareado(self):
        bom = c.montar(self.k, c.Mensagem(c.PEDIR, c.CELULAR, ID, 9))
        self.assertIsNotNone(c.abrir(self.k, bom))
        eco = c.montar(self.k, c.Mensagem(c.PEDIR, c.PC, ID, 9))
        outra = c.montar(c.chave_controle(bytes(32)), c.Mensagem(c.PEDIR, c.CELULAR, ID, 9))
        for ruim in (eco, outra, bom[:-1], bom[:20], b"", b"RTMC", bom[:-1] + bytes([bom[-1] ^ 1]), bom + bytes(99)):
            self.assertIsNone(c.abrir(self.k, ruim))

    def test_nome_longo_nao_corta_letra_ao_meio(self):
        pacote = c.montar(self.k, c.Mensagem(c.PEDIR, c.CELULAR, ID, 9, "a" * 31 + "ção"))
        self.assertEqual(c.abrir(self.k, pacote).nome, "a" * 31)


class Regras(unittest.TestCase):
    def setUp(self):
        self.agora, self.enviados, self.eventos, self.cabo = 100.0, [], [], True
        self.mesa = c.Mesa(lambda t, i, s, n: self.enviados.append((t, i, s, n)), lambda e, n: self.eventos.append(e),
                           pode=lambda: self.cabo, relogio=lambda: self.agora)

    def chega(self, tipo, ident=ID, sessao=500, nome="Galaxy"):
        self.mesa.receber(c.Mensagem(tipo, c.CELULAR, ident, sessao, nome))

    def passa(self, s):
        self.agora += s
        self.mesa.passo()

    def tipos(self):
        return [e[0] for e in self.enviados]

    def test_celular_pede_e_o_pc_permite(self):
        self.chega(c.PEDIR)
        self.assertFalse(self.mesa.voz(500))  # antes do Permitir nada toca
        self.chega(c.PEDIR)  # repetido: confirma de novo, sem outra pergunta
        self.mesa.responder(True)
        self.assertTrue(self.mesa.voz(500))
        self.assertFalse(self.mesa.voz(499))  # só a sessão permitida
        self.assertEqual(self.eventos, ["pergunta", "ligando", "ligado"])
        self.assertEqual(self.tipos(), [c.RECEBIDO, c.RECEBIDO, c.ACEITAR])

    def test_pc_recusa_e_a_voz_nao_pergunta_de_novo(self):
        self.chega(c.PEDIR)
        self.mesa.responder(False)
        self.chega(c.PEDIR)
        self.assertFalse(self.mesa.voz(500))
        self.assertEqual(self.eventos, ["pergunta", "fim"])
        self.assertEqual(self.tipos(), [c.RECEBIDO, c.RECUSAR, c.PARAR])

    def test_pc_pede_e_o_celular_aceita(self):
        self.mesa.pedir()
        self.passa(1)
        ident = self.enviados[0][1]
        self.chega(c.RECEBIDO, ident, 0)
        self.passa(10)  # confirmado: não repete nem desiste antes dos 30 s
        self.chega(c.ACEITAR, ident, 700)
        self.chega(c.ACEITAR, ident, 700)
        self.assertTrue(self.mesa.voz(700))
        self.assertEqual(self.eventos, ["espera", "confirme", "ligando", "ligado"])
        self.assertEqual(self.tipos(), [c.PEDIR, c.PEDIR])

    def test_resposta_a_pedido_que_nao_existe(self):
        self.chega(c.ACEITAR, ID, 700)
        self.mesa.pedir()
        self.chega(c.ACEITAR, ID, 700)  # id de outro pedido
        self.assertEqual(self.mesa.permitida, 0)

    def test_recusa_cancelamento_e_prazos(self):
        self.mesa.pedir()
        self.chega(c.RECUSAR, self.enviados[-1][1], 0)
        self.mesa.pedir()
        self.passa(c.ACHAR_S)
        self.mesa.pedir()
        self.chega(c.RECEBIDO, self.enviados[-1][1], 0)
        self.passa(c.VALE_S)
        self.mesa.pedir()
        self.mesa.parar()
        self.chega(c.PEDIR)
        self.chega(c.CANCELAR)
        self.chega(c.PEDIR, bytes(16), 500)  # a sessão já foi usada
        self.chega(c.PEDIR, bytes(16), 501)
        self.passa(c.VALE_S)
        self.chega(c.PEDIR, b"x" * 16, 502)
        self.mesa.responder(True)
        self.passa(c.COMECAR_S)
        self.assertEqual([e for e in self.eventos if e not in ("espera", "confirme", "pergunta", "ligando")],
                         ["recusado", "nao_achado", "expirou", "cancelado", "cancelado", "expirou", "sem_voz"])
        self.assertEqual((self.mesa.fase, self.mesa.permitida), ("livre", 0))

    def test_parar_dos_dois_lados(self):
        for quem in ("pc", "celular"):
            self.setUp()
            self.chega(c.PEDIR)
            self.mesa.responder(True)
            self.mesa.voz(500)
            self.chega(c.PARAR, sessao=499)  # sessão velha
            self.assertTrue(self.mesa.voz(500))
            self.mesa.parar() if quem == "pc" else self.chega(c.PARAR)
            self.assertFalse(self.mesa.voz(500))
            self.assertEqual(self.eventos[-1], "desligado")
            self.assertEqual(self.tipos()[-1], c.PARAR)  # quem ainda transmite é mandado parar

    def test_parar_sem_nada_ligado_nao_diz_nada(self):
        self.mesa.parar()
        self.assertEqual((self.eventos, self.enviados), ([], []))

    def test_app_antigo_do_celular_tambem_pergunta(self):
        for _ in range(5):
            self.assertFalse(self.mesa.voz(900))
        self.assertEqual(self.eventos, ["pergunta"])
        self.mesa.responder(True)
        self.assertTrue(self.mesa.voz(900))

    def test_sem_vbcable_diz_o_que_falta(self):
        self.cabo = False
        self.chega(c.PEDIR)
        self.assertEqual(self.enviados, [(c.RECUSAR, ID, 500, c.SEM_CABO)])
        self.mesa.pedir()
        self.chega(c.ACEITAR, self.enviados[-1][1], 700)
        self.assertEqual(self.eventos, ["sem_cabo", "espera", "sem_cabo"])
        self.assertEqual(self.enviados[-1][0], c.PARAR)

    def test_os_dois_pedem_juntos(self):
        self.mesa.pedir()
        self.chega(c.PEDIR)
        self.assertTrue(self.mesa.voz(500))
        self.assertEqual(self.eventos, ["espera", "ligando", "ligado"])

    def test_permitir_se_repete_ate_a_voz_chegar(self):
        self.chega(c.PEDIR)
        self.mesa.responder(True)
        self.passa(c.REPETE_S)
        self.assertEqual(self.tipos(), [c.RECEBIDO, c.ACEITAR, c.ACEITAR])
        self.mesa.voz(500)
        self.passa(c.REPETE_S)
        self.assertEqual(len(self.enviados), 3)

    def test_app_antigo_que_religa_pergunta_de_novo(self):
        self.mesa.voz(900)
        self.mesa.responder(True)
        self.mesa.voz(900)
        self.assertFalse(self.mesa.voz(901))
        self.assertEqual(self.eventos[-2:], ["desligado", "pergunta"])

    def test_pedido_antigo_repetido_nao_vale(self):
        self.mesa.maior = 600
        self.chega(c.PEDIR)
        self.mesa.pedir()
        self.chega(c.PEDIR)  # nem com o PC pedindo ao mesmo tempo
        self.assertEqual((self.eventos, self.mesa.permitida), (["espera"], 0))

    def test_voz_que_demora_a_voltar_pergunta_de_novo(self):
        self.chega(c.PEDIR)
        self.mesa.responder(True)
        self.mesa.voz(500)
        self.mesa.sumiu()
        self.passa(c.VOLTA_S)
        self.assertFalse(self.mesa.voz(500))
        self.assertEqual((self.tipos()[-1], self.mesa.permitida), (c.PARAR, 0))

    def test_wifi_que_cai_e_volta_nao_pergunta_de_novo(self):
        self.chega(c.PEDIR)
        self.mesa.responder(True)
        self.mesa.voz(500)
        self.mesa.sumiu()
        self.assertTrue(self.mesa.voz(500))
        self.assertEqual(self.eventos[-3:], ["ligado", "sumiu", "ligado"])
        self.mesa.sumiu()
        self.mesa.pedir()  # pedido novo: a sessão antiga não entra por cima
        self.assertFalse(self.mesa.voz(500))


@unittest.skipUnless(TEM_CRYPTO, "cryptography não instalado (só Windows)")
class PelaRede(unittest.TestCase):
    """Celular de mentira em 127.0.0.1 contra o receptor de verdade."""

    def setUp(self):
        for arq in (m.ARQ_SESSAO, m.ARQ_CELULAR):
            if os.path.exists(arq):
                os.remove(arq)
        self.eventos, self.saida = [], mock.Mock()
        self.mesa = c.Mesa(lambda *a: self.r.enviar_controle(*a), lambda e, n: self.eventos.append(e))
        self.r = m.Receptor(CHAVE, porta=0, host="127.0.0.1", saida=self.saida, mesa=self.mesa)
        self.r.iniciar()
        self.addCleanup(self.r.parar)
        self.k = c.chave_controle(CHAVE)
        self.cel = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(self.cel.close)
        self.cel.bind(("127.0.0.1", 0))
        self.cel.settimeout(2)

    def manda(self, tipo, ident=ID, sessao=0):
        self.cel.sendto(c.montar(self.k, c.Mensagem(tipo, c.CELULAR, ident, sessao, "Galaxy")), ("127.0.0.1", self.r.porta))

    def fala(self, sessao, seq):
        self.cel.sendto(m.cifrar(CHAVE, sessao, seq, bytes(960)), ("127.0.0.1", self.r.porta))

    def ouve(self, tipo):
        while True:
            pacote = self.cel.recv(128)
            msg = c.abrir(self.k, pacote, de=c.PC) if pacote[:4] == c.MAGICO else None
            if msg and msg.tipo == tipo:
                return msg

    def ate(self, cond):
        fim = time.time() + 3
        while not cond() and time.time() < fim:
            time.sleep(0.01)
        self.assertTrue(cond())

    def test_celular_liga_e_o_pc_desliga(self):
        self.manda(c.PEDIR, sessao=800)
        self.ouve(c.RECEBIDO)
        self.fala(800, 0)
        time.sleep(0.1)
        self.saida.abrir.assert_not_called()  # sem Permitir, nem a saída de som abre
        self.assertEqual(self.r.aceitos, 0)
        self.mesa.responder(True)
        self.assertEqual(self.ouve(c.ACEITAR).ident, ID)
        self.fala(800, 1)
        self.ate(lambda: self.r.aceitos == 1 and self.eventos[-1] == "ligado")
        self.saida.abrir.assert_called_once()
        self.mesa.parar()
        self.assertEqual(self.ouve(c.PARAR).sessao, 800)
        self.ate(lambda: self.saida.fechar.called)

    def test_pc_chama_o_celular_no_endereco_que_ele_avisou(self):
        self.manda(c.OI, bytes(16), 50)
        self.ate(lambda: m.ler_celular() == self.cel.getsockname())
        k = lambda hora: c.montar(self.k, c.Mensagem(c.OI, c.CELULAR, bytes(16), hora))
        self.r.receber_controle(k(49), ("192.168.0.9", 1))  # repetido na rede
        self.r.receber_controle(k(99), ("8.8.8.8", 53))  # fora da rede local
        self.assertEqual(self.r.celular, self.cel.getsockname())
        self.mesa.pedir()
        pedido = self.ouve(c.PEDIR)
        self.assertEqual(pedido.nome, socket.gethostname()[:32])
        self.manda(c.ACEITAR, pedido.ident, 810)
        self.ate(lambda: self.mesa.permitida == 810)
        self.fala(810, 0)
        self.ate(lambda: self.eventos[-1] == "ligado")

    def test_voz_recusada_nao_passa_depois_de_reiniciar(self):
        self.fala(830, 7)
        self.ate(lambda: self.eventos == ["pergunta"] and m.ler_sessao() == (830, 7))

    def test_saida_que_nao_abre_desliga_o_celular(self):
        self.saida.abrir.side_effect = OSError("ocupada")
        self.manda(c.PEDIR, sessao=820)
        self.ouve(c.RECEBIDO)
        self.mesa.responder(True)
        self.fala(820, 0)
        self.assertEqual(self.ouve(c.PARAR).sessao, 820)
        self.ate(lambda: self.mesa.permitida == 0)


class NaTela(unittest.TestCase):
    def setUp(self):
        self.luz, self.bandeja = mock.Mock(faltando=False), mock.Mock()
        p = mock.patch.object(m, "mostrar", m.mostrar)
        p.start()
        self.addCleanup(p.stop)
        self.tela = celular.ligar_tela(self.luz, self.bandeja)

    def test_todo_evento_da_mesa_tem_tela(self):
        with open(c.__file__, encoding="utf-8") as f:
            codigo = f.read()
        eventos = set(re.findall(r'(?:mostrar|_fim)\("(\w+)"', codigo)) | {"cancelado", "desligado"}
        self.assertEqual(eventos - set(celular.RECADOS), {"pergunta", "espera", "confirme", "ligando", "ligado", "fim"})

    def test_bolinha_so_com_a_voz_chegando(self):
        for evento in ("pergunta", "ligando", "ligado", "desligado"):
            self.tela.mostrar(evento)
        self.assertEqual([x.args[0] for x in self.bandeja.marcar.call_args_list], [False, False, True, False])
        self.luz.encolher_para.assert_called_once_with(self.bandeja.centro.return_value)

    def test_menu_acompanha_a_fase(self):
        mesa = mock.Mock()
        with mock.patch.object(m, "mesa", return_value=mesa):
            mesa.permitida = 0
            for fase, itens in (("livre", ["Usar microfone do celular"]), ("pedindo", ["Cancelar pedido ao celular"]),
                                ("perguntando", ["Permitir", "Recusar"]), ("ligado", ["Parar microfone do celular"])):
                mesa.fase = fase
                self.assertEqual([t for t, _ in self.tela.menu()[1]], itens)
            self.luz.ao_pedido("permitir")
            mesa.responder.assert_called_once_with(True)
            self.luz.ao_pedido("cancelar")
            mesa.parar.assert_called_once()

    def test_quem_ja_pareou_passa_a_receber_pedidos_uma_vez(self):
        import ajustes

        for arq, existe in ((m.ARQ_SESSAO, True), (m.ARQ_CELULAR, False)):
            if os.path.exists(arq):
                os.remove(arq)
            if existe:
                with open(arq, "w", encoding="utf-8") as f:
                    f.write("5 5")
        with mock.patch.object(ajustes, "salvar") as salvar:
            m.aceitar_pedidos_de_quem_ja_pareou({m.AJUSTE: False})
            m.aceitar_pedidos_de_quem_ja_pareou({m.AJUSTE: False})  # desligou depois: respeita
        salvar.assert_called_once_with({m.AJUSTE: True})
        self.assertIsNone(m.ler_celular())


class VezNaBarra(unittest.TestCase):
    """A pergunta não cobre um ditado: espera ele sair da barra."""

    def setUp(self):
        for alvo, nome, troca in ((luz.ajustes, "ler", lambda: {"luz": {"ligada": True, "cor": "azul", "espessura": "media",
                                                                         "posicao": "embaixo"}}),
                                  (luz.Luz, "_enviar", lambda *_: None)):
            p = mock.patch.object(alvo, nome, side_effect=troca)
            p.start()
            self.addCleanup(p.stop)
        self.b = luz.Luz()

    def saiu(self):
        return [self.b.pedidos.get_nowait()[:2] for _ in range(self.b.pedidos.qsize())]

    def test_espera_o_ditado_e_depois_aparece(self):
        self.b.definir("rec")
        self.b.celular("pergunta", "Usar?")
        self.assertEqual(self.saiu(), [("estado", "rec")])
        self.b.definir("done")
        fim = time.time() + 3
        while self.b.pedidos.qsize() < 2 and time.time() < fim:
            time.sleep(0.02)
        self.assertEqual([x[0] for x in self.saiu()], ["some", "estado"])

    def test_resolvida_durante_o_ditado_nao_mexe_na_barra(self):
        self.b.definir("rec")
        self.b.celular("pergunta", "Usar?")
        self.b.encolher_para((1, 2))
        self.b.celular("")
        self.assertEqual(self.saiu(), [("estado", "rec")])

    def test_aceita_encolhe_ate_o_icone(self):
        self.b.celular("pergunta", "Usar?")
        self.b.encolher_para((1900, 1060))
        self.assertEqual(self.saiu(), [("estado", "pergunta"), ("vai", 1900)])


if __name__ == "__main__":
    unittest.main()
