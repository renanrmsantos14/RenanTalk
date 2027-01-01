"""Testes de rede (keep-alive), áudio (VAD, aparar, pausa, FLAC) e ditado em pedaços.
Rodar: python3 -m unittest discover -s tests. Não precisam de GTK nem de microfone; o VAD real só roda se o modelo
estiver baixado (RENANTALK_VAD=<caminho do silero_vad.onnx>)."""
import concurrent.futures
import http.client
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

import numpy as np

TMP = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = TMP
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import audio  # noqa: E402
import offline_cli  # noqa: E402
import pedacos  # noqa: E402
import rede  # noqa: E402

TAXA = audio.TAXA


def tom(segundos: float, amp: int = 8000) -> np.ndarray:
    t = np.arange(int(segundos * TAXA)) / TAXA
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.int16)


def mudo(segundos: float) -> np.ndarray:
    return np.zeros(int(segundos * TAXA), np.int16)


def pcm(*partes) -> bytes:
    return np.concatenate(partes).tobytes()


class Resposta:
    def __init__(self, status=200, corpo=b'{"text": "oi"}', fecha=False):
        self.status, self.reason, self._corpo, self.will_close = status, "x", corpo, fecha

    def read(self):
        return self._corpo

    def getheaders(self):
        return [("Content-Type", "application/json")]


class Conexao:
    """HTTPSConnection falsa: `respostas` é uma lista de Resposta ou exceções, consumida em ordem."""
    criadas = []

    def __init__(self, respostas):
        self.respostas, self.sock, self.timeout, self.fechada, self.pedidos = respostas, None, None, False, 0
        Conexao.criadas.append(self)

    def connect(self):
        self.sock = mock.MagicMock()

    def request(self, *a, **kw):
        self.pedidos += 1
        if self.sock is None:
            self.connect()

    def getresponse(self):
        r = self.respostas.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r

    def close(self):
        self.fechada, self.sock = True, None


