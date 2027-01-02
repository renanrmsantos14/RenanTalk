"""Testes de ajustes.json, bipe, idioma, microfone e atalho. Rodar: python3 -m unittest discover -s tests"""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = TMP  # nunca toca nos ajustes reais (Linux e Windows)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import comum  # noqa: E402
import ajustes  # noqa: E402


def gravar(conteudo: str) -> None:
    with open(ajustes.ARQ_AJUSTES, "w", encoding="utf-8") as f:
        f.write(conteudo)
    os.utime(ajustes.ARQ_AJUSTES, ns=(0, __import__("time").time_ns()))


class Ajustes(unittest.TestCase):
    def setUp(self):
        if os.path.exists(ajustes.ARQ_AJUSTES):
            os.remove(ajustes.ARQ_AJUSTES)
        ajustes._cache["mtime"] = -1

    def test_ausente_usa_padroes(self):
        self.assertEqual(ajustes.ler(), ajustes.PADROES)

    def test_corrompido_usa_padroes_e_loga(self):
        gravar("{nao é json")
        self.assertEqual(ajustes.ler(), ajustes.PADROES)
        with open(comum.ARQ_LOG, encoding="utf-8") as f:
            self.assertIn("ilegível", f.read())

    def test_chave_desconhecida_preservada(self):
        gravar(json.dumps({"volume": 10, "modos": {"app": "formal"}}))
        ajustes.salvar({"volume": 30})
        with open(ajustes.ARQ_AJUSTES, encoding="utf-8") as f:
            dados = json.load(f)
        self.assertEqual(dados["modos"], {"app": "formal"})
        self.assertEqual(dados["volume"], 30)
        self.assertFalse(os.path.exists(ajustes.ARQ_AJUSTES + ".tmp"))

    def test_atalho_invalido_vira_padrao(self):
        gravar(json.dumps({"atalho_ditar": "ctrl"}))
        self.assertEqual(ajustes.ler()["atalho_ditar"], "ctrl+win")

    def test_atalho_colar_padrao_invalido_e_igual(self):
        self.assertEqual(ajustes.ler()["atalho_colar"], "alt+win+v")
        for ruim in ("v", "alt+win+v+x", 5, ["alt", "win"], "ctrl+win", "ctrl+win+h"):  # inválidos, igual ou contendo o de ditar (ctrl+win)
            gravar(json.dumps({"atalho_colar": ruim}))
            ajustes._cache["mtime"] = -1
            self.assertEqual(ajustes.ler()["atalho_colar"], "alt+win+v", ruim)
        with open(comum.ARQ_LOG, encoding="utf-8") as f:
            self.assertIn("atalho_colar inválido ou em conflito", f.read())
        gravar(json.dumps({"atalho_colar": "Super+Alt+H"}))
        ajustes._cache["mtime"] = -1
        self.assertEqual(ajustes.ler()["atalho_colar"], "alt+win+h")

    def test_luz_tema_notificacoes_padroes(self):
        a = ajustes.ler()
        self.assertEqual(a["luz"], {"ligada": True, "cor": "azul", "espessura": "media", "posicao": "embaixo"})
        self.assertEqual((a["tema"], a["notificacoes"]), ("sistema", True))

    def test_luz_tema_notificacoes_validos_e_invalidos(self):
        gravar(json.dumps({"luz": {"ligada": False, "cor": "roxo", "espessura": "grossa", "posicao": "topo"},
                           "tema": "escuro", "notificacoes": False}))
        a = ajustes.ler()
        self.assertEqual(a["luz"], {"ligada": False, "cor": "roxo", "espessura": "grossa", "posicao": "topo"})
        self.assertEqual((a["tema"], a["notificacoes"]), ("escuro", False))
        # inválidos voltam ao padrão, campo a campo (o que estava certo fica)
        gravar(json.dumps({"luz": {"ligada": "sim", "cor": "rosa", "espessura": "grossa", "posicao": 3, "extra": 1},
                           "tema": "azul", "notificacoes": "não"}))
        a = ajustes.ler()
        self.assertEqual(a["luz"], {"ligada": True, "cor": "azul", "espessura": "grossa", "posicao": "embaixo", "extra": 1})
        self.assertEqual((a["tema"], a["notificacoes"]), ("sistema", True))
        gravar(json.dumps({"luz": "verde"}))  # tipo errado inteiro
        self.assertEqual(ajustes.ler()["luz"], ajustes.PADROES["luz"])

    def test_padroes_da_luz_nao_sao_alterados_por_quem_le(self):
        ajustes.ler()["luz"]["cor"] = "verde"  # mutação do chamador não pode vazar para os padrões
        self.assertEqual(ajustes.PADROES["luz"]["cor"], "azul")

    def test_atalho_desligado_nao_dispara_guarda_teclas_e_nao_bloqueia(self):
        gravar(json.dumps({"atalho_ditar": "ctrl+win", "atalho_colar": "alt+win+c",
                           "atalhos_desligados": ["atalho_corrigir", "atalho_ditar", "x"]}))
        a = ajustes.ler()
        self.assertEqual(a["atalhos_desligados"], ["atalho_corrigir"])  # o de ditar não desliga
        self.assertEqual(a["atalho_corrigir"], "alt+win+c")  # guardado para religar
        self.assertEqual(ajustes.alvos(a), (("ctrl", "win"), ("alt", "win", "c"), ("shift", "win"), None))
        ajustes.salvar({"volume": 30})
        ajustes._cache["mtime"] = -1
        self.assertEqual(ajustes.ler()["atalhos_desligados"], ["atalho_corrigir"])
        c, (ditar, colar, traduzir, _) = ajustes.Casador(), ajustes.alvos(a)
        c.evento("shift", True, ditar, False, colar, None, None)
        self.assertIsNone(c.evento("win", True, ditar, False, colar, None, None))

    def test_em_conflito_ate_no_padrao_fica_desligado_e_nao_bloqueia(self):
        a = ajustes.normalizar({"atalho_ditar": "alt+win", "atalho_colar": "alt+v"})
        self.assertEqual((a["atalhos_desligados"], a["atalho_corrigir"]), (["atalho_corrigir"], "alt+win+c"))

    def test_desligados_invalido_vira_lista_vazia(self):
        for ruim in (None, "atalho_colar", 5, {"atalho_colar": True}):
            self.assertEqual(ajustes.normalizar({"atalhos_desligados": ruim})["atalhos_desligados"], [], ruim)

    def test_instalacao_nova_so_ditar_e_colar(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ajustes, "PASTA", d), \
                mock.patch.object(ajustes, "ARQ_AJUSTES", os.path.join(d, "ajustes.json")):
            ajustes.preparar_instalacao_nova()
            self.assertEqual(ajustes.alvos(ajustes.ler())[2:], (None, None))
            os.remove(ajustes.ARQ_AJUSTES)
            open(os.path.join(d, "chave.txt"), "w").close()  # quem já usava sem nunca mexer nos ajustes
            ajustes.preparar_instalacao_nova()
            self.assertFalse(os.path.exists(ajustes.ARQ_AJUSTES))

    def test_validar_atalho(self):
        v = ajustes.validar_atalho
        self.assertEqual(v("Super+Ctrl"), ("ctrl", "win"))
        self.assertEqual(v("ctrl+alt+d"), ("ctrl", "alt", "d"))
        for ruim in ("ctrl", "ctrl+ctrl", "d+e", "ctrl+ç", "", None, "d+f1",
                     "shift+a", "shift+space", "ctrl+v", "V+Ctrl", "ctrl+c", "alt+f4", "ctrl+f01",
                     "alt+shift+win", "alt+shift", "win+l", "win+space", "alt+space"):  # do sistema
            self.assertIsNone(v(ruim), ruim)
        for a in ajustes.ATALHOS:  # os padrões continuam válidos
            self.assertIsNotNone(v(ajustes.PADROES[a]), a)

    def test_atalho_contido_no_outro_conflita(self):
        self.assertTrue(ajustes.atalhos_conflitam("ctrl+win", "ctrl+win+v"))
        self.assertTrue(ajustes.atalhos_conflitam("ctrl+win+v", "ctrl+win"))
        self.assertFalse(ajustes.atalhos_conflitam("ctrl+win", "alt+win+v"))
        self.assertEqual(ajustes.normalizar({"atalho_colar": "ctrl+win+v"})["atalho_colar"], "alt+win+v")


    def test_abaixar_outros_padrao_validos_e_invalidos(self):
        a = ajustes.ler()
        self.assertEqual((a["abaixar_outros"], a["volume_outros"]), (False, 30))
        gravar(json.dumps({"abaixar_outros": True, "volume_outros": 150}))
        a = ajustes.ler()
        self.assertEqual((a["abaixar_outros"], a["volume_outros"]), (True, 100))
        gravar('{"abaixar_outros": "sim", "volume_outros": NaN}')
        a = ajustes.ler()
        self.assertEqual((a["abaixar_outros"], a["volume_outros"]), (False, 30))


