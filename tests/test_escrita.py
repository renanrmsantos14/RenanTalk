"""Testes da IA no texto (modos, fallback) e do atalho de traduzir. Rodar: python3 -m unittest discover -s tests"""
import importlib.machinery
import importlib.util
import io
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
import escrita  # noqa: E402


class Modo(unittest.TestCase):
    def test_app_escolhe_o_modo_e_o_resto_usa_o_padrao(self):
        a = ajustes.normalizar({"modo": "revisado"})
        self.assertEqual(escrita.modo_para("OUTLOOK", a), "formal")
        self.assertEqual(escrita.modo_para("WhatsApp.Root", a), "whatsapp")
        self.assertEqual(escrita.modo_para("code", a), "literal")
        self.assertEqual(escrita.modo_para("firefox", a), "revisado")
        self.assertEqual(escrita.modo_para("", a), "revisado")
        self.assertEqual(escrita.modo_para("olk", a), "formal")  # Outlook novo
        b = ajustes.normalizar({"modos_apps": {"code": "literal", "vscode": "revisado"}})
        self.assertEqual(escrita.modo_para("vscode", b), "revisado")  # o nome mais específico vale

    def test_ajustes_invalidos_voltam_ao_padrao(self):
        a = ajustes.normalizar({"modo": "poesia", "modos_apps": {" Slack ": "whatsapp", "x": "poesia", "": "formal"}})
        self.assertEqual(a["modo"], "literal")
        self.assertEqual(a["modos_apps"], {"slack": "whatsapp"})
        self.assertEqual(ajustes.normalizar({"modos_apps": []})["modos_apps"], {})


def resposta(conteudo):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": conteudo}}]}).encode())


class Aplicar(unittest.TestCase):
    def test_literal_nao_chama_a_ia(self):
        with mock.patch("urllib.request.urlopen") as u:
            self.assertEqual(escrita.aplicar("oi", "literal"), ("oi", "literal"))
        u.assert_not_called()

    def test_reescreve_com_o_modo_e_tira_as_marcacoes(self):
        longo = "ola tudo bem a reunião fica para amanhã às dez horas"
        with mock.patch("urllib.request.urlopen", return_value=resposta(" <ditado>Olá, às 10 h?</ditado> ")) as u:
            self.assertEqual(escrita.aplicar(longo, "revisado"), ("Olá, às 10 h?", "revisado"))
        corpo = json.loads(u.call_args.args[0].data)
        self.assertEqual(corpo["model"], escrita.MODELO_RAPIDO)
        self.assertEqual((corpo["reasoning_effort"], corpo["include_reasoning"]), ("low", False))
        self.assertIn(f"<ditado>{longo}</ditado>", corpo["messages"][1]["content"])
        self.assertIn("Nunca responda", corpo["messages"][0]["content"])

    def test_modelo_pelo_modo(self):
        for modo, modelo in (("revisado", escrita.MODELO_RAPIDO), ("whatsapp", escrita.MODELO_RAPIDO),
                             ("formal", escrita.MODELO), ("ingles", escrita.MODELO)):
            with self.subTest(modo=modo), mock.patch("urllib.request.urlopen", return_value=resposta("ok")) as u:
                escrita.aplicar("um texto qualquer com bem mais de sete palavras aqui", modo)
                self.assertEqual(json.loads(u.call_args.args[0].data)["model"], modelo)

    def test_curto_e_limpo_pula_a_ia_so_no_revisado(self):
        with mock.patch("urllib.request.urlopen") as u:
            self.assertEqual(escrita.aplicar("hã ok pode mandar", "revisado"), ("Ok pode mandar.", "revisado"))
            self.assertEqual(escrita.aplicar("tudo certo?", "revisado"), ("Tudo certo?", "revisado"))
        u.assert_not_called()
        self.assertFalse(escrita.curto_e_limpo("na verdade é amanhã"))  # autocorreção falada: precisa da IA
        self.assertFalse(escrita.curto_e_limpo("um pão dois leites"))  # lista falada
        self.assertFalse(escrita.curto_e_limpo("uma frase com oito palavras inteiras aqui sim"))
        with mock.patch("urllib.request.urlopen", return_value=resposta("Ok.")) as u:
            escrita.aplicar("ok pode mandar", "formal")  # formal sempre passa pela IA
        u.assert_called_once()

    def test_falha_ou_resposta_vazia_cola_o_literal(self):
        for efeito in (OSError("sem rede"), None):
            with self.subTest(efeito=efeito), mock.patch("urllib.request.urlopen", side_effect=efeito,
                                                         return_value=resposta("  ")), \
                    mock.patch.object(escrita, "log") as log:
                self.assertEqual(escrita.aplicar("texto cru", "formal"), ("texto cru", "literal"))
                self.assertNotIn("texto cru", log.call_args.args[0])  # o log nunca leva o conteúdo

    def test_demorou_mais_que_o_limite_cola_o_literal(self):
        def lenta(*_a, **_k):
            time.sleep(0.5)
            return resposta("tarde demais")

        with mock.patch.object(escrita, "LIMITE_S", 0.1), mock.patch("urllib.request.urlopen", side_effect=lenta):
            inicio = time.time()
            self.assertEqual(escrita.aplicar("rápido", "whatsapp"), ("rápido", "literal"))
            self.assertLess(time.time() - inicio, 0.4)


