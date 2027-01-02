"""Nenhum ditado some sem aviso: colagem em ordem, nova tentativa na Groq, motivo do erro e reenvio.
Rodar: python3 -m unittest discover -s tests. Carrega app/ditado.pyw (precisa de display no Linux, como test_escrita)."""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(AQUI, "..", "app"), AQUI]
import ajustes  # noqa: E402
import fila  # noqa: E402
import rede  # noqa: E402
from test_performance import Conexao, Resposta, pcm, tom  # noqa: E402

CTRL_WIN = ("ctrl", "win")
AUDIO = pcm(tom(1))


def carregar(nome):
    os.environ.setdefault("DISPLAY", ":0")
    loader = importlib.machinery.SourceFileLoader(nome, os.path.join(AQUI, "..", "app", "ditado.pyw"))
    modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader(nome, loader))
    loader.exec_module(modulo)
    return modulo


def ate(condicao, limite=5.0):
    fim = time.time() + limite
    while not condicao():
        if time.time() > fim:
            return False
        time.sleep(0.005)
    return True


class Fila(unittest.TestCase):
    def test_segue_a_ordem_de_entrada(self):
        f = fila.Fila()
        a, b = f.entrar(), f.entrar()
        self.assertTrue(f.esperar(a, 0))
        self.assertFalse(f.esperar(b, 0.01))
        f.sair(a)
        f.sair(a)  # duas vezes não faz mal
        self.assertTrue(f.esperar(b, 0))
        self.assertEqual(len(f), 1)


class Motivos(unittest.TestCase):
    def http(self, codigo, corpo=b""):
        import io
        return urllib.error.HTTPError("u", codigo, "x", None, io.BytesIO(corpo))

    def test_uma_frase_por_motivo(self):
        for e, frase in ((self.http(401), "Chave Groq recusada"), (self.http(429), "Cota da Groq esgotada"),
                         (self.http(503), "Groq fora do ar (erro 503)"),
                         (TimeoutError(), "A Groq demorou demais para responder"),
                         (urllib.error.URLError(TimeoutError()), "A Groq demorou demais para responder"),
                         (OSError("dns"), "Sem internet"), (KeyError("text"), "Erro inesperado (KeyError)")):
            self.assertEqual(rede.motivo(e), frase)
        self.assertIn("atualize", rede.motivo(self.http(404, b'{"error":{"code":"model_not_found"}}')))

    def test_so_repete_o_que_pode_passar(self):
        self.assertTrue(rede.passageira(self.http(503)))
        self.assertTrue(rede.passageira(TimeoutError()))
        for codigo in (400, 401, 429):
            self.assertFalse(rede.passageira(self.http(codigo)))