class Som(unittest.TestCase):
    def test_lista_so_microfones_que_abrem_a_16k(self):
        sd = mock.MagicMock()
        sd.query_devices.side_effect = lambda kind=None: {"name": "Mic USB"} if kind else [
            {"index": 0, "name": "Mic USB", "max_input_channels": 1},
            {"index": 1, "name": "Mic WDM-KS", "max_input_channels": 2},
            {"index": 2, "name": "Alto-falante", "max_input_channels": 0},
        ]
        sd.check_input_settings.side_effect = lambda device, **_: None if device == 0 else (_ for _ in ()).throw(ValueError())
        with mock.patch.dict(sys.modules, {"sounddevice": sd}):
            self.assertEqual(ajustes.listar_entradas(), [{"nome": "Mic USB", "padrao": True}])

    def test_pico_proporcional_ao_volume(self):
        self.assertAlmostEqual(float(abs(ajustes.onda_bipe(880, 60, 30)).max()), 0.3, delta=0.01)
        self.assertEqual(float(abs(ajustes.onda_bipe(880, 60, 0)).max()), 0.0)

    def test_indice_wasapi(self):
        apis = [{"name": "MME", "default_input_device": 0}, {"name": "Windows WASAPI", "default_input_device": 3}]
        devs = [{"name": "Microfone (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 2},
                {"name": "Microfone (HyperX QuadCast S - ", "hostapi": 0, "max_input_channels": 2},  # MME: 31 letras
                {"name": "Alto-falantes (Realtek)", "hostapi": 1, "max_input_channels": 0},
                {"name": "Microfone (Realtek(R) Audio)", "hostapi": 1, "max_input_channels": 2},
                {"name": "Microfone (HyperX QuadCast S - Chat)", "hostapi": 1, "max_input_channels": 1}]
        self.assertEqual(ajustes.indice_wasapi("", devs, apis), 3)
        self.assertEqual(ajustes.indice_wasapi("Microfone (Realtek(R) Audio)", devs, apis), 3)
        self.assertEqual(ajustes.indice_wasapi("Microfone (HyperX QuadCast S - ", devs, apis), 4)
        self.assertIsNone(ajustes.indice_wasapi("Mic USB", devs, apis))
        self.assertIsNone(ajustes.indice_wasapi("", devs, apis[:1]))  # sem WASAPI (Linux)
        self.assertIsNone(ajustes.indice_wasapi("", devs, [apis[0], {"name": "Windows WASAPI", "default_input_device": -1}]))

    def test_wav_do_bipe_tem_o_tom_inteiro(self):
        import wave

        import numpy as np
        with wave.open(io.BytesIO(ajustes.wav_bipe(880, 60, 30))) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, ajustes.FREQ_BIPE_TAXA))
            self.assertEqual(w.getnframes(), int(ajustes.FREQ_BIPE_TAXA * 0.06))
            pico = abs(np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.int32)).max()
        self.assertAlmostEqual(pico / 32767, 0.3, delta=0.01)

    def test_volume_zero_nao_toca(self):
        sd = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"sounddevice": sd}), mock.patch.object(ajustes, "ler", return_value={"volume": 0}):
            ajustes.bipe(880, 60)
        sd.play.assert_not_called()
        with mock.patch.dict(sys.modules, {"sounddevice": sd}), mock.patch.object(ajustes, "ler", return_value={"volume": 30}):
            ajustes.bipe(880, 60)
        sd.play.assert_called_once()
        self.assertAlmostEqual(float(abs(sd.play.call_args[0][0]).max()), 0.3, delta=0.01)


