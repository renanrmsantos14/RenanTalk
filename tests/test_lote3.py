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