class Fluxo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = carregar("ditado_nao_perder")

    def setUp(self):
        d = self.d
        d.ultimo, d.pendente, d.reenviando, d.fim_teclas = None, None, False, 0.0
        d.gravando = d.travado = d.teclando = d.outra_tecla = d.reiniciando = False
        d.vezes = fila.Fila()
        d.avisados.clear()
        rede._livres.clear()
        self.addCleanup(rede._livres.clear)
        Conexao.criadas = []
        self.casador = ajustes.Casador()
        self.apertados, self.campo, self.logs = set(), [], []
        d.nao_ouvido = None
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.audios = pasta.name
        self.bandeja = mock.MagicMock()
        for p in (
            mock.patch.object(d.nao_ouvidos, "PASTA_AUDIOS", self.audios), mock.patch.object(d, "LUZ"), mock.patch.object(d.plat, "bipe"), mock.patch.object(d, "bandeja", self.bandeja),
            mock.patch.object(d, "log", side_effect=self.logs.append), mock.patch.object(d, "REPETIR_S", 0),
            mock.patch.object(d, "ler_chave", return_value="k"), mock.patch.object(d, "iniciar_fluxo"),
            mock.patch.object(d, "fluxo", mock.MagicMock()), mock.patch.object(d, "fila_volume"),
            mock.patch.object(d, "fatiar"), mock.patch.object(d, "TOQUE_S", 0), mock.patch.object(d, "MINIMO_S", 0), mock.patch.object(d.rede, "aquecer"),
            mock.patch.object(d.rede, "_usa_proxy", return_value=False),
            mock.patch.object(d.som, "offline_pronto", return_value=False),
            mock.patch.object(d.som, "trechos_de_fala", return_value=None),
            mock.patch.object(d.plat, "app_ativo", return_value="firefox"),
            mock.patch.object(d.plat, "campo_de_texto", return_value=None),
            mock.patch.object(d.plat, "modificador_apertado", side_effect=lambda: bool(self.apertados)),
            mock.patch.object(d.plat, "colar", side_effect=self.colar), mock.patch.object(d.plat, "enter"),
            mock.patch.object(d.historico, "gravar", return_value=1),
            mock.patch.object(d.ajustes, "ler", return_value=ajustes.normalizar({})),
        ):
            p.start()
            self.addCleanup(p.stop)

    def evento(self, nome, descer):
        """O que o listener de cada plataforma faz com uma tecla, com o Casador real."""
        d = self.d
        r = self.casador.evento(nome, descer, CTRL_WIN, d.gravando, travado=d.travado)
        {"iniciar": d.comecar, "parar": d.soltar, "outra": lambda: d.marcar_outra_tecla(nome),
         "digitou": d.esquecer}.get(r, lambda: None)()
        return r

    def segurar(self):
        for t in CTRL_WIN:
            self.apertados.add(t)
            self.evento(t, True)

    def largar(self):
        for t in CTRL_WIN:
            self.apertados.discard(t)
            self.evento(t, False)

    def colar(self, texto):
        """Ctrl+V do app: passa pelo mesmo listener que as teclas da pessoa."""
        for t, descer in (("ctrl", True), ("v", True), ("v", False), ("ctrl", False)):
            self.evento(t, descer)
        self.campo.append(texto)
        return True

    def ditar(self):
        """Segura, "fala" 1 s e solta."""
        self.segurar()
        self.assertTrue(self.d.gravando)
        self.d.quadros.append(AUDIO)
        self.largar()
        self.assertTrue(ate(lambda: not self.d.gravando))  # logo depois de uma colagem o fim é conferido numa thread

    def groq(self, *respostas):
        filas = [[r] for r in respostas]
        p = mock.patch.object(self.d.rede, "_nova", side_effect=lambda t: Conexao(filas.pop(0)))
        p.start()
        self.addCleanup(p.stop)
        for r in respostas:
            if isinstance(r, Resposta):
                r.will_close = True  # uma conexão por resposta

    def avisos(self):
        return [c.args[0] for c in self.bandeja.notificar.call_args_list]

    def ocioso(self):
        self.assertTrue(ate(lambda: len(self.d.vezes) == 0 and not self.d.reenviando))

    # ---- P1
    def test_colagem_do_anterior_nao_cancela_o_ditado_novo(self):
        d, liberar = self.d, threading.Event()
        textos = iter(["primeiro", "segundo"])

        def transcrever(*_a, **_k):
            t = next(textos)
            if t == "primeiro":
                liberar.wait(5)
            return t

        with mock.patch.object(d, "transcrever", side_effect=transcrever):
            self.ditar()
            self.segurar()  # o segundo já está gravando quando o primeiro fica pronto
            liberar.set()
            time.sleep(0.15)
            self.assertEqual(self.campo, [])
            self.assertTrue(d.gravando)
            self.assertFalse(d.outra_tecla)
            d.quadros.append(AUDIO)
            self.largar()
            self.ocioso()
        self.assertEqual(self.campo, ["primeiro ", "segundo "])

    def test_segundo_que_fica_pronto_antes_espera_o_primeiro(self):
        d, liberar = self.d, threading.Event()
        textos = iter([("primeiro", liberar), ("segundo", None)])

        def transcrever(*_a, **_k):
            t, espera = next(textos)
            if espera:
                espera.wait(5)
            return t

        with mock.patch.object(d, "transcrever", side_effect=transcrever):
            self.ditar()
            self.assertTrue(ate(lambda: "ignorado" not in str(self.logs) and d.LUZ.definir.call_count >= 2))
            self.ditar()
            time.sleep(0.1)
            self.assertEqual(self.campo, [])
            liberar.set()
            self.ocioso()
        self.assertEqual(self.campo, ["primeiro ", "segundo "])

    def test_ditado_que_comeca_no_meio_da_colagem_nao_e_cancelado(self):
        d, original = self.d, self.colar

        def colar(texto):
            if texto == "primeiro ":
                self.segurar()  # a pessoa aperta o atalho entre a conferência e o Ctrl+V
            return original(texto)

        d.plat.colar.side_effect = colar
        with mock.patch.object(d, "transcrever", side_effect=["primeiro", "segundo"]):
            self.segurar()
            d.quadros.append(AUDIO)
            self.largar()
            self.assertTrue(ate(lambda: self.campo))
            self.ocioso()
            time.sleep(0.1)
            self.assertTrue(d.gravando)  # o "ctrl solto" era do app
            self.assertFalse(d.outra_tecla)
            d.quadros.append(AUDIO)
            self.largar()
            self.assertTrue(ate(lambda: not d.gravando))
            self.ocioso()
        self.assertEqual(self.campo, ["primeiro ", "segundo "])

    def test_no_maos_livres_cola_sem_esperar_o_fim(self):
        d = self.d
        d.gravando = d.travado = True
        with mock.patch.object(d, "transcrever", return_value="anterior"):
            d.transcrever_e_colar(AUDIO, 1.0)
        self.assertEqual(self.campo, ["anterior "])
        self.assertTrue(d.gravando)
        self.assertFalse(d.outra_tecla)

    def test_teclas_presas_nao_colam_avisam_e_guardam_no_historico(self):
        self.apertados.add("win")
        with mock.patch.object(self.d, "TECLAS_S", 0.05), mock.patch.object(self.d, "transcrever", return_value="oi"):
            self.d.transcrever_e_colar(AUDIO, 1.0)
        self.assertEqual(self.campo, [])
        self.assertIn("Não consegui colar", self.avisos()[0])
        self.d.historico.gravar.assert_called_once()

    def test_cancelado_de_proposito_nao_avisa(self):
        self.segurar()
        self.d.quadros.append(AUDIO)
        self.evento("d", True)
        self.largar()
        self.assertEqual(len(self.d.vezes), 0)
        self.assertEqual((self.campo, self.avisos(), self.d.pendente), ([], [], None))

    # ---- P2 e P3
    def test_503_e_depois_200_cola_e_registra(self):
        self.groq(Resposta(503), Resposta())
        self.ditar()
        self.ocioso()
        self.assertEqual(self.campo, ["oi "])
        self.assertTrue([l for l in self.logs if "tentando de novo" in l])
        self.assertEqual(self.avisos(), [])

    def test_503_duas_vezes_avisa_e_reenvia_sem_ditar_de_novo(self):
        self.groq(Resposta(503), Resposta(503), Resposta())
        self.ditar()
        self.ocioso()
        self.assertEqual(self.campo, [])
        self.assertIn("Groq fora do ar (erro 503)", self.avisos()[0])
        self.assertIn("Colar último ditado", self.avisos()[0])
        self.d.colar_ultimo()
        self.assertTrue(ate(lambda: self.campo))
        self.ocioso()
        self.assertEqual(self.campo, ["oi "])
        self.assertIsNone(self.d.pendente)

    def test_reenvio_que_falha_continua_guardado_e_avisa_de_novo(self):
        self.groq(*[Resposta(503)] * 4)
        self.ditar()
        self.ocioso()
        self.d.colar_ultimo()
        self.assertTrue(ate(lambda: len(self.avisos()) == 2))
        self.ocioso()
        self.assertEqual(self.d.pendente.audio, AUDIO)

    def test_sem_pendente_cola_o_ultimo_do_historico(self):
        with mock.patch.object(self.d.historico, "listar", return_value=[{"texto": "antigo", "id": 3}]):
            self.d.colar_ultimo()
            self.assertTrue(ate(lambda: self.campo))
        self.assertEqual(self.campo, ["antigo "])

    def test_chave_recusada_nao_repete_nem_usa_o_offline_e_avisa_uma_vez(self):
        self.d.som.offline_pronto.return_value = True
        self.groq(Resposta(401), Resposta(401))
        for _ in range(2):
            self.ditar()
            self.ocioso()
        self.assertEqual(len(Conexao.criadas), 2)
        self.assertEqual(len(self.avisos()), 1)
        self.assertIn("Chave Groq recusada", self.avisos()[0])

    def test_sem_rede_e_sem_offline(self):
        self.groq(OSError("dns"), OSError("dns"))
        self.ditar()
        self.ocioso()
        self.assertIn("Sem internet", self.avisos()[0])

    def test_offline_no_tempo_esgotado_e_depois_de_dois_5xx(self):
        self.d.som.offline_pronto.return_value = True
        with mock.patch.object(self.d.som, "transcrever_offline", return_value="local"):
            self.groq(TimeoutError(), Resposta(503), Resposta(503))
            self.ditar()
            self.ocioso()
            self.assertEqual(len(Conexao.criadas), 1)  # não gasta outra espera de 30 s
            self.ditar()
            self.ocioso()
        self.assertEqual(self.campo, ["local ", "local "])

    def test_falha_antes_de_transcrever_guarda_o_audio(self):
        self.d.som.trechos_de_fala.side_effect = RuntimeError("vad")
        self.ditar()
        self.ocioso()
        self.assertEqual(self.d.pendente.audio, AUDIO)
        self.assertEqual(len(self.avisos()), 1)

    def test_microfone_desconectado_no_meio_nao_perde_o_que_foi_gravado(self):
        self.d.fluxo.stop.side_effect = OSError("usb")
        self.groq(Resposta())
        self.ditar()
        self.ocioso()
        self.assertEqual(self.campo, ["oi "])

    # ---- P5: gravação esquecida
    def test_atalho_preso_sem_tecla_fisica_encerra_guarda_e_nao_cola(self):
        with mock.patch.object(self.d, "PRESO_S", 0):
            self.segurar()
            self.d.quadros.append(AUDIO)
            self.apertados.clear()  # Win+L: o Windows não entrega o key-up
            self.assertTrue(ate(lambda: not self.d.gravando))
            self.ocioso()
        self.assertEqual(self.campo, [])
        self.assertIn("O atalho ficou preso", self.avisos()[0])
        self.groq(Resposta())
        self.d.colar_ultimo()
        self.assertTrue(ate(lambda: self.campo))
        self.assertEqual(self.campo, ["oi "])

    def test_gravacao_segurada_demais_encerra_guarda_e_nao_cola(self):
        with mock.patch.object(self.d, "LIMITE_TRAVADO_S", 0.3):
            self.segurar()
            self.d.quadros.append(AUDIO)
            self.assertTrue(ate(lambda: not self.d.gravando))
            self.ocioso()
        self.assertEqual((self.campo, self.d.pendente.audio), ([], AUDIO))
        self.largar()  # soltar depois não faz nada
        self.assertEqual(self.campo, [])

    def test_atalho_segurado_de_verdade_nao_encerra(self):
        with mock.patch.object(self.d, "PRESO_S", 0):
            self.segurar()
            time.sleep(0.6)
            self.assertTrue(self.d.gravando)

    def test_atalho_preso_sem_voz_nao_avisa(self):
        with mock.patch.object(self.d, "PRESO_S", 0):
            self.segurar()
            self.d.quadros.append(bytes(len(AUDIO)))
            self.apertados.clear()
            self.assertTrue(ate(lambda: not self.d.gravando))
            self.ocioso()
        self.assertEqual((self.avisos(), self.d.pendente), ([], None))

    # ---- gravou, mas não ouviu ninguém
    def sem_voz(self, duracao, microfone="Microfone X"):
        d = self.d
        with mock.patch.object(d, "fluxo", mock.MagicMock(device=3)), mock.patch.object(d, "falhar") as falhar, \
                mock.patch.object(d.sd, "query_devices", return_value={"name": microfone}), \
                mock.patch.object(d.som, "trechos_de_fala", return_value=[]):
            d.encaminhar(AUDIO, None, "iniciar", 0.0, duracao, duracao, object(), {})
        return falhar.called

    def test_sem_voz_avisa_com_o_microfone_em_uso(self):
        self.assertTrue(self.sem_voz(3.0))
        self.assertEqual(self.campo, [])
        self.assertEqual(len(self.avisos()), 1)
        self.assertIn("Microfone X", str(self.avisos()[0]))

    def test_barra_diz_que_nao_ouviu_com_o_botao_todas_as_vezes(self):
        d = self.d
        for vez in range(1, 5):  # a notificação sai uma vez a cada AVISO_S; a barra, sempre
            d.LUZ.definir.reset_mock()
            with mock.patch.object(d.som, "trechos_de_fala", return_value=[]), \
                    mock.patch.object(d.sd, "query_devices", return_value={"name": "Microfone X"}):
                d.encaminhar(AUDIO, None, "iniciar", 0.0, 3.0, 3.0, object(), {})
            d.LUZ.definir.assert_called_once_with("nada", texto="Não ouvi sua voz", botao=True)
            self.assertIsNotNone(d.nao_ouvido, vez)
        self.assertEqual(len(self.avisos()), 1)

    def test_instrucao_do_corrigir_sem_voz_nao_tem_botao(self):
        d = self.d
        with mock.patch.object(d.som, "trechos_de_fala", return_value=[]):
            d.encaminhar(AUDIO, None, "corrigir", 0.0, 3.0, 3.0, object(), {})
        d.LUZ.definir.assert_called_once_with("nada", texto="Não ouvi sua voz", botao=False)

    def test_toque_curto_sem_voz_nao_avisa(self):
        self.assertFalse(self.sem_voz(0.6))
        self.assertEqual(self.avisos(), [])

    def test_trocou_de_microfone_e_seguiu_sem_voz_avisa_de_novo(self):
        for microfone in ("Microfone X", "Microfone X", "Microfone Y"):
            self.sem_voz(3.0, microfone)
        self.assertEqual(len(self.avisos()), 2)
        self.assertIn("Microfone Y", str(self.avisos()[1]))

    def test_reenvio_sem_fala_sempre_avisa_e_nao_culpa_o_microfone(self):
        d = self.d
        self.sem_voz(3.0)  # o aviso do ditado não silencia o do reenvio
        d.pendente = d.Pendente(AUDIO, 0.6, False)
        with mock.patch.object(d, "transcrever", return_value=""):
            self.assertTrue(d.reenviar())
        self.assertEqual(len(self.avisos()), 2)
        self.assertNotIn("Microfone", str(self.avisos()[1]))

    def test_transcricao_vazia_avisa(self):
        with mock.patch.object(self.d, "transcrever", return_value=""):
            self.d.transcrever_e_colar(AUDIO, 3.0)
        self.assertEqual((self.campo, len(self.avisos())), ([], 1))

    def guardados(self):
        return [json.loads(p.read_text("utf-8")) for p in sorted(pathlib.Path(self.audios).glob("*.json"))]

    def test_sem_voz_guarda_o_audio_com_os_dados(self):
        self.sem_voz(3.0)
        dados, = self.guardados()
        self.assertEqual((dados["microfone"], dados["duracao_s"]), ("Microfone X", 3.0))
        self.assertIn("pico", dados)
        self.assertEqual(len(os.listdir(self.audios)), 2)

    def test_toque_curto_nao_guarda_audio(self):
        self.sem_voz(0.6)
        self.assertEqual(os.listdir(self.audios), [])

    def test_reanalisar_manda_o_audio_inteiro_sem_passar_pela_deteccao(self):
        d = self.d
        self.sem_voz(3.0)
        with mock.patch.object(d, "transcrever", return_value="oi mundo") as transcrever, \
                mock.patch.object(d.som, "trechos_de_fala") as vad:
            d.reanalisar()
            self.assertTrue(ate(lambda: self.campo))
            self.ocioso()
        self.assertEqual(transcrever.call_args.args[0], AUDIO)
        vad.assert_not_called()
        self.assertIn("oi mundo", self.campo[0].lower())
        self.assertEqual([g["reanalise"] for g in self.guardados()], ["virou texto"])
        self.assertIsNone(d.nao_ouvido)

    def test_reanalise_ainda_vazia_avisa_e_nao_guarda_de_novo(self):
        d = self.d
        self.sem_voz(3.0)
        with mock.patch.object(d, "transcrever", return_value=""):
            d.reanalisar()
            self.assertTrue(ate(lambda: len(self.avisos()) == 2))
            self.ocioso()
        self.assertEqual([g["reanalise"] for g in self.guardados()], ["sem fala"])

    def test_reanalise_que_falha_por_rede_pode_ser_repetida(self):
        d = self.d
        d.pendente = anterior = d.Pendente(AUDIO, 1.0, False)
        self.sem_voz(3.0)
        esperado = d.nao_ouvido
        with mock.patch.object(d, "transcrever", side_effect=OSError("rede")):
            d.reanalisar()
            self.assertTrue(ate(lambda: len(self.avisos()) == 2))
            self.ocioso()
        self.assertIs(d.nao_ouvido, esperado)
        self.assertIs(d.pendente, anterior)
        self.assertIn("Reanalisar", str(self.avisos()[1]))

    def test_reanalisar_ocupado_avisa_e_guarda_o_audio(self):
        d = self.d
        for ocupado in ("gravando", "reenviando", "reiniciando"):
            d.nao_ouvido = guardado = mock.MagicMock()
            setattr(d, ocupado, True)
            with mock.patch.object(d, "transcrever_e_colar") as enviar:
                antes = len(self.avisos())
                d.reanalisar()
                self.assertTrue(ate(lambda: len(self.avisos()) > antes), ocupado)
            setattr(d, ocupado, False)
            self.assertIn("Ainda não dá para reanalisar", str(self.avisos()[-1]))
            self.assertIs(d.nao_ouvido, guardado)
            enviar.assert_not_called()

    def test_falha_do_ditado_anterior_nao_toma_a_barra_de_quem_grava(self):
        d = self.d
        for gravando in (True, False):
            d.gravando = gravando
            d.LUZ.definir.reset_mock()
            d.falhar("erro: teste", "Sem internet")
            d.pendente = mock.MagicMock(duracao=1.0, em_ingles=False, audio=b"")
            with mock.patch.object(d, "transcrever_e_colar") as enviar, \
                    mock.patch.object(d.som, "trechos_de_fala", return_value=None):
                self.assertTrue(d.reenviar())
            enviar.assert_called_once()
            self.assertEqual([c.args[0] for c in d.LUZ.definir.call_args_list], [] if gravando else ["erro", "proc"])

    def test_sem_voz_com_outro_na_fila_tira_a_barra_da_gravacao(self):
        d = self.d
        d.vezes.entrar()  # o ditado anterior ainda transcreve
        vez = d.vezes.entrar()
        d.LUZ.definir.reset_mock()
        with mock.patch.object(d.som, "trechos_de_fala", return_value=[]), mock.patch.object(d, "nao_ouvi"):
            d.encaminhar(b"\0\0", None, "iniciar", 0.0, 0.0, 2.0, vez, {})
        d.LUZ.definir.assert_called_once_with("proc")

    def escutando(self, ouve):
        """Uma gravação com a detecção trocada; devolve (sessão, thread). Os prazos são curtos."""
        d = self.d
        for p in (mock.patch.object(d, "OUVIR_S", 0.01), mock.patch.object(d, "SO_RUIDO_S", 0.1),
                  mock.patch.object(d.som, "Escuta", return_value=mock.MagicMock(ouvir=ouve))):
            p.start()
            self.addCleanup(p.stop)
        d.LUZ.ouviu_voz.reset_mock()
        d.quadros, d.inicio, d.gravando = [b"a", b"b"], time.time(), True
        t = threading.Thread(target=d.escutar_voz, args=(d.inicio,), daemon=True)
        t.start()
        return t

    def test_fala_reconhecida_avisa_a_barra_e_para_de_procurar(self):
        ouvidos = []
        t = self.escutando(lambda pcm: ouvidos.append(pcm) or True)
        t.join(5)
        self.assertFalse(t.is_alive())
        self.d.LUZ.ouviu_voz.assert_called_once_with(True)
        self.assertEqual(ouvidos, [b"ab"])

    def test_so_ruido_avisa_depois_do_prazo_e_a_fala_desfaz(self):
        d, fala, comeco = self.d, threading.Event(), time.time()
        t = self.escutando(lambda pcm: fala.is_set())
        self.assertTrue(ate(lambda: d.LUZ.ouviu_voz.called))
        self.assertGreaterEqual(time.time() - comeco, 0.1)
        d.LUZ.ouviu_voz.assert_called_with(False)
        fala.set()
        t.join(5)
        d.LUZ.ouviu_voz.assert_called_with(True)

    def test_sessao_nova_encerra_a_escuta_da_anterior(self):
        d = self.d
        t = self.escutando(lambda pcm: False)
        d.inicio += 1  # outro ditado começou
        t.join(5)
        self.assertFalse(t.is_alive())
        d.LUZ.ouviu_voz.assert_not_called()

    def test_reanalisar_sem_nada_avisa(self):
        self.d.reanalisar()
        self.assertTrue(ate(lambda: self.avisos()))
        self.assertEqual(self.campo, [])

    def test_audios_guardados_tem_limite_de_quantidade_e_de_dias(self):
        n = self.d.nao_ouvidos
        velho = pathlib.Path(self.audios, "2020-01-01_00-00-00-000.json")
        velho.write_text("{}", "utf-8")
        with mock.patch.object(n, "MAXIMO", 2):
            for _ in range(4):
                n.guardar(AUDIO)
                time.sleep(0.003)
        self.assertFalse(velho.exists())
        self.assertEqual(len(self.guardados()), 2)

    def test_reanalise_so_descarta_o_segmento_em_que_o_whisper_nao_confia(self):
        resposta = {"text": "voz eco", "segments": [{"text": "voz", "no_speech_prob": 0.9, "avg_logprob": -0.3},
                                                    {"text": " eco", "no_speech_prob": 0.9, "avg_logprob": -1.5}]}
        self.assertEqual(self.d.texto_ouvido(resposta), "")
        self.assertEqual(self.d.texto_ouvido(resposta, True), "voz")

    # ---- P4: atualização
    def test_reinicia_so_depois_de_colar(self):
        d, liberar, ordem = self.d, threading.Event(), []
        with mock.patch.object(d, "transcrever", side_effect=lambda *a, **k: liberar.wait(5) and "texto"), \
                mock.patch.object(d.atualizador, "verificar_e_aplicar", return_value=("atualizado", "v9")), \
                mock.patch.object(d.atualizador, "ultimo_popup", mock.MagicMock(aberto=True)), \
                mock.patch.object(d, "reiniciar", side_effect=lambda: ordem.append(list(self.campo))):
            self.ditar()
            t = threading.Thread(target=d.atualizar, daemon=True)
            t.start()
            time.sleep(0.3)
            self.assertEqual(ordem, [])
            liberar.set()
            t.join(5)
        self.assertEqual(ordem, [["texto "]])
        self.segurar()  # reiniciando: não começa um ditado que se perderia
        self.assertFalse(d.gravando)

    def test_ditado_guardado_adia_a_atualizacao_automatica(self):
        d = self.d
        d.guardar(AUDIO, 1.0, False)
        with mock.patch.object(d.atualizador, "verificar_e_aplicar", return_value=("em_dia", "")) as v:
            d.atualizar()
            v.assert_not_called()
            d.atualizar(manual=True)
            v.assert_called_once()

    def test_pedido_da_janela_fecha_so_depois_de_colar(self):
        d, liberar, saiu = self.d, threading.Event(), []

        def sair():
            saiu.append(list(self.campo))
            raise SystemExit  # encerra a thread, como o os._exit encerraria o processo

        with tempfile.TemporaryDirectory() as pasta, \
                mock.patch.object(d.atualizador, "PEDIDO", os.path.join(pasta, "pedido")), \
                mock.patch.object(d, "sair", side_effect=sair), \
                mock.patch.object(d, "transcrever", side_effect=lambda *a, **k: liberar.wait(5) and "texto"):
            with open(d.atualizador.PEDIDO, "w") as f:
                f.write(str(os.getpid()))
            self.ditar()
            t = threading.Thread(target=d.acompanhar_pedido, daemon=True)
            t.start()
            self.assertTrue(ate(lambda: not os.path.exists(d.atualizador.PEDIDO)))
            time.sleep(0.3)
            self.assertEqual(saiu, [])
            liberar.set()
            t.join(5)
        self.assertEqual(saiu, [["texto "]])

    def test_erro_nao_leva_conteudo_ao_log(self):
        self.groq(Resposta(400, b'{"error":"segredo"}'))
        self.ditar()
        self.ocioso()
        self.assertNotIn("segredo", str(self.logs) + str(self.avisos()))