class AtalhoTraduzir(unittest.TestCase):
    DITAR, COLAR, TRADUZIR = ("ctrl", "win"), ("alt", "win", "v"), ("shift", "win")

    def ev(self, c, nome, descer, gravando):
        return c.evento(nome, descer, self.DITAR, gravando, self.COLAR, self.TRADUZIR)

    def test_segurar_traduz_e_soltar_para(self):
        c = ajustes.Casador()
        self.assertIsNone(self.ev(c, "shift", True, False))
        self.assertEqual(self.ev(c, "win", True, False), "traduzir")
        self.assertIsNone(self.ev(c, "shift", True, True))  # repetição da tecla segurada
        self.assertEqual(self.ev(c, "shift", False, True), "parar")

    def test_ditar_continua_igual_e_outra_tecla_cancela(self):
        c = ajustes.Casador()
        self.ev(c, "ctrl", True, False)
        self.assertEqual(self.ev(c, "win", True, False), "iniciar")
        self.assertEqual(self.ev(c, "shift", True, True), "outra")  # shift é do traduzir, não do ditar
        self.assertEqual(self.ev(c, "ctrl", False, True), "parar")

    def test_padrao_e_conflitos(self):
        self.assertEqual(ajustes.normalizar({})["atalho_traduzir"], "shift+win")
        self.assertEqual(ajustes.normalizar({"atalho_traduzir": "ctrl+win+t"})["atalho_traduzir"], "shift+win")
        # o de ditar ocupou o padrão do traduzir: traduzir fica desligado em vez de disparar no lugar do outro
        self.assertEqual(ajustes.normalizar({"atalho_ditar": "shift+win"})["atalho_traduzir"], "")