class SaidaBipe(unittest.TestCase):
    """Saída do bipe aberta sob demanda: abre no primeiro bipe, reaproveita nos seguintes e fecha sem uso."""

    def setUp(self):
        import numpy as np
        self.np = np
        self.aberturas = []

        def abrir(callback):
            fluxo = mock.MagicMock(active=True)
            self.aberturas.append((fluxo, callback))
            return fluxo
        self.saida = ajustes.SaidaBipe(abrir)
        self.addCleanup(self.saida.fechar)

    def test_abre_uma_vez_e_toca_em_ordem(self):
        np = self.np
        self.assertTrue(self.saida.tocar(np.ones(5, np.float32), 5))
        self.assertTrue(self.saida.tocar(np.full(3, 2, np.float32), 5))
        self.assertEqual(len(self.aberturas), 1)
        _fluxo, callback = self.aberturas[0]
        bloco = np.full((4, 1), 9, np.float32)
        callback(bloco, 4, None, None)
        self.assertEqual(bloco[:, 0].tolist(), [1, 1, 1, 1])
        callback(bloco, 4, None, None)
        self.assertEqual(bloco[:, 0].tolist(), [1, 2, 2, 2])
        callback(bloco, 4, None, None)
        self.assertEqual(bloco[:, 0].tolist(), [0, 0, 0, 0])  # fila vazia: silêncio

    def test_fecha_depois_do_tempo_sem_bipe(self):
        self.saida.tocar(self.np.ones(5, self.np.float32), 0.002)  # 0,12 s
        fluxo, _ = self.aberturas[0]
        self.assertIsNotNone(self.saida._fluxo)
        import time
        limite = time.monotonic() + 5  # espera o timer sem depender de a máquina estar ociosa
        while self.saida._fluxo is not None and time.monotonic() < limite:
            time.sleep(0.02)
        self.assertIsNone(self.saida._fluxo)
        fluxo.close.assert_called_once()

    def test_timer_antigo_nao_fecha_a_saida_reaproveitada(self):
        self.saida.tocar(self.np.ones(5, self.np.float32), 5)
        antigo = self.saida._timer
        self.saida.tocar(self.np.ones(5, self.np.float32), 5)  # chegou enquanto o antigo disparava
        self.saida.fechar(antigo)
        self.assertIsNotNone(self.saida._fluxo)
        self.assertEqual(len(self.saida._fila), 2)

    def test_active_que_levanta_reabre(self):
        self.saida.tocar(self.np.ones(5, self.np.float32), 5)
        type(self.aberturas[0][0]).active = mock.PropertyMock(side_effect=RuntimeError("dispositivo inválido"))
        self.assertTrue(self.saida.tocar(self.np.ones(5, self.np.float32), 5))
        self.assertEqual(len(self.aberturas), 2)

    def test_reabre_se_a_saida_parou_sozinha(self):
        self.saida.tocar(self.np.ones(5, self.np.float32), 5)
        self.aberturas[0][0].active = False  # dispositivo sumiu
        self.saida.tocar(self.np.ones(5, self.np.float32), 5)
        self.assertEqual(len(self.aberturas), 2)
        self.aberturas[0][0].close.assert_called_once()

    def test_saida_que_nao_abre_devolve_false(self):
        saida = ajustes.SaidaBipe(mock.MagicMock(side_effect=OSError("sem dispositivo")))
        self.assertFalse(saida.tocar(self.np.ones(5, self.np.float32), 5))
        self.assertIsNone(saida._fluxo)

    def test_minutos_normalizados(self):
        for bruto, esperado in ((None, 5), (0, 0), (12.7, 12), (999, 60), (-3, 0), (True, 5), ("10", 5)):
            dados = dict(ajustes.PADROES, saida_aberta_min=bruto)
            self.assertEqual(ajustes.normalizar(dados)["saida_aberta_min"], esperado, bruto)