class Rede(unittest.TestCase):
    def setUp(self):
        rede._livres.clear()
        Conexao.criadas = []
        self.addCleanup(rede._livres.clear)
        p = mock.patch.object(rede, "_usa_proxy", return_value=False)
        p.start()
        self.addCleanup(p.stop)

    def nova(self, *listas):
        filas = list(listas)
        return mock.patch.object(rede, "_nova", side_effect=lambda timeout: Conexao(filas.pop(0)))

    def test_reaproveita_conexao_entre_ditados(self):
        with self.nova([Resposta(), Resposta()]):
            self.assertEqual(rede.post("/x", b"a", {}), b'{"text": "oi"}')
            self.assertEqual(rede.post("/x", b"b", {}), b'{"text": "oi"}')
        self.assertEqual(len(Conexao.criadas), 1)
        self.assertEqual(Conexao.criadas[0].pedidos, 2)

    def test_aquecer_abre_antes_e_o_post_usa_a_mesma(self):
        with self.nova([Resposta()]):
            rede.aquecer()
            rede.aquecer()  # já há uma pronta: não abre outra
            rede.post("/x", b"a", {})
        self.assertEqual(len(Conexao.criadas), 1)

    def test_conexao_parada_da_groq_caiu_tenta_uma_vez_numa_nova(self):
        with self.nova([Resposta(), http.client.RemoteDisconnected()], [Resposta(corpo=b"2")]):
            rede.post("/x", b"a", {})
            self.assertEqual(rede.post("/x", b"b", {}), b"2")
        self.assertTrue(Conexao.criadas[0].fechada)
        self.assertEqual(len(Conexao.criadas), 2)

    def test_eof_do_tls_em_conexao_parada_tambem_repete_e_sempre_numa_nova(self):
        import ssl
        parada = Conexao([ssl.SSLEOFError()])
        parada.connect()
        outra = Conexao([ssl.SSLEOFError()])
        outra.connect()
        rede._livres.extend([(outra, rede.time.time()), (parada, rede.time.time())])
        with self.nova([Resposta(corpo=b"ok")]):
            self.assertEqual(rede.post("/x", b"a", {}), b"ok")
        self.assertTrue(outra.fechada)  # a outra parada do pool foi descartada, não reaproveitada
        self.assertEqual(outra.pedidos, 0)

    def test_timeout_nao_repete(self):
        velha = Conexao([TimeoutError()])
        velha.connect()
        rede._livres.append((velha, rede.time.time()))
        with self.nova([Resposta()]), self.assertRaises(TimeoutError):
            rede.post("/x", b"a", {})
        self.assertEqual(Conexao.criadas, [velha])

    def test_conexao_nova_que_cai_nao_repete(self):
        with self.nova([ConnectionResetError()]), self.assertRaises(ConnectionResetError):
            rede.post("/x", b"a", {})
        self.assertEqual(len(Conexao.criadas), 1)

    def test_conexao_ociosa_demais_e_descartada(self):
        velha = Conexao([])
        velha.connect()
        rede._livres.append((velha, rede.time.time() - rede.OCIOSA_S - 1))
        with self.nova([Resposta()]):
            rede.post("/x", b"a", {})
        self.assertTrue(velha.fechada)

    def test_status_de_erro_vira_httperror_com_o_corpo(self):
        with self.nova([Resposta(401, b'{"error": "chave"}')]), self.assertRaises(urllib.error.HTTPError) as c:
            rede.post("/x", b"a", {})
        self.assertEqual(c.exception.code, 401)
        self.assertEqual(c.exception.read(), b'{"error": "chave"}')
        self.assertEqual(len(rede._livres), 1)  # a conexão continua boa

    def test_resposta_que_fecha_nao_volta_ao_pool(self):
        with self.nova([Resposta(fecha=True)]):
            rede.post("/x", b"a", {})
        self.assertEqual(rede._livres, [])

    def test_com_proxy_usa_urllib(self):
        r = mock.MagicMock()
        r.__enter__.return_value.read.return_value = b"ok"
        with mock.patch.object(rede, "_usa_proxy", return_value=True), \
                mock.patch.object(rede.urllib.request, "urlopen", return_value=r) as abrir, \
                mock.patch.object(rede, "_nova") as nova:
            self.assertEqual(rede.post("/x", b"a", {"A": "1"}), b"ok")
            rede.aquecer()
        self.assertEqual(abrir.call_args.args[0].full_url, "https://api.groq.com/x")
        nova.assert_not_called()

    def test_sem_rede_separa_falha_de_rede_de_erro_da_groq(self):
        self.assertTrue(rede.sem_rede(urllib.error.URLError("dns")))
        self.assertTrue(rede.sem_rede(TimeoutError()))
        self.assertTrue(rede.sem_rede(ConnectionRefusedError()))
        self.assertTrue(rede.sem_rede(http.client.RemoteDisconnected()))
        self.assertFalse(rede.sem_rede(urllib.error.HTTPError("u", 429, "cota", None, None)))
        self.assertFalse(rede.sem_rede(ValueError()))