class Fluxo(unittest.TestCase):
    """transcrever_e_colar de ponta a ponta, com o Whisper, a área de transferência e a rede simulados."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("DISPLAY", ":0")
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ditado.pyw")
        loader = importlib.machinery.SourceFileLoader("ditado", caminho)
        cls.d = importlib.util.module_from_spec(importlib.util.spec_from_loader("ditado", loader))
        loader.exec_module(cls.d)

    def rodar(self, app, em_ingles=False, ia=None, texto="ola tudo bem", selecao=""):
        d = self.d
        with mock.patch.object(d, "transcrever", return_value=texto), \
                mock.patch.object(d.plat, "app_ativo", return_value=app), \
                mock.patch.object(d.plat, "colar") as colar, \
                mock.patch.object(d.plat, "enter") as self.enter, \
                mock.patch.object(d.plat, "copiar_selecao", return_value=selecao) as self.copiar, \
                mock.patch.object(d.plat, "modificador_apertado", return_value=False), \
                mock.patch.object(d.plat, "bipe") as self.bipe, \
                mock.patch.object(d.historico, "gravar") as gravar, \
                mock.patch.object(d.ajustes, "ler", return_value=ajustes.normalizar({})), \
                mock.patch("urllib.request.urlopen", **ia) as u:
            d.transcrever_e_colar(b"", 1.0, em_ingles)
        if not colar.called:
            gravar.assert_not_called()
            return None, None, u
        return colar.call_args.args[0], gravar.call_args.kwargs["modo"], u

    def test_aperta_enter_cola_sem_espaco_e_manda_enter(self):
        colado, modo, _ = self.rodar("firefox", ia={}, texto="Chego em 5 minutos, aperta enter.")
        self.assertEqual((colado, modo), ("PROVA: quebrado de proposito", "literal"))
        self.enter.assert_called_once()
        colado, _, _ = self.rodar("firefox", ia={}, texto="Aperta Enter.")  # só o comando: só o Enter
        self.assertIsNone(colado)
        self.enter.assert_called_once()
        self.rodar("firefox", ia={}, texto="o enter do teclado quebrou")
        self.enter.assert_not_called()

    def test_ei_renan_reescreve_a_selecao(self):
        colado, modo, u = self.rodar("firefox", ia={"return_value": resposta("Prezado João,")},
                                     texto="Ei Renan, deixa isso formal.", selecao="fala joão")
        self.assertEqual((colado, modo), ("Prezado João, ", "comando"))
        self.copiar.assert_called_once()
        self.assertIn("fala joão", json.loads(u.call_args.args[0].data)["messages"][1]["content"])

    def test_ei_renan_com_ia_fora_nao_cola_a_instrucao(self):
        colado, _, _ = self.rodar("firefox", ia={"side_effect": OSError("x")}, texto="Ei Renan, deixa formal.")
        self.assertIsNone(colado)
        self.bipe.assert_called_once_with(300, 150)

    def test_app_com_modo_reescreve_e_grava_o_modo(self):
        colado, modo, _ = self.rodar("OUTLOOK.EXE", ia={"return_value": resposta("Olá, tudo bem?")})
        self.assertEqual((colado, modo), ("Olá, tudo bem? ", "formal"))

    def test_padrao_literal_nao_chama_a_ia(self):
        colado, modo, u = self.rodar("firefox", ia={})
        self.assertEqual((colado, modo), ("ola tudo bem ", "literal"))
        u.assert_not_called()
        self.bipe.assert_not_called()

    def test_traduzir_ignora_o_modo_do_app(self):
        colado, modo, u = self.rodar("code", em_ingles=True, ia={"return_value": resposta("Hi, how are you?")})
        self.assertEqual((colado, modo), ("Hi, how are you? ", "ingles"))
        self.assertIn("inglês", json.loads(u.call_args.args[0].data)["messages"][0]["content"])

    def test_ia_fora_do_ar_cola_o_literal(self):
        colado, modo, _ = self.rodar("whatsapp", ia={"side_effect": OSError("sem rede")})
        self.assertEqual((colado, modo), ("ola tudo bem ", "literal"))
        self.bipe.assert_called_once_with(300, 150)  # a falha não passa em silêncio


class ConferirModelos(unittest.TestCase):
    def conferir(self, ids, chave="k"):
        import comum
        resposta = io.BytesIO(json.dumps({"data": [{"id": i, "active": True} for i in ids]}).encode())
        with mock.patch.object(comum, "ler_chave", return_value=chave), \
                mock.patch.object(comum.urllib.request, "urlopen", return_value=resposta) as rede, \
                mock.patch.object(comum, "log") as log:
            comum.conferir_modelos("whisper-large-v3", escrita.MODELO)
        return [c.args[0] for c in log.call_args_list], rede

    def test_modelo_desligado_vai_ao_log(self):
        linhas, _ = self.conferir(["whisper-large-v3"])
        self.assertEqual(len(linhas), 1)
        self.assertIn(escrita.MODELO, linhas[0])

    def test_todos_ativos_ou_sem_chave_nao_avisa(self):
        self.assertEqual(self.conferir(["whisper-large-v3", escrita.MODELO])[0], [])
        linhas, rede = self.conferir([], chave="")
        self.assertEqual(linhas, [])
        rede.assert_not_called()


class Comando(unittest.TestCase):
    def test_separar_comando(self):
        self.assertEqual(escrita.separar_comando("Ei, Renan, deixa mais formal."), "deixa mais formal.")
        self.assertEqual(escrita.separar_comando("ok renan escreve um convite"), "escreve um convite")
        self.assertIsNone(escrita.separar_comando("o Renan disse ei"))
        self.assertIsNone(escrita.separar_comando("Ei Renan"))  # sem instrução não é comando

    def test_com_e_sem_selecao(self):
        with mock.patch("urllib.request.urlopen", return_value=resposta("Prezado,")) as u:
            self.assertEqual(escrita.comandar("deixa formal", "oi cara"), "Prezado,")
        corpo = json.loads(u.call_args.args[0].data)
        self.assertEqual(corpo["model"], escrita.MODELO)
        self.assertIn("oi cara", corpo["messages"][1]["content"])
        self.assertIn("deixa formal", corpo["messages"][1]["content"])
        with mock.patch("urllib.request.urlopen", return_value=resposta("Convite")) as u:
            self.assertEqual(escrita.comandar("escreve um convite", ""), "Convite")
        self.assertEqual(json.loads(u.call_args.args[0].data)["messages"][0]["content"], escrita.GERAR)

    def test_falha_devolve_none_sem_logar_conteudo(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("x")), mock.patch.object(escrita, "log") as log:
            self.assertIsNone(escrita.comandar("deixa formal", "segredo"))
        self.assertNotIn("segredo", log.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