class Atalho(unittest.TestCase):
    def rodar(self, alvo, passos, gravando_apos=("iniciar",)):
        c, gravando, saidas = ajustes.Casador(), False, []
        for nome, desceu in passos:
            r = c.evento(nome, desceu, alvo, gravando)
            if r == "iniciar":
                gravando = True
            elif r == "parar":
                gravando = False
            saidas.append(r)
        return saidas

    def test_ctrl_alt(self):
        s = self.rodar(("ctrl", "alt"), [("ctrl", True), ("alt", True), ("alt", False)])
        self.assertEqual(s, [None, "iniciar", "parar"])

    def test_ctrl_win_nao_dispara_com_alt(self):
        s = self.rodar(("ctrl", "win"), [("ctrl", True), ("alt", True), ("win", True)])
        self.assertEqual(s, [None, None, None])

    def test_outra_tecla_cancela(self):
        s = self.rodar(("ctrl", "win"), [("ctrl", True), ("win", True), ("x", True), ("win", False)])
        self.assertEqual(s, [None, "iniciar", "outra", "parar"])

    def test_modificadores_mais_tecla(self):
        s = self.rodar(("ctrl", "alt", "d"), [("ctrl", True), ("alt", True), ("d", True), ("d", False)])
        self.assertEqual(s, [None, None, "iniciar", "parar"])

    def test_maos_livres_travado_so_o_atalho_encerra(self):
        c = ajustes.Casador()
        ev = lambda n, d: c.evento(n, d, ("ctrl", "win"), True, travado=True)
        self.assertEqual(ev("x", True), "digitou")  # digitar com o ditado travado não cancela
        self.assertEqual(ev("x", False), None)
        self.assertIsNone(ev("ctrl", True))
        self.assertIsNone(ev("win", True))
        self.assertEqual(ev("win", False), "parar")


class AtalhoColar(unittest.TestCase):
    DITAR, COLAR = ("ctrl", "win"), ("alt", "win", "v")

    def passos(self, passos, gravando=False):
        c, saidas = ajustes.Casador(), []
        for nome, desceu in passos:
            saidas.append(c.evento(nome, desceu, self.DITAR, gravando, self.COLAR))
        return saidas

    def test_colar_e_ditar_separados(self):
        self.assertEqual(self.passos([("alt", True), ("win", True), ("v", True), ("v", False)]), [None, None, "colar", None])
        self.assertEqual(self.passos([("ctrl", True), ("win", True), ("win", False)]), [None, "iniciar", None])

    def test_colar_nao_repete_com_a_tecla_segurada(self):
        s = self.passos([("alt", True), ("win", True), ("v", True), ("v", True), ("v", False), ("v", True)])
        self.assertEqual(s, [None, None, "colar", None, None, "colar"])

    def test_tecla_do_colar_sozinha_ou_com_modificadores_errados_nao_dispara(self):
        self.assertEqual(self.passos([("v", True), ("v", False)]), ["digitou", None])  # só digitação
        self.assertEqual(self.passos([("ctrl", True), ("alt", True), ("v", True)]), [None, None, "digitou"])

    def test_outra_tecla_continua_cancelando_o_ditado(self):
        c, g = ajustes.Casador(), False
        saidas = []
        for nome, d in [("ctrl", True), ("win", True), ("v", True), ("win", False)]:  # v é do colar, mas está gravando
            r = c.evento(nome, d, self.DITAR, g, self.COLAR)
            g = True if r == "iniciar" else (False if r == "parar" else g)
            saidas.append(r)
        self.assertEqual(saidas, [None, "iniciar", "outra", "parar"])

    def test_colar_ignorado_gravando_e_igual_ao_de_ditar(self):
        self.assertNotIn("colar", self.passos([("alt", True), ("win", True), ("v", True)], gravando=True))
        c = ajustes.Casador()
        self.assertEqual([c.evento(n, True, self.DITAR, False, self.DITAR) for n in ("ctrl", "win")], [None, "iniciar"])

    def test_esperar_soltar(self):
        c = ajustes.Casador()
        c.evento("alt", True, self.DITAR, False, self.COLAR)
        c.evento("alt", False, self.DITAR, False, self.COLAR)
        c.esperar_soltar(0.2)  # já solto: volta na hora
        c.apertadas.add("win")
        import time
        t0 = time.time()
        c.esperar_soltar(0.1)
        self.assertGreaterEqual(time.time() - t0, 0.09)


