"""Vocabulário no limite, segmentos sem fala e silêncio no meio do áudio."""
import importlib.machinery
import importlib.util
import os
import unittest
from unittest import mock

import test_ajustes  # noqa: F401 - isola XDG_CONFIG_HOME/APPDATA antes de importar o app

import audio
import comum


def ditado():
    os.environ.setdefault("DISPLAY", ":0")
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ditado.pyw")
    loader = importlib.machinery.SourceFileLoader("ditado", caminho)
    d = importlib.util.module_from_spec(importlib.util.spec_from_loader("ditado", loader))
    loader.exec_module(d)
    return d


class Vocabulario(unittest.TestCase):
    def test_prompt_cabe_em_600(self):
        with mock.patch.object(comum, "ler_vocabulario", return_value=["Betinhos Executive Service"] * 33):
            prompt = comum.prompt_vocabulario()
        self.assertLessEqual(len(prompt), 601)  # o ponto final
        self.assertGreater(len(prompt), 560)

    def test_vazio(self):
        with mock.patch.object(comum, "ler_vocabulario", return_value=[]):
            self.assertEqual(comum.prompt_vocabulario(), "")


class Segmentos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = ditado()

    def test_descarta_o_segmento_sem_fala(self):
        resposta = {"text": " Bom dia. Obrigado.", "segments": [{"text": " Bom dia.", "no_speech_prob": 0.02},
                                                               {"text": " Obrigado.", "no_speech_prob": 0.95}]}
        self.assertEqual(self.d.texto_ouvido(resposta), "Bom dia.")

    def test_frase_inventada_so_vale_com_voz_e_confianca(self):
        """Números medidos na Groq: as quatro primeiras são áudio sem fala; as outras, fala de verdade."""
        for texto, voz, confianca, fica in ((" Obrigado.", 0.0, -0.52, False), (" Obrigado.", 0.0, -0.47, False),
                                            (" Tchau.", 0.48, -0.74, False), (" .", 0.0, -0.37, False),
                                            (" Obrigada.", 0.89, -0.35, True), (" Tchau.", 0.44, -0.38, True),
                                            (" Muito obrigado!", 1.31, -0.33, True), (" Sim?", 0.0, -0.55, True),
                                            (" Obrigado pela carona.", 0.0, -0.9, True), (" Obrigado.", None, -0.3, True)):
            resposta = {"text": texto, "segments": [{"text": texto, "no_speech_prob": 0.1, "avg_logprob": confianca}]}
            with self.subTest(texto=texto, voz=voz), \
                    mock.patch.object(self.d.som, "segundos_de_voz", return_value=voz):
                for reanalise in (False, True):
                    self.assertEqual(self.d.texto_ouvido(resposta, reanalise), texto.strip() if fica else "")

    def test_frase_inventada_no_fim_nao_vale_pela_voz_de_outro_segmento(self):
        segmentos = [{"text": " Bom dia.", "no_speech_prob": 0.1, "avg_logprob": -0.2, "start": 0.0, "end": 2.0},
                     {"text": " Obrigado.", "no_speech_prob": 0.1, "avg_logprob": -0.5, "start": 2.5, "end": 4.0}]
        resposta = {"text": " Bom dia. Obrigado.", "segments": segmentos}
        taxa = self.d.som.TAXA
        for trechos, esperado in (([(0, 2 * taxa)], "Bom dia."),
                                  ([(0, 2 * taxa), (3 * taxa, 4 * taxa)], "Bom dia. Obrigado.")):
            with self.subTest(trechos=trechos), mock.patch.object(self.d.som, "_vad", return_value=trechos):
                self.assertEqual(self.d.texto_ouvido(resposta), esperado)

    def test_frase_curta_sem_vad_ou_na_reanalise_depende_so_da_confianca(self):
        for voz, reanalise, confianca, fica in ((None, False, -0.52, False), (None, False, -0.35, True),
                                                (0.0, True, -0.35, True), (0.0, False, -0.35, False)):
            resposta = {"text": "Obrigado.", "segments": [{"text": "Obrigado.", "avg_logprob": confianca}]}
            with self.subTest(voz=voz, reanalise=reanalise, confianca=confianca), \
                    mock.patch.object(self.d.som, "segundos_de_voz", return_value=voz):
                self.assertEqual(self.d.texto_ouvido(resposta, reanalise), "Obrigado." if fica else "")

    def test_sem_descarte_ou_sem_segmentos_vale_o_texto(self):
        self.assertEqual(self.d.texto_ouvido({"text": " Oi. "}), "Oi.")
        self.assertEqual(self.d.texto_ouvido({"text": " Oi.", "segments": [{"text": "x", "no_speech_prob": 0.1}]}), "Oi.")


class Silencio(unittest.TestCase):
    def test_encurta_o_do_meio_sem_tocar_na_fala(self):
        t = audio.TAXA
        fala_a, fala_b = b"\x01\x10" * t, b"\x02\x20" * t
        pcm = fala_a + bytes(2 * 5 * t) + fala_b
        saida = audio.aparar(pcm, [(0, t), (6 * t, 7 * t)])
        self.assertEqual(len(saida), len(fala_a + fala_b) + 2 * (audio.MARGEM_INI + audio.MARGEM_FIM))
        self.assertTrue(saida.startswith(fala_a))
        self.assertTrue(saida.endswith(fala_b))

    def test_pausa_curta_fica_inteira(self):
        t = audio.TAXA
        pcm = bytes(2 * 3 * t)
        self.assertEqual(audio.aparar(pcm, [(0, t), (2 * t, 3 * t)]), pcm)
