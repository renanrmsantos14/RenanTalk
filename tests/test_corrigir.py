"""Testes do corrigir falando: travas, atalho, IA e a troca no campo, com Whisper, IA e teclado simulados.
Rodar: python3 -m unittest discover -s tests"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = TMP  # nunca toca nos arquivos reais
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import ajustes  # noqa: E402
import corrigir  # noqa: E402
import escrita  # noqa: E402


def resposta(conteudo):
    return json.dumps({"choices": [{"message": {"content": conteudo}}]}).encode()


class Travas(unittest.TestCase):
    def test_pode_corrigir_no_mesmo_app_dentro_da_janela(self):
        t = corrigir.Trecho("Reunião na terça ", "firefox", 100.0)
        self.assertIsNone(corrigir.bloqueio(t, "firefox", 100.0 + corrigir.JANELA_S))
        self.assertIsNone(corrigir.bloqueio(corrigir.Trecho("Ação às 10, ça va? ", "firefox", 100.0), "firefox", 101.0))

    def test_recusa_sem_trecho_fora_da_janela_outro_app_terminal_e_longo(self):
        t = corrigir.Trecho("oi ", "firefox", 100.0)
        casos = {
            "nada colado": (None, "firefox", 101.0),
            "vazio": (corrigir.Trecho("  ", "firefox", 100.0), "firefox", 101.0),
            "passou": (t, "firefox", 100.0 + corrigir.JANELA_S + 0.1),
            "relógio voltou": (t, "firefox", 99.0),
            "outro app": (t, "code", 101.0),
            "terminal": (corrigir.Trecho("oi ", "gnome-terminal-server gnome-terminal", 100.0),
                         "gnome-terminal-server gnome-terminal", 101.0),
            "terminal do Windows": (corrigir.Trecho("oi ", "WindowsTerminal", 100.0), "WindowsTerminal", 101.0),
            "longo": (corrigir.Trecho("a" * (corrigir.MAXIMO + 1), "firefox", 100.0), "firefox", 101.0),
            "emoji com tom de pele": (corrigir.Trecho("ok 👍🏽 ", "firefox", 100.0), "firefox", 101.0),
            "acento solto (NFD)": (corrigir.Trecho("Ola\u0301 ", "firefox", 100.0), "firefox", 101.0),
        }
        for nome, args in casos.items():
            with self.subTest(nome):
                self.assertIsNotNone(corrigir.bloqueio(*args))

    def test_teclas_um_por_caractere_e_crlf_conta_um(self):
        self.assertEqual(corrigir.teclas("Olá, às 10 "), 11)
        self.assertEqual(corrigir.teclas("a\r\nb\nc"), 5)


class Atalho(unittest.TestCase):
    DITAR, COLAR, TRADUZIR, CORRIGIR = ("ctrl", "win"), ("alt", "win", "v"), ("shift", "win"), ("alt", "win", "c")

    def ev(self, c, nome, descer, gravando, corrigir_=CORRIGIR):
        return c.evento(nome, descer, self.DITAR, gravando, self.COLAR, self.TRADUZIR, corrigir_)

    def test_segurar_corrige_e_soltar_para(self):
        c = ajustes.Casador()
        self.assertEqual([self.ev(c, n, True, False) for n in ("alt", "win")], [None, None])
        self.assertEqual(self.ev(c, "c", True, False), "corrigir")
        self.assertIsNone(self.ev(c, "c", True, True))  # repetição da tecla segurada
        self.assertEqual(self.ev(c, "alt", False, True), "parar")

    def test_recusado_sem_gravar_a_repeticao_da_tecla_nao_dispara_de_novo(self):
        c = ajustes.Casador()
        self.assertEqual([self.ev(c, n, True, False) for n in ("alt", "win", "c")], [None, None, "corrigir"])
        self.assertEqual([self.ev(c, "c", True, False) for _ in range(5)], [None] * 5)  # comecar recusou: não gravando
        self.assertIsNone(self.ev(c, "c", False, False))
        self.assertEqual(self.ev(c, "c", True, False), "corrigir")  # nova vez apertada: avisa de novo

    def test_soltura_perdida_nao_engole_o_proximo_atalho(self):
        c = ajustes.Casador()
        self.assertEqual([self.ev(c, n, True, False) for n in ("ctrl", "win")], [None, "iniciar"])
        c.apertadas.clear()  # Win+L: o key-up não chegou e a limpeza de teclas presas esvaziou as apertadas
        self.assertEqual([self.ev(c, n, True, False) for n in ("ctrl", "win")], [None, "iniciar"])

    def test_colar_continua_separado_e_corrigir_desligado_nao_dispara(self):
        c = ajustes.Casador()
        self.assertEqual([self.ev(c, n, True, False) for n in ("alt", "win", "v")], [None, None, "colar"])
        c = ajustes.Casador()
        self.assertNotIn("corrigir", [self.ev(c, n, True, False, None) for n in ("alt", "win", "c")])

    def test_digitou_so_tecla_comum_fora_de_atalho_e_de_ditado(self):
        c = ajustes.Casador()
        self.assertEqual(self.ev(c, "x", True, False), "digitou")
        self.assertIsNone(self.ev(c, "x", False, False))  # soltar
        self.assertEqual(self.ev(c, "c", True, False), "digitou")  # o "c" sozinho é digitação, não atalho
        self.assertIsNone(self.ev(c, "c", False, False))
        self.assertIsNone(self.ev(c, "shift", True, False))  # modificador sozinho não muda o texto
        self.assertEqual(self.ev(ajustes.Casador(), "x", True, True), "outra")  # durante o ditado quem cuida é o "outra"

    def test_padrao_e_conflitos(self):
        self.assertEqual(ajustes.normalizar({})["atalho_corrigir"], "alt+win+c")
        self.assertEqual(ajustes.normalizar({"atalho_corrigir": "alt+win"})["atalho_corrigir"], "alt+win+c")  # contém o colar
        self.assertEqual(ajustes.normalizar({"atalho_corrigir": "ctrl+alt+k"})["atalho_corrigir"], "ctrl+alt+k")
        # o de ditar ocupou o padrão do corrigir: corrigir fica desligado em vez de disparar no lugar do outro
        self.assertEqual(ajustes.normalizar({"atalho_ditar": "alt+win+c"})["atalho_corrigir"], "")


class IA(unittest.TestCase):
    def test_manda_texto_e_instrucao_e_limpa_a_resposta(self):
        with mock.patch.object(escrita.rede, "post", return_value=resposta(" <texto>Reunião na quarta.</texto> ")) as u:
            self.assertEqual(escrita.corrigir("Reunião na terça.", "troca terça por quarta"), "Reunião na quarta.")
        msgs = json.loads(u.call_args.args[1])["messages"]
        self.assertIn("<texto>Reunião na terça.</texto>", msgs[1]["content"])
        self.assertIn("<instrucao>troca terça por quarta</instrucao>", msgs[1]["content"])
        self.assertIn("devolva o texto sem mudança", msgs[0]["content"])

    def test_falha_vazia_ou_lenta_devolve_none_sem_o_conteudo_no_log(self):
        def lenta(*_a, **_k):
            time.sleep(0.5)
            return resposta("tarde")

        for efeito in (OSError("sem rede"), lambda *_a, **_k: resposta("  "), lenta):
            with self.subTest(efeito=efeito), mock.patch.object(escrita, "LIMITE_S", 0.1), \
                    mock.patch.object(escrita.rede, "post", side_effect=efeito), \
                    mock.patch.object(escrita, "log") as log:
                self.assertIsNone(escrita.corrigir("segredo do cliente", "mais curto"))
                self.assertNotIn("segredo", log.call_args.args[0])


class Fluxo(unittest.TestCase):
    """Ditado colado e depois corrigido falando, com Whisper, IA, teclado e área de transferência simulados."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("DISPLAY", ":0")
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ditado.pyw")
        loader = importlib.machinery.SourceFileLoader("ditado_corrigir", caminho)
        cls.d = importlib.util.module_from_spec(importlib.util.spec_from_loader("ditado_corrigir", loader))
        loader.exec_module(cls.d)

    def setUp(self):
        d = self.d
        d.ultimo, d.teclando = None, False
        self.app = "firefox"
        self.campo = []  # o que a plataforma recebeu: ("colar", texto) e ("substituir", n, texto)
        patches = [
            mock.patch.object(d, "LUZ"), mock.patch.object(d.plat, "bipe"),
            mock.patch.object(d.plat, "app_ativo", side_effect=lambda: self.app),
            mock.patch.object(d.plat, "campo_de_texto", return_value=None),
            mock.patch.object(d.plat, "colar", side_effect=lambda t: self.campo.append(("colar", t)) or True),
            mock.patch.object(d.plat, "substituir", side_effect=lambda n, t: self.campo.append(("substituir", n, t)) or True),
            mock.patch.object(d.plat, "modificador_apertado", side_effect=lambda: self.apertado()),
            mock.patch.object(d, "esperar", side_effect=lambda condicao, _limite: condicao()),  # sem esperar de verdade
            mock.patch.object(d.historico, "gravar", return_value=7),
            mock.patch.object(d.historico, "editar"),
            mock.patch.object(d.ajustes, "ler", return_value=ajustes.normalizar({})),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.apertado = lambda: False

    def ditar(self, texto="Reunião na terça às 10"):
        with mock.patch.object(self.d, "transcrever", return_value=texto):
            self.d.transcrever_e_colar(b"", 1.0)

    def corrigir(self, instrucao="troca terça por quarta", ia=None, quando=None):
        d = self.d
        ia = ia or {"return_value": resposta("Reunião na quarta às 10")}
        with mock.patch.object(d, "transcrever", return_value=instrucao), \
                mock.patch.object(escrita.rede, "post", **ia) as u:
            d.corrigir_falando(b"", time.time() if quando is None else quando)
        return u

    def assert_recusou(self):
        self.assertFalse([c for c in self.campo if c[0] == "substituir"])  # o campo não foi tocado
        self.assertEqual(self.d.LUZ.definir.call_args.args, ("erro",))
        self.d.plat.bipe.assert_called_with(300, 250)

    def test_troca_o_trecho_no_lugar_e_atualiza_o_historico(self):
        self.ditar()
        self.corrigir()
        anterior = "Reunião na terça às 10 "
        self.assertEqual(self.campo, [("colar", anterior), ("substituir", len(anterior), "Reunião na quarta às 10 ")])
        self.d.historico.editar.assert_called_once_with(7, "Reunião na quarta às 10")
        self.d.LUZ.definir.assert_called_with("colado", texto="Corrigido")
        self.assertEqual(self.d.ultimo.texto, "Reunião na quarta às 10 ")  # dá para corrigir de novo

    def test_corrige_de_novo_o_texto_ja_corrigido(self):
        self.ditar()
        self.corrigir()
        self.corrigir("mais curto", ia={"return_value": resposta("Reunião quarta 10h")})
        self.assertEqual(self.campo[-1], ("substituir", len("Reunião na quarta às 10 "), "Reunião quarta 10h "))

    def test_ia_fora_do_ar_nao_toca_no_campo(self):
        self.ditar()
        self.corrigir(ia={"side_effect": OSError("sem rede")})
        self.assert_recusou()
        self.d.historico.editar.assert_not_called()

    def test_ia_devolveu_o_mesmo_texto_nao_toca_no_campo(self):
        self.ditar()
        self.corrigir("bom dia", ia={"return_value": resposta("Reunião na terça às 10")})
        self.assert_recusou()

    def test_instrucao_vazia_nao_chama_a_ia(self):
        self.ditar()
        u = self.corrigir("")
        u.assert_not_called()
        self.assert_recusou()

    def test_whisper_fora_do_ar_nao_toca_no_campo(self):
        self.ditar()
        with mock.patch.object(self.d, "transcrever", side_effect=OSError("sem rede")):
            self.d.corrigir_falando(b"", time.time())
        self.assert_recusou()

    def test_tecla_digitada_depois_do_colar_esquece_o_trecho(self):
        self.ditar()
        self.d.esquecer()  # o listener viu uma tecla comum
        u = self.corrigir()
        u.assert_not_called()
        self.assert_recusou()

    def test_colar_que_falhou_nao_fica_para_corrigir(self):
        self.d.plat.colar.side_effect = lambda t: False  # área de transferência ocupada
        self.ditar()
        self.assertIsNone(self.d.ultimo)

    def test_troca_que_falhou_acende_vermelho_e_esquece(self):
        self.ditar()
        self.d.plat.substituir.side_effect = lambda n, t: False
        self.corrigir()
        self.assertEqual(self.d.LUZ.definir.call_args.args, ("erro",))
        self.d.historico.editar.assert_not_called()
        self.assertIsNone(self.d.ultimo)

    def test_quebra_de_linha_do_trecho_fica(self):
        self.ditar("Reunião na terça às 10\n")  # terminou com "nova linha"
        self.corrigir()
        self.assertEqual(self.campo[-1], ("substituir", len("Reunião na terça às 10\n "), "Reunião na quarta às 10\n "))

    def test_as_teclas_do_proprio_colar_nao_esquecem(self):
        d = self.d
        d.plat.colar.side_effect = lambda t: d.esquecer() or True  # o Ctrl+V que o app manda passa pelo listener
        self.ditar()
        self.assertIsNotNone(d.ultimo)

    def test_digitou_enquanto_a_ia_respondia_nao_troca(self):
        self.ditar()

        def responde_depois_de_digitar(*_a, **_k):
            self.d.esquecer()
            return resposta("Reunião na quarta às 10")

        self.corrigir(ia={"side_effect": responde_depois_de_digitar})
        self.assert_recusou()

    def test_fora_da_janela_ou_em_outro_app_recusa(self):
        self.ditar()
        self.corrigir(quando=time.time() + corrigir.JANELA_S + 1)
        self.assert_recusou()
        self.app = "code"
        self.corrigir()
        self.assert_recusou()

    def test_atalho_ainda_apertado_recusa(self):
        self.ditar()
        self.apertado = lambda: True
        self.corrigir()
        self.assert_recusou()

    def test_digitou_enquanto_esperava_soltar_os_modificadores_nao_troca(self):
        self.ditar()

        def digita_e_solta():
            self.d.esquecer()  # a tecla chegou ao campo: o tamanho do trecho não vale mais
            return False

        self.apertado = digita_e_solta
        self.corrigir()
        self.assert_recusou()

    def test_atalho_sem_trecho_recusa_na_hora_sem_gravar(self):
        d = self.d
        with mock.patch.object(d, "iniciar_fluxo") as fluxo:
            d.comecar("corrigir")
        fluxo.assert_not_called()
        self.assertFalse(d.gravando)
        self.assert_recusou()

    def test_colar_ultimo_tambem_pode_ser_corrigido(self):
        d = self.d
        with mock.patch.object(d.historico, "listar", return_value=[{"id": 3, "texto": "Reunião na terça às 10"}]):
            d.colar_ultimo()
            fim = time.time() + 1
            while d.ultimo is None and time.time() < fim:
                time.sleep(0.01)
        self.corrigir()
        self.assertEqual(self.campo[-1][0], "substituir")
        d.historico.editar.assert_called_once_with(3, "Reunião na quarta às 10")


if __name__ == "__main__":
    unittest.main()
