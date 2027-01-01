"""Barra do ditado: a conversa com o renantalk-barra.exe (`luz.py`) e a Escuta. O desenho é testado em barra/ (cargo test)."""
import io
import os
import sys
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import ajustes  # noqa: E402
import audio  # noqa: E402
import luz  # noqa: E402


class NomeCurto(unittest.TestCase):
    def test_nome_curto_do_microfone(self):
        for nome, curto in (("Microfone (2- Realtek(R) Audio)", "Realtek"), ("CABLE Output (VB-Audio Virtual Cable)", "Celular"),
                            ("", "Microfone")):
            self.assertEqual(ajustes.nome_curto(nome), curto)


class EscutaTest(unittest.TestCase):
    def test_ruido_e_silencio_nao_sao_fala(self):
        sorteio = np.random.default_rng(1)
        for volume in (0, 30, 2000):
            escuta = audio.Escuta()
            if volume == 2000 and escuta.vad is None:
                continue  # sem o detector vale o pico, e ruído alto conta como voz
            for _ in range(6):
                pcm = (sorteio.standard_normal(8000) * volume).astype(np.int16).tobytes()
                self.assertFalse(escuta.ouvir(pcm), volume)

    def test_pedaco_vazio_ou_menor_que_a_janela(self):
        escuta = audio.Escuta()
        self.assertFalse(escuta.ouvir(b""))
        self.assertFalse(escuta.ouvir(b"\0\0" * 100))


class Barra:
    """Faz o papel do processo da barra."""

    def __init__(self, saida: bytes = b"") -> None:
        self.linhas, self.morta = [], False
        self.stdin, self.stdout = self, io.BytesIO(saida)

    def write(self, dados: bytes) -> None:
        if self.morta:
            raise BrokenPipeError
        self.linhas.append(dados.decode("utf-8"))

    def flush(self) -> None:
        pass

    def wait(self) -> int:
        return 0


class Conversa(unittest.TestCase):
    def setUp(self):
        self.cfg = {"ligada": True, "cor": "azul", "espessura": "media", "posicao": "embaixo"}
        self.barras = [Barra(), Barra()]
        self.registro = []
        for alvo, nome, troca in ((luz.ajustes, "ler", lambda: {"luz": self.cfg}), (luz.os.path, "exists", lambda _: True),
                                  (luz, "log", self.registro.append)):
            p = mock.patch.object(alvo, nome, side_effect=troca)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(luz.subprocess, "Popen", side_effect=self.barras)
        self.popen = p.start()
        self.addCleanup(p.stop)

    def esperar(self, pronto):
        fim = time.monotonic() + 5
        while not pronto() and time.monotonic() < fim:
            time.sleep(0.005)
        self.assertTrue(pronto())

    def test_cada_estado_vira_uma_linha_de_nove_campos(self):
        b = luz.Luz()
        b.definir("rec", True, microfone="Microfone (Realtek Audio)")
        b.audio(0.25)
        b.ouviu_voz(False)
        b.definir("erro", texto="Sem\tinternet\nagora")
        b.audio(0.5)  # fora da gravação o volume não interessa
        b.definir("done")
        linhas = self.barras[0].linhas
        self.esperar(lambda: linhas[-1:] == ["some\n"])
        self.assertEqual(linhas, ["estado\trec\t1\t0\tazul\tmedia\tembaixo\tRealtek\t\n", "volume\t0.250\n", "voz\t0\n",
                                  "estado\terro\t0\t0\tazul\tmedia\tembaixo\tMicrofone\tSem internet agora\n", "some\n"])

    def test_nao_ouvi_leva_o_botao_em_toda_tentativa(self):
        b = luz.Luz()
        for _ in range(4):
            b.definir("rec")
            b.definir("nada", texto="Não ouvi sua voz", botao=True)
        linhas = self.barras[0].linhas
        self.esperar(lambda: len(linhas) == 8)
        self.assertEqual({tuple(x.split("\t")[1:4]) for x in linhas[1::2]}, {("nada", "0", "1")})

    def test_desligada_nao_mostra_nada(self):
        self.cfg["ligada"] = False
        b = luz.Luz()
        b.definir("rec")
        b.audio(0.5)
        b.definir("nada", texto="Não ouvi sua voz", botao=True)
        self.esperar(lambda: len(self.barras[0].linhas) == 2)
        self.assertEqual(set(self.barras[0].linhas), {"some\n"})

    def test_barra_que_caiu_volta_no_proximo_aviso(self):
        b = luz.Luz()
        b.definir("rec")
        self.esperar(lambda: self.barras[0].linhas)
        self.barras[0].morta = True
        b.audio(0.5)
        b.definir("proc")
        self.esperar(lambda: self.barras[1].linhas)
        self.assertTrue(self.barras[1].linhas[0].startswith("estado\tproc"))
        self.assertEqual(self.popen.call_count, 2)

    def test_sem_o_programa_o_ditado_segue_e_o_log_avisa_uma_vez(self):
        self.popen.side_effect = FileNotFoundError("nada")
        b = luz.Luz()
        for _ in range(3):
            b.definir("rec")
        self.esperar(lambda: self.popen.call_count == 4)
        self.assertEqual(len([r for r in self.registro if "não abriu" in r]), 1)

    def test_clique_em_reanalisar_chega_ao_ditado(self):
        b = luz.Luz()
        b.ao_reanalisar = mock.Mock()
        b._ouvir(Barra(b"reanalisar\nalgum erro\n"))
        b.ao_reanalisar.assert_called_once_with()
        self.assertIn("barra: algum erro", self.registro)


if __name__ == "__main__":
    unittest.main()