class AudioSemVad(unittest.TestCase):
    """Sem o modelo do VAD: o critério antigo (pico) e as pausas pela energia."""

    def setUp(self):
        p = mock.patch.object(audio, "ARQ_VAD", os.path.join(TMP, "nao-existe.onnx"))
        p.start()
        self.addCleanup(p.stop)

    def test_sem_vad_trechos_e_none_e_voz_vem_do_pico(self):
        self.assertIsNone(audio.trechos_de_fala(pcm(tom(1))))
        self.assertTrue(audio.tem_voz(pcm(tom(1)), None))
        self.assertFalse(audio.tem_voz(pcm(tom(1, amp=300)), None))
        self.assertFalse(audio.tem_voz(b"", None))

    def test_vad_sem_fala_derruba_o_ditado(self):
        self.assertFalse(audio.tem_voz(pcm(tom(1)), []))
        self.assertTrue(audio.tem_voz(pcm(tom(1)), [(0, 100)]))

    def test_aparar_corta_as_pontas_com_margem(self):
        dados = pcm(mudo(2), tom(1), mudo(2))
        aparado = audio.aparar(dados, [(2 * TAXA, 3 * TAXA)])
        self.assertEqual(len(aparado) // 2, TAXA + audio.MARGEM_INI + audio.MARGEM_FIM)
        self.assertIs(audio.aparar(dados, None), dados)
        self.assertIs(audio.aparar(dados, []), dados)

    def test_aparar_nao_passa_das_bordas(self):
        dados = pcm(tom(1))
        self.assertEqual(audio.aparar(dados, [(0, TAXA)]), dados)

    def test_pausa_pela_energia_depois_do_minimo(self):
        dados = pcm(tom(3), mudo(0.6), tom(3), mudo(0.6), tom(3))
        meio = audio.pausa(dados, 4 * TAXA)  # a primeira pausa (3 s) fica antes do mínimo: usa a segunda
        self.assertTrue(6.6 * TAXA < meio < 7.2 * TAXA, meio)
        self.assertIsNone(audio.pausa(dados, 10 * TAXA))

    def test_pausa_curta_nao_conta(self):
        self.assertIsNone(audio.pausa(pcm(tom(3), mudo(0.1), tom(3)), 0))

    def test_codificar_flac_menor_que_wav_e_volta_igual(self):
        dados = pcm(mudo(1), tom(2), mudo(1))
        arquivo, nome, mime = audio.codificar(dados)
        try:
            import soundfile
        except ImportError:
            self.assertEqual((nome, mime), ("audio.wav", "audio/wav"))
            return
        self.assertEqual((nome, mime), ("audio.flac", "audio/flac"))
        self.assertLess(len(arquivo), len(audio.wav(dados)))
        import io
        lido, taxa = soundfile.read(io.BytesIO(arquivo), dtype="int16")
        self.assertEqual(taxa, TAXA)
        self.assertEqual(lido.tobytes(), dados)  # sem perda

    def test_sem_soundfile_manda_wav(self):
        with mock.patch.dict(sys.modules, {"soundfile": None}):
            arquivo, nome, mime = audio.codificar(pcm(tom(1)))
        self.assertEqual((nome, mime), ("audio.wav", "audio/wav"))
        self.assertTrue(arquivo.startswith(b"RIFF"))

    def test_offline_nao_pronto_sem_modelo(self):
        with mock.patch.object(audio, "PASTA_LOCAL", os.path.join(TMP, "sem-modelo")):
            self.assertFalse(audio.offline_pronto())

    def test_modelo_local_sai_da_memoria_parado(self):
        motor = mock.MagicMock()
        motor.OfflineRecognizer.from_transducer.return_value.create_stream.return_value.result.text = " oi "
        with mock.patch.object(audio, "sherpa", return_value=motor), mock.patch.object(audio, "OCIOSO_S", 0.05):
            self.assertEqual(audio.transcrever_offline(pcm(tom(1))), "oi")
            audio._folga.join(5)
        self.assertIsNone(audio._reconhecedor)

    def test_audio_longo_vai_em_fatias_ao_modelo_local(self):
        x = np.ones(70 * audio.TAXA, np.float32)
        x[25 * audio.TAXA:26 * audio.TAXA] = 0  # a pausa é onde deve cortar
        partes = audio._fatias(x)
        self.assertTrue(all(len(p) <= audio.FATIA_LOCAL for p in partes))
        self.assertTrue(25 * audio.TAXA <= len(partes[0]) <= 26 * audio.TAXA)
        np.testing.assert_array_equal(np.concatenate(partes), x)
        self.assertEqual(len(audio._fatias(x[:audio.TAXA])), 1)


@unittest.skipUnless(os.environ.get("RENANTALK_VAD") and audio.sherpa(), "modelo do VAD não baixado")
class AudioComVad(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(audio, "ARQ_VAD", os.environ["RENANTALK_VAD"])
        p.start()
        self.addCleanup(p.stop)

    def test_silencio_nao_tem_fala(self):
        self.assertEqual(audio.trechos_de_fala(pcm(mudo(3))), [])

    def test_so_ruido_continua_sem_fala_depois_de_amplificado(self):
        for volume in (5, 30, 300):
            ruido = np.random.default_rng(1).normal(0, volume, 5 * audio.TAXA).astype(np.int16)
            self.assertEqual(audio.trechos_de_fala(ruido.tobytes()), [], volume)


class Nivelar(unittest.TestCase):
    def test_voz_baixa_chega_ao_vad_no_volume_normal(self):
        x = np.sin(np.arange(audio.TAXA) / 10) * 0.003
        self.assertAlmostEqual(float(np.abs(audio._nivelar(x)).max()), audio.NIVEL_VAD, delta=0.02)

    def test_voz_normal_nao_e_abaixada(self):
        x = np.sin(np.arange(audio.TAXA) / 10) * 0.8
        self.assertAlmostEqual(float(np.abs(audio._nivelar(x)).max()), 0.8, delta=0.02)

    def test_achou_pouco_ouve_de_novo_com_o_limiar_menor(self):
        for primeira, segunda, esperado in (([(0, 100)], [(0, 9000)], [(0, 9000)]), ([], [], []),
                                            ([(0, 100)], [], [(0, 100)]), ([(0, 9000)], None, [(0, 9000)])):
            with mock.patch.object(audio, "_vad", side_effect=[primeira, segunda]):
                self.assertEqual(audio.trechos_de_fala(b"\0" * 20000), esperado)


class Reaquecer(unittest.TestCase):
    def setUp(self):
        rede._livres.clear()
        Conexao.criadas = []
        self.addCleanup(rede._livres.clear)
        self.agora = 1000.0
        for p in (mock.patch.object(rede, "_usa_proxy", return_value=False),
                  mock.patch.object(rede, "_nova", side_effect=lambda t: Conexao([])),
                  mock.patch.object(rede.time, "time", side_effect=lambda: self.agora)):
            p.start()
            self.addCleanup(p.stop)

    def test_gravacao_de_60_s_tem_conexao_pronta_ao_soltar(self):
        for _ in range(61):  # a thread de fatiar chama a cada segundo enquanto grava
            rede.aquecer()
            self.assertLess(self.agora - rede._livres[-1][1], rede.OCIOSA_S)  # a próxima a sair está no prazo
            self.assertLessEqual(len(rede._livres), 2)
            self.agora += 1
        self.assertEqual(len(Conexao.criadas), 2)
        self.assertTrue(Conexao.criadas[0].fechada)  # a vencida não fica aberta


class Fatiador(unittest.TestCase):
    """Pedaços com um transcrever falso; o áudio é tom (fala) e zeros (pausa), sem VAD (pausas pela energia)."""

    def setUp(self):
        p = mock.patch.object(audio, "ARQ_VAD", os.path.join(TMP, "nao-existe.onnx"))
        p.start()
        self.addCleanup(p.stop)
        self.chamadas = []
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.addCleanup(self.executor.shutdown)

    def transcrever(self, dados, contexto, info):
        n = len(self.chamadas) + 1
        self.chamadas.append((len(dados) // 2 / TAXA, contexto))
        info.update(formato="flac", bytes=100)
        return f"parte{n}"

    def fala_longa(self):
        # 12 s de fala, pausa, 12 s de fala, pausa, 5 s de fala = ~30 s
        return pcm(tom(12), mudo(0.8), tom(12), mudo(0.8), tom(5))

    def test_ditado_curto_vai_inteiro(self):
        f = pedacos.Fatiador(self.transcrever, self.executor)
        dados = pcm(tom(15), mudo(1), tom(3))
        f.verificar(dados)
        f.fechar()
        info = {}
        self.assertEqual(f.concluir(dados, info=info), "parte1")
        self.assertEqual(len(self.chamadas), 1)
        self.assertNotIn("pedacos", info)

    def test_ditado_longo_corta_na_pausa_e_junta_em_ordem(self):
        f = pedacos.Fatiador(self.transcrever, self.executor)
        dados = self.fala_longa()
        for s in range(20, 25):  # a thread de fatiar chama a cada segundo com o que já foi gravado
            f.verificar(dados[:2 * s * TAXA])
        self.assertEqual(f.pedacos, 1)  # cortou na 1ª pausa (12 s); a 2ª (24,8 s) ainda não foi gravada
        self.executor.submit(lambda: None).result()  # espera o pedaço 1 voltar
        f.verificar(dados)  # agora corta na 2ª pausa
        self.assertEqual(f.pedacos, 2)
        f.fechar()
        info = {}
        texto = f.concluir(dados, info=info)
        self.assertEqual(texto, "parte1 parte2 parte3")
        self.assertEqual(info, {"formato": "flac", "bytes": 300, "offline": False, "pedacos": 3})
        self.assertEqual(self.chamadas[0][1], "")
        self.assertEqual(self.chamadas[1][1], "parte1")  # contexto do pedaço anterior
        total = sum(s for s, _ in self.chamadas)
        self.assertLessEqual(total, len(dados) / 2 / TAXA)

    def test_cancelar_desiste_dos_pedacos_na_fila_e_para_de_cortar(self):
        trava = concurrent.futures.Future()
        self.executor.submit(trava.result)  # ocupa o único worker: o pedaço fica na fila
        f = pedacos.Fatiador(self.transcrever, self.executor)
        dados = self.fala_longa()
        f.verificar(dados[:2 * 24 * TAXA])
        self.assertEqual(f.pedacos, 1)
        f.cancelar()
        f.verificar(dados)  # fechado: não corta mais
        trava.set_result(None)
        self.executor.submit(lambda: None).result()
        self.assertEqual(f.pedacos, 1)
        self.assertEqual(self.chamadas, [])  # o pedaço da fila não foi para a Groq

    def test_pedaco_so_de_silencio_nao_vai(self):
        f = pedacos.Fatiador(self.transcrever, self.executor)
        dados = pcm(tom(12), mudo(0.8), tom(12), mudo(6))
        f.verificar(dados[:2 * 25 * TAXA])
        f.fechar()
        f.concluir(dados, trechos=[])  # o VAD disse que o resto é silêncio
        self.assertEqual(len(self.chamadas), 1)

    def test_depois_de_fechar_nao_corta(self):
        f = pedacos.Fatiador(self.transcrever, self.executor)
        f.fechar()
        f.verificar(self.fala_longa())
        self.assertEqual(f.pedacos, 0)

    def test_pedaco_que_falhou_derruba_o_ditado(self):
        def falha(dados, contexto, info):
            raise urllib.error.HTTPError("u", 500, "x", None, None)
        f = pedacos.Fatiador(falha, self.executor)
        dados = self.fala_longa()
        f.verificar(dados[:2 * 25 * TAXA])
        f.fechar()
        with self.assertRaises(urllib.error.HTTPError):
            f.concluir(dados)



class OfflineCli(unittest.TestCase):
    """O botão "Baixar modelo" da janela: estado, andamento e falha, sem baixar nada de verdade."""

    def setUp(self):
        if os.path.exists(offline_cli.ARQ_ESTADO):
            os.remove(offline_cli.ARQ_ESTADO)
        self.pronto = mock.patch.object(audio, "offline_pronto", return_value=False)
        self.pronto.start()
        self.addCleanup(self.pronto.stop)
        self.motor = mock.patch.object(audio, "sherpa", return_value=object())
        self.motor.start()
        self.addCleanup(self.motor.stop)

    def test_sem_download_nao_esta_baixando(self):
        e = offline_cli.estado()
        self.assertEqual((e["pronto"], e["baixando"], e["erro"]), (False, False, ""))
        self.assertEqual(e["tamanho_mb"], audio.TAMANHO_LOCAL_MB)

    def test_baixar_grava_andamento_e_termina_pronto(self):
        vistos = []

        def falso(progresso):
            progresso(0.45)
            vistos.append(offline_cli.estado())
            progresso(1.0)

        with mock.patch.object(audio, "baixar_offline", falso):
            offline_cli.baixar()
        self.assertTrue(vistos[0]["baixando"])
        self.assertEqual(vistos[0]["progresso"], 0.45)
        with mock.patch.object(audio, "offline_pronto", return_value=True):
            e = offline_cli.estado()
        self.assertEqual((e["pronto"], e["baixando"], e["erro"]), (True, False, ""))

    def test_falha_mostra_erro_sem_detalhe_tecnico(self):
        with mock.patch.object(audio, "baixar_offline", side_effect=OSError("disco cheio")):
            offline_cli.baixar()
        e = offline_cli.estado()
        self.assertFalse(e["baixando"])
        self.assertIn("Não consegui baixar", e["erro"])

    def test_garantir_tenta_de_novo_ate_baixar(self):
        with mock.patch.object(audio, "offline_pronto", side_effect=[False, False, False, True, True]), \
                mock.patch.object(offline_cli, "baixar") as b, mock.patch.object(offline_cli.time, "sleep") as dormir:
            offline_cli.garantir()
        self.assertEqual(b.call_count, 2)
        dormir.assert_called_once_with(offline_cli.TENTAR_S)

    def test_download_parado_ha_muito_tempo_nao_conta_como_baixando(self):
        offline_cli._gravar({"baixando": True, "progresso": 0.3, "erro": ""})
        self.assertTrue(offline_cli.estado()["baixando"])
        velho = os.path.getmtime(offline_cli.ARQ_ESTADO) - offline_cli.VIVO_S - 1
        os.utime(offline_cli.ARQ_ESTADO, (velho, velho))
        self.assertFalse(offline_cli.estado()["baixando"])

    def test_segundo_baixar_com_um_em_andamento_nao_faz_nada(self):
        offline_cli._gravar({"baixando": True, "progresso": 0.3, "erro": ""})
        with mock.patch.object(audio, "baixar_offline") as b:
            offline_cli.baixar()
        b.assert_not_called()

    def test_clique_duplo_com_outro_processo_ja_travado_nao_baixa(self):
        self.assertTrue(offline_cli._travar())  # outro processo pegou a trava e ainda não gravou o estado
        self.addCleanup(os.remove, offline_cli.ARQ_TRAVA)
        with mock.patch.object(audio, "baixar_offline") as b:
            offline_cli.baixar()
        b.assert_not_called()

    def test_trava_de_processo_morto_e_ignorada_e_solta_no_fim(self):
        self.assertTrue(offline_cli._travar())
        velho = os.path.getmtime(offline_cli.ARQ_TRAVA) - offline_cli.VIVO_S - 1
        os.utime(offline_cli.ARQ_TRAVA, (velho, velho))
        with mock.patch.object(audio, "baixar_offline") as b:
            offline_cli.baixar()
        b.assert_called_once()
        self.assertFalse(os.path.exists(offline_cli.ARQ_TRAVA))

    def test_sem_sherpa_avisa_sem_motor(self):
        with mock.patch.object(audio, "sherpa", return_value=None):
            self.assertTrue(offline_cli.estado()["sem_motor"])


if __name__ == "__main__":
    unittest.main()