class Ditado(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("DISPLAY", ":0")
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ditado.pyw")
        loader = importlib.machinery.SourceFileLoader("ditado", caminho)
        spec = importlib.util.spec_from_loader("ditado", loader)
        cls.d = importlib.util.module_from_spec(spec)
        loader.exec_module(cls.d)

    def corpo(self, idioma):
        capturado = {}

        def falso(caminho, corpo, cabecalhos, timeout=30):
            capturado["corpo"] = corpo
            return b'{"text": "oi"}'

        with mock.patch.object(self.d.ajustes, "ler", return_value={"idioma": idioma}), \
                mock.patch.object(self.d.rede, "post", falso):
            self.d.transcrever(b"\0\0")
        return capturado["corpo"]

    def test_idioma_no_multipart(self):
        self.assertNotIn(b'name="language"', self.corpo("auto"))
        self.assertRegex(self.corpo("en"), rb'name="language"\r\n\r\nen\r\n')

    def test_prompt_cabe_no_limite_com_contexto(self):
        vocab = ", ".join(f"Palavra{i}" for i in range(300))
        with mock.patch.object(self.d, "prompt_vocabulario", return_value=vocab):
            p = self.d.prompt("fim do pedaço anterior")
        self.assertLessEqual(len(p), self.d.LIMITE_VOCAB)
        self.assertTrue(p.endswith("fim do pedaço anterior"))

    def test_sem_rede_com_modelo_baixado_transcreve_offline(self):
        d, info = self.d, {}
        with mock.patch.object(d.ajustes, "ler", return_value={"idioma": "pt"}), \
                mock.patch.object(d.rede, "post", side_effect=urllib.error.URLError("sem dns")), \
                mock.patch.object(d.som, "offline_pronto", return_value=True), \
                mock.patch.object(d.som, "transcrever_offline", return_value="olá offline") as off:
            self.assertEqual(d.transcrever(b"\0\0" * 100, info=info), "olá offline")
        off.assert_called_once()
        self.assertTrue(info["offline"])

    def test_sem_cota_usa_o_modelo_local_sem_repetir(self):
        d = self.d
        erro = urllib.error.HTTPError("u", 429, "cota", None, None)
        for idioma, pronto, local, esperado in (("pt", True, "olá", "olá"), ("en", True, "olá", None),
                                                ("pt", False, "olá", None), ("pt", True, RuntimeError("modelo"), None),
                                                ("auto", True, "olá", "olá"), ("auto", True, "", None)):
            with self.subTest(idioma=idioma, pronto=pronto), \
                    mock.patch.object(d.ajustes, "ler", return_value={"idioma": idioma}), \
                    mock.patch.object(d.rede, "post", side_effect=erro) as post, \
                    mock.patch.object(d.som, "offline_pronto", return_value=pronto), \
                    mock.patch.object(d.som, "transcrever_offline", side_effect=[local]):
                if esperado:
                    self.assertEqual(d.transcrever(b"\0\0"), esperado)
                else:
                    with self.assertRaises(urllib.error.HTTPError):
                        d.transcrever(b"\0\0")
                post.assert_called_once()

    def test_cota_por_minuto_espera_e_tenta_de_novo(self):
        d = self.d
        for pedido, chamadas, esperado in (("6", 2, "da groq"), ("900", 1, "local")):
            erro = urllib.error.HTTPError("u", 429, "cota", {"retry-after": pedido}, None)
            with self.subTest(pedido=pedido), \
                    mock.patch.object(d.ajustes, "ler", return_value={"idioma": "pt"}), \
                    mock.patch.object(d.rede, "post", side_effect=[erro, b'{"text": "da groq"}']) as post, \
                    mock.patch.object(d.time, "sleep") as dormir, \
                    mock.patch.object(d.som, "offline_pronto", return_value=True), \
                    mock.patch.object(d.som, "transcrever_offline", return_value="local"):
                self.assertEqual(d.transcrever(b"\0\0"), esperado)
                self.assertEqual(post.call_count, chamadas)
                if chamadas == 2:
                    dormir.assert_called_once_with(6)

    def test_erro_da_groq_nao_vai_para_o_offline(self):
        d = self.d
        erro = urllib.error.HTTPError("u", 401, "chave", None, None)
        with mock.patch.object(d.ajustes, "ler", return_value={"idioma": "pt"}), \
                mock.patch.object(d.rede, "post", side_effect=erro), \
                mock.patch.object(d.som, "offline_pronto", return_value=True), \
                mock.patch.object(d.som, "transcrever_offline") as off, self.assertRaises(urllib.error.HTTPError):
            d.transcrever(b"\0\0")
        off.assert_not_called()

    def test_sem_rede_sem_modelo_levanta(self):
        d = self.d
        with mock.patch.object(d.ajustes, "ler", return_value={"idioma": "pt"}), \
                mock.patch.object(d.rede, "post", side_effect=urllib.error.URLError("sem dns")), \
                mock.patch.object(d.som, "offline_pronto", return_value=False), \
                self.assertRaises(urllib.error.URLError):
            d.transcrever(b"\0\0")

    def test_linha_tempos(self):
        linha = self.d.linha_tempos(4.25, 100.0, {"whisper": 100.61, "ia": 100.99, "colar": 101.035},
                                    {"formato": "flac", "bytes": 81234, "offline": False, "pedacos": None})
        self.assertEqual(linha, "tempos: gravar=4.2s whisper=610ms ia=380ms colar=45ms total=1035ms "
                                "formato=flac bytes=81234")
        self.assertEqual(self.d.linha_tempos(1, 5.0, {}, {"erro": "URLError"}),
                         "tempos: gravar=1.0s total=0ms erro=URLError")
        # total= vai até o Ctrl+V; a devolução da área de transferência fica de fora
        marcas = {"parar_fluxo": 100.02, "whisper": 100.62, "ia": 101.0, "colar": 101.05, "devolver": 101.35}
        self.assertEqual(self.d.linha_tempos(4.25, 100.0, marcas, {}), "tempos: gravar=4.2s parar_fluxo=20ms "
                         "whisper=600ms ia=380ms colar=50ms total=1050ms devolver=300ms")

    def colar_ultimo(self, itens, gravando=False):
        d = self.d
        d.gravando = gravando
        feito = d.threading.Event()
        com_fim = lambda *a, **k: feito.set() or True  # plat.colar devolve True quando cola
        with mock.patch.object(d.historico, "listar", return_value=itens), \
                mock.patch.object(d.plat, "campo_de_texto", return_value=None), \
                mock.patch.object(d.plat, "colar", side_effect=com_fim) as colar, \
                mock.patch.object(d.plat, "bipe", side_effect=com_fim) as bipe:
            d.colar_ultimo(0.01)
            feito.wait(1)
            d.time.sleep(0.05)
        d.gravando = False
        return colar, bipe

    def test_colar_ultimo_cola_o_texto_mais_recente(self):
        colar, bipe = self.colar_ultimo([{"texto": "oi, tudo bem?"}])
        colar.assert_called_once_with("oi, tudo bem? ")
        bipe.assert_not_called()

    def test_abaixar_volume_so_com_o_ajuste_ligado(self):
        d = self.d
        for ligado, chamadas in ((False, 0), (True, 1)):
            with mock.patch.object(d.ajustes, "ler", return_value={"abaixar_outros": ligado, "volume_outros": 25}), \
                    mock.patch.object(d.plat, "abaixar_outros", return_value=[]) as abaixar:
                d.abaixar_volume()
            self.assertEqual(abaixar.call_count, chamadas)
        abaixar.assert_called_once_with(0.25)

    @unittest.skipIf(sys.platform == "win32", "usa o pactl do Linux")
    def test_abaixar_e_restaurar_outros_no_linux(self):
        plat = self.d.plat
        volumes = {36: [65536, 65536], 40: [16384]}

        def pactl(cmd, **_):
            if cmd[1] == "set-sink-input-volume":
                if int(cmd[2]) not in volumes:
                    raise plat.subprocess.CalledProcessError(1, cmd)
                volumes[int(cmd[2])] = [int(v) for v in cmd[3:]]
                return mock.Mock()
            lista = [{"index": i, "properties": {}, "volume": {f"c{n}": {"value": x} for n, x in enumerate(v)}}
                     for i, v in volumes.items()]
            return mock.Mock(stdout=json.dumps(lista).encode())

        with mock.patch.object(plat.subprocess, "run", side_effect=pactl):
            feitos = plat.abaixar_outros(0.3)
            self.assertEqual(volumes, {36: [19661, 19661], 40: [4915]})
            volumes[40] = [25600]  # o Spotify reage e muda o próprio volume no meio do ditado
            volumes[50] = volumes.pop(36)  # e outro app fechou e abriu
            plat.restaurar_outros(feitos)
        self.assertEqual(volumes, {50: [19661, 19661], 40: [16384]})

    @unittest.skipIf(sys.platform == "win32", "usa o pactl do Linux")
    def test_volume_desce_e_sobe_aos_poucos(self):
        """Sem degrau: vários passos, sempre no mesmo sentido, terminando no valor exato."""
        plat = self.d.plat
        volumes = {36: [65536]}
        passos = []

        def pactl(cmd, **_):
            if cmd[1] == "set-sink-input-volume":
                volumes[int(cmd[2])] = [int(v) for v in cmd[3:]]
                passos.append(volumes[int(cmd[2])][0])
                return mock.Mock()
            lista = [{"index": i, "properties": {}, "volume": {"mono": {"value": v[0]}}} for i, v in volumes.items()]
            return mock.Mock(stdout=json.dumps(lista).encode())

        with mock.patch.object(plat.subprocess, "run", side_effect=pactl), \
                mock.patch("comum.time.sleep") as dorme:
            feitos = plat.abaixar_outros(0.45)
            descida, passos[:] = passos[:], []
            plat.restaurar_outros(feitos)
        self.assertGreater(len(descida), 5)
        self.assertEqual(descida, sorted(descida, reverse=True))
        self.assertEqual(descida[-1], round(65536 * 0.45))
        self.assertGreater(len(passos), 5)
        self.assertEqual(passos, sorted(passos))
        self.assertEqual(passos[-1], 65536)
        self.assertAlmostEqual(sum(c.args[0] for c in dorme.call_args_list), plat.DESCER_S + plat.SUBIR_S)

    @unittest.skipIf(sys.platform == "win32", "usa o pactl do Linux")
    def test_abaixar_sem_pactl_nao_impede_o_ditado(self):
        plat = self.d.plat
        with mock.patch.object(plat.subprocess, "run", side_effect=FileNotFoundError("pactl")):
            self.assertEqual(plat.abaixar_outros(0.3), [])
            plat.restaurar_outros([(36, None, [1])])
        self.assertEqual(plat._pendentes, {})

    @unittest.skipIf(sys.platform == "win32", "usa o pactl do Linux")
    def test_app_que_fecha_no_meio_volta_ao_volume_de_antes(self):
        """O PipeWire guarda o volume por app: sem isso, o app reaberto voltaria a 30%."""
        plat = self.d.plat
        fluxos = {36: ("Spotify", [65536]), 40: ("Firefox", [32768])}

        def pactl(cmd, **_):
            if cmd[1] == "set-sink-input-volume":
                if int(cmd[2]) not in fluxos:
                    raise plat.subprocess.CalledProcessError(1, cmd)
                fluxos[int(cmd[2])] = (fluxos[int(cmd[2])][0], [int(v) for v in cmd[3:]])
                return mock.Mock()
            lista = [{"index": i, "properties": {"application.name": a}, "volume": {"mono": {"value": v[0]}}}
                     for i, (a, v) in fluxos.items()]
            return mock.Mock(stdout=json.dumps(lista).encode())

        self.addCleanup(plat._pendentes.clear)
        with mock.patch.object(plat.subprocess, "run", side_effect=pactl):
            feitos = plat.abaixar_outros(0.5)
            fluxos[50] = ("Spotify", fluxos.pop(36)[1])  # o Spotify trocou de fluxo, ainda baixo
            del fluxos[40]  # o Firefox fechou
            plat.restaurar_outros(feitos)
            self.assertEqual(fluxos, {50: ("Spotify", [65536])})
            self.assertEqual(plat._pendentes, {"Firefox": [32768]})
            fluxos[60] = ("Firefox", [16384])  # reabriu com o volume baixo que o PipeWire guardou
            plat.restaurar_outros(plat.abaixar_outros(0.5))
        self.assertEqual(fluxos[60], ("Firefox", [32768]))
        self.assertEqual(plat._pendentes, {})

    @unittest.skipIf(sys.platform == "win32", "usa o pactl do Linux")
    def test_fluxo_fechado_nao_muda_outro_fluxo_do_mesmo_app(self):
        plat = self.d.plat
        fluxos = {36: [65536], 37: [32768]}  # dois fluxos "Chromium" com volumes diferentes

        def pactl(cmd, **_):
            if cmd[1] == "set-sink-input-volume":
                if int(cmd[2]) not in fluxos:
                    raise plat.subprocess.CalledProcessError(1, cmd)
                fluxos[int(cmd[2])] = [int(v) for v in cmd[3:]]
                return mock.Mock()
            lista = [{"index": i, "properties": {"application.name": "Chromium"}, "volume": {"mono": {"value": v[0]}}}
                     for i, v in fluxos.items()]
            return mock.Mock(stdout=json.dumps(lista).encode())

        self.addCleanup(plat._pendentes.clear)
        with mock.patch.object(plat.subprocess, "run", side_effect=pactl):
            feitos = plat.abaixar_outros(0.5)
            del fluxos[36]  # um fechou, o outro continua
            plat.restaurar_outros(feitos)
        self.assertEqual(fluxos, {37: [32768]})
        self.assertEqual(plat._pendentes, {"Chromium": [65536]})

    def test_colar_ultimo_sem_historico_faz_bipe_grave_e_nao_cola(self):
        colar, bipe = self.colar_ultimo([])
        colar.assert_not_called()
        bipe.assert_called_once_with(300, 150)

    def test_colar_ultimo_ignorado_gravando(self):
        colar, bipe = self.colar_ultimo([{"texto": "x"}], gravando=True)
        colar.assert_not_called()

    @unittest.skipIf(sys.platform == "win32", "usa a bandeja do Linux (notify-send)")
    def test_notificar_desligado_nao_chama_o_sistema(self):
        d = self.d
        bandeja = d.plat.Bandeja.__new__(d.plat.Bandeja)
        for ligada, chamadas in ((False, 0), (True, 1)):
            with mock.patch.object(d.ajustes, "ler", return_value={"notificacoes": ligada}), \
                    mock.patch.object(d.plat.subprocess, "Popen") as popen:
                bandeja.notificar("oi")
            self.assertEqual(popen.call_count, chamadas)

    @unittest.skipIf(sys.platform == "win32", "usa a luz do Linux (GTK)")
    def test_luz_le_ajustes_a_cada_ditado(self):
        luz = self.d.LUZ
        cfg = {"ligada": True, "cor": "verde", "espessura": "grossa", "posicao": "topo"}
        with mock.patch.object(self.d.ajustes, "ler", return_value={"luz": cfg}):
            luz._configurar()
        self.assertEqual((luz.topo, luz.altura, luz.k), (True, 72, 2.0))
        self.assertEqual(luz.cores["centro"], tuple(c / 255 for c in ajustes.CORES_LUZ["verde"]["centro"]))
        with mock.patch.object(self.d.ajustes, "ler", return_value={"luz": dict(cfg, ligada=False)}), \
                mock.patch.object(luz, "jan") as jan:
            luz._definir("rec")
            luz._definir("proc")
        jan.show.assert_not_called()
        self.assertIsNone(luz.timer)
        with mock.patch.object(self.d.ajustes, "ler", return_value={"luz": ajustes.PADROES["luz"]}):
            luz._configurar()  # devolve ao padrão para os outros testes
        self.assertEqual((luz.topo, luz.altura), (False, 36))

    def test_microfone_inexistente_abre_padrao_e_loga(self):
        d = self.d
        try:
            d.sd.query_devices(kind="input")
        except d.sd.PortAudioError:
            self.skipTest("máquina sem microfone: não há entrada padrão para abrir")
        d.fluxo, d.fluxo_mic = None, None
        with mock.patch.object(d.ajustes, "ler", return_value={"microfone": "Microfone que não existe"}):
            d.garantir_fluxo()
        self.assertIsNotNone(d.fluxo)
        d.fluxo.close()
        with open(comum.ARQ_LOG, encoding="utf-8") as f:
            self.assertIn("não encontrado, usando o padrão", f.read())

    def _comecar_e_parar(self, pronto, ativo, quadro_ha):
        """Começa e para um ditado com um fluxo falso; devolve (fluxo, ordem dos eventos)."""
        d, ordem = self.d, []
        fluxo = mock.MagicMock(active=ativo)
        fluxo.start.side_effect = lambda: ordem.append("start")
        aj = dict(ajustes.PADROES, microfone="", microfone_pronto=pronto)
        d.fluxo, d.fluxo_mic, d.ultimo_quadro = fluxo, "", d.time.monotonic() - quadro_ha
        with mock.patch.object(d.ajustes, "ler", return_value=aj), \
                mock.patch.object(d.plat, "bipe", side_effect=lambda *a: ordem.append(("bipe", a))), \
                mock.patch.object(d, "LUZ"), mock.patch.object(d, "abrir", return_value=fluxo), \
                mock.patch.object(d, "abrir_wasapi", return_value=None), \
                mock.patch.object(d.rede, "aquecer"), mock.patch.object(d.fila_volume, "submit"), \
                mock.patch.object(d, "processar"), mock.patch.object(d, "escutar_voz"):
            d.comecar()
            self.assertTrue(d.gravando)
            d.parar()
        d.fluxo = None
        return fluxo, ordem

    def test_windows_abre_pela_wasapi_e_cai_na_mme_se_falhar(self):
        d = self.d
        for wasapi, esperado in (("rapido", "rapido"), (None, "mme")):
            d.fluxo, d.fluxo_mic = None, None
            with mock.patch.object(d, "WINDOWS", True), mock.patch.object(d, "abrir_wasapi", return_value=wasapi), \
                    mock.patch.object(d, "abrir", return_value="mme"), \
                    mock.patch.object(d.ajustes, "ler", return_value={"microfone": ""}):
                d.garantir_fluxo()
            self.assertEqual(d.fluxo, esperado)
        d.fluxo = None

    def test_dois_toques_travam_e_o_terceiro_encerra(self):
        d, agora = self.d, [100.0]
        with mock.patch.object(d.time, "time", lambda: agora[0]), \
                mock.patch.object(d.ajustes, "ler", return_value={"microfone_pronto": True}), \
                mock.patch.object(d, "fila_volume"), mock.patch.object(d, "LUZ"), \
                mock.patch.object(d, "processar"), \
                mock.patch.object(d.threading, "Timer") as timer, \
                mock.patch.object(d.plat, "bipe") as bipe:
            d.quadros, d.ultimo_toque, d.travado = [], 0.0, False
            for comeco, fim in ((100.0, 100.1), (100.4, 100.5)):  # dois toques curtos
                d.gravando, d.tipo, d.inicio, agora[0] = True, "iniciar", comeco, fim
                d.parar()
            self.assertTrue(d.gravando and d.travado)
            bipe.assert_called_once_with(1100, 60)
            timer.assert_called_once_with(d.LIMITE_TRAVADO_S, d.parar_travado, (100.4,))
            agora[0] = 103.0
            d.parar()  # terceiro toque
            self.assertFalse(d.gravando or d.travado)
            d.inicio, agora[0] = 104.0, 104.1  # toque isolado depois: não trava
            d.gravando = True
            d.parar()
            self.assertFalse(d.travado)
        d.gravando = False

    def test_apito_de_solto_nao_espera_a_deteccao_de_fala(self):
        """Ditado longo: o corte em andamento e o VAD levam segundos; soltar o atalho responde antes deles."""
        d = self.d
        for tipo, traduz in (("iniciar", False), ("traduzir", True)):
            liberar = threading.Event()
            with self.subTest(tipo=tipo), \
                    mock.patch.object(d.ajustes, "ler", return_value={"microfone_pronto": True}), \
                    mock.patch.object(d, "fila_volume"), mock.patch.object(d, "LUZ") as luz, \
                    mock.patch.object(d.som, "trechos_de_fala", side_effect=lambda _: liberar.wait(5) and []), \
                    mock.patch.object(d.som, "tem_voz", return_value=True), \
                    mock.patch.object(d, "transcrever_e_colar") as colar, mock.patch.object(d.plat, "bipe") as bipe:
                d.quadros, d.fatiador, d.travado, d.outra_tecla = [b"\0\0"], None, False, False
                d.gravando, d.tipo, d.inicio = True, tipo, time.time() - 60
                d.parar()
                try:
                    bipe.assert_called_once_with(660, 60)
                    luz.definir.assert_called_once_with("proc", traduz)
                    colar.assert_not_called()
                finally:
                    liberar.set()
                    comum.esperar(lambda: colar.called, 5)
                colar.assert_called_once()
                bipe.assert_called_once()  # um apito só por ditado
                self.assertIn("voz", colar.call_args.args[-1])  # a espera aparece na linha de tempos

    def test_microfone_pronto_comeca_sem_ligar_e_nao_desliga_ao_parar(self):
        fluxo, ordem = self._comecar_e_parar(pronto=True, ativo=True, quadro_ha=0.01)
        fluxo.start.assert_not_called()
        fluxo.stop.assert_not_called()
        self.assertEqual(ordem[0], ("bipe", (880, 60)))

    def test_bipe_so_depois_do_microfone_ligado(self):
        fluxo, ordem = self._comecar_e_parar(pronto=False, ativo=False, quadro_ha=99)
        self.assertEqual(ordem[:2], ["start", ("bipe", (880, 60))])
        fluxo.stop.assert_called_once()

    def test_microfone_ligado_e_mudo_e_reaberto(self):
        fluxo, ordem = self._comecar_e_parar(pronto=True, ativo=True, quadro_ha=5)
        fluxo.close.assert_called()
        self.assertEqual(ordem[:2], ["start", ("bipe", (880, 60))])


if __name__ == "__main__":
    unittest.main()