@unittest.skipIf(sys.platform == "win32", "conexão X do Linux")
class ConexaoX(unittest.TestCase):
    def test_duas_threads_na_mesma_conexao(self):
        plat = carregar("ditado_conexao_x").plat
        erros, fim = [], time.time() + 0.5

        def repetir(funcao):
            try:
                while time.time() < fim:
                    funcao()
            except Exception as e:  # noqa: BLE001
                erros.append(e)

        ts = [threading.Thread(target=repetir, args=(f,), daemon=True)
              for f in (plat.modificador_apertado, plat.app_ativo, plat.modificador_apertado)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual((erros, [t.is_alive() for t in ts]), ([], [False] * 3))



class Desempenho(unittest.TestCase):
    """Espera depois de soltar: uma conexão para o Whisper e a IA, e a linha de tempos que mede isso."""

    TEXTO = "a reunião de amanhã ficou marcada para as dez horas da manhã"

    @classmethod
    def setUpClass(cls):
        Fluxo.setUpClass.__func__(cls)

    setUp = Fluxo.setUp
    evento, segurar, largar = Fluxo.evento, Fluxo.segurar, Fluxo.largar

    def colar(self, texto):
        self.d.plat.colado_em = time.time()
        return Fluxo.colar(self, texto)

    def test_uma_conexao_para_whisper_e_ia_e_linha_de_tempos(self):
        d = self.d
        whisper = json.dumps({"text": self.TEXTO}).encode()
        ia = json.dumps({"choices": [{"message": {"content": "Pronto."}}]}).encode()
        respostas = [Resposta(corpo=c) for c in (whisper, ia, whisper, ia)]
        self.addCleanup(setattr, d.plat, "colado_em", 0.0)
        with mock.patch.object(d.rede, "_nova", side_effect=lambda t: Conexao(respostas)), \
                mock.patch.object(d.ajustes, "ler", return_value=ajustes.normalizar({"modo": "revisado"})), \
                mock.patch.object(d.som, "tem_voz", return_value=True):
            for n in range(1, 3):
                self.segurar()
                d.quadros.append(b"\x10\x27" * 16000)
                self.largar()
                limite = time.time() + 3
                while sum(l.startswith("tempos:") for l in self.logs) < n and time.time() < limite:
                    time.sleep(0.01)
        self.assertEqual(self.campo, ["Pronto. ", "Pronto. "])
        self.assertEqual([c.pedidos for c in Conexao.criadas], [4])
        linha = next(l for l in self.logs if l.startswith("tempos:"))
        etapas = [p.split("=")[0] for p in linha.split()[1:]]
        self.assertEqual(etapas[:9], ["gravar", "parar_fluxo", "voz", "whisper", "ia", "colar", "total", "devolver",
                                      "formato"])


if __name__ == "__main__":
    unittest.main()
