"""Barra do ditado: contas puras (`fita.py`) e, no Windows, o desenho de cada estado (`luz.py`) sem mostrar nada na tela."""
import os
import sys
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import ajustes  # noqa: E402
import audio  # noqa: E402
import fita  # noqa: E402

WINDOWS = sys.platform == "win32"


class Contas(unittest.TestCase):
    def test_mola_chega_no_alvo_e_passa_um_pouco(self):
        valor, veloc, maior = 250.0, 0.0, 0.0
        for _ in range(120):
            valor, veloc = fita.mola(valor, veloc, 320, 1 / 60)
            maior = max(maior, valor)
        self.assertAlmostEqual(valor, 320, delta=0.5)
        self.assertTrue(320 < maior < 335, maior)

    def test_mola_aguenta_quadro_atrasado_e_relogio_que_volta(self):
        for dt in (-60, -5, 0, 5, 3600):
            valor, _ = fita.mola(300, 0, 320, dt)
            self.assertTrue(290 < valor < 340, (dt, valor))

    def test_cada_cor_e_cada_tamanho_dos_ajustes_tem_desenho(self):
        self.assertEqual(set(fita.CORES), set(ajustes.CORES_LUZ))
        self.assertEqual(set(fita.TAMANHOS), set(ajustes.ESPESSURAS))

    def test_nome_curto_do_microfone(self):
        for nome, curto in (("Microfone (2- Realtek(R) Audio)", "Realtek"), ("CABLE Output (VB-Audio Virtual Cable)", "Celular"),
                            ("", "Microfone")):
            self.assertEqual(fita.nome_curto(nome), curto)

    def test_tempo(self):
        self.assertEqual([fita.tempo(s) for s in (-1, 0, 9.9, 61, 600)], ["0:00", "0:00", "0:09", "1:01", "10:00"])

    def test_voz_sobe_a_barra_e_silencio_nao(self):
        self.assertEqual(fita.nivel(0), 0)
        self.assertLess(fita.nivel(8), 0.02)
        self.assertGreater(fita.nivel(2000), 0.5)

    def test_barras_entram_pela_direita_e_ficam_na_area(self):
        g = fita.Gravacao()
        for i in range(600):
            g.ouvir(0.8)
            g.avancar(i / 60)
        barras = g.correndo(10, 84, 260)
        self.assertTrue(barras)
        self.assertTrue(all(84 <= x <= 260 + fita.PASSO for x, *_ in barras))

    def test_as_mesmas_barras_escrevem_e_viram_o_certo(self):
        g = fita.Gravacao()
        for i in range(30):
            g.ouvir(0.5)
            g.avancar(i / 15)
        self.assertEqual(len(g.escrevendo(1, 125)), fita.QUANTAS)
        fim = g.virando_certo(5, 68, 40)
        self.assertEqual(len(fim), fita.QUANTAS)
        self.assertEqual({cor for *_, cor, _ in fim}, {fita.CERTO})
        self.assertTrue(all(33 - 0.01 <= x <= 47.01 for x, *_ in fim))  # o ✓ em volta de 40

    def test_reanalise_sem_gravacao_tambem_tem_barras(self):
        self.assertEqual(len(fita.Gravacao().escrevendo(0.5, 125)), fita.QUANTAS)

    def test_digito_que_muda_guarda_o_anterior(self):
        r = fita.Relogio()
        r.quadro(1, 100)
        *_, ultimo = r.quadro(2, 101)
        self.assertEqual(ultimo[:2], ("2", "1"))
        self.assertLess(ultimo[2], 1)
        *_, ultimo = r.quadro(2, 102)
        self.assertEqual(ultimo[2], 1)


@unittest.skipUnless(audio.sherpa() is not None and os.path.exists(audio.ARQ_VAD), "sem o detector de voz")
class EscutaTest(unittest.TestCase):
    def test_ruido_e_silencio_nao_sao_fala(self):
        sorteio = np.random.default_rng(1)
        for volume in (0, 30, 2000):
            escuta = audio.Escuta()
            for _ in range(6):
                pcm = (sorteio.standard_normal(8000) * volume).astype(np.int16).tobytes()
                self.assertFalse(escuta.ouvir(pcm), volume)

    def test_pedaco_vazio_ou_menor_que_a_janela(self):
        escuta = audio.Escuta()
        self.assertFalse(escuta.ouvir(b""))
        self.assertFalse(escuta.ouvir(b"\0\0" * 100))


@unittest.skipUnless(WINDOWS, "barra do Windows")
class Desenho(unittest.TestCase):
    def setUp(self):
        import luz
        self.m = luz
        with mock.patch.object(luz.threading, "Thread"):  # sem o laço: o teste desenha quadro a quadro
            self.luz = luz.Luz()
        for nome in ("_topo", "_clicavel"):
            p = mock.patch.object(self.luz, nome)
            p.start()
            self.addCleanup(p.stop)
        self.luz._clicavel.side_effect = lambda sim: setattr(self.luz, "botao", sim)
        p = mock.patch.object(luz.u32, "UpdateLayeredWindow")
        self.mostrou = p.start()
        self.addCleanup(p.stop)
        self.cfg = {"ligada": True, "cor": "azul", "espessura": "media", "posicao": "embaixo"}
        p = mock.patch.object(luz.ajustes, "ler", side_effect=lambda: {"luz": self.cfg})
        p.start()
        self.addCleanup(p.stop)
        self.luz.hwnd = None
        self.luz.ecra = luz.u32.GetDC(None)
        self.luz.mem = luz.g32.CreateCompatibleDC(self.luz.ecra)

    def pedir(self, *args, **kw):
        self.luz.definir(*args, **kw)
        self.luz._receber(self.luz.pedidos.get())

    def em(self, segundos):
        """Desenha a barra como ela está `segundos` depois de entrar no estado, já na largura final."""
        luz = self.luz
        agora = time.perf_counter()
        luz.t0, luz.nascida, luz.anterior, luz.larga, luz.veloc = agora - segundos, agora - 9, agora, luz.para, 0.0
        with mock.patch.object(luz, "_no_botao", return_value=False):
            luz._quadro()
        return luz.img.copy()

    def test_todos_os_estados_desenham(self):
        vistos = []
        for args, kw in ((("rec",), {"microfone": "Microfone (Realtek Audio)"}), (("rec", True), {}), (("proc",), {}),
                         (("colado",), {"texto": "Colado"}), (("nada",), {"texto": "Não ouvi sua voz", "botao": True}),
                         (("erro",), {"texto": "Sem internet"})):
            self.pedir(*args, **kw)
            img = self.em(1.0)
            self.assertEqual(self.luz.estado, args[0])
            self.assertTrue((img[..., :3] <= img[..., 3:]).all(), args)  # cor pré-multiplicada, senão aparece halo
            vistos.append(img.tobytes())
        self.assertEqual(len(set(vistos)), len(vistos))

    def test_nao_ouvi_mostra_o_botao_branco_em_toda_tentativa(self):
        for _ in range(4):
            self.pedir("rec")
            self.em(1.0)
            self.pedir("nada", texto="Não ouvi sua voz", botao=True)
            img = self.em(1.0)
            x0, y0, x1, y1 = (round(v) for v in self.luz.area_botao)
            botao = img[y0 + 4:y1 - 4, x0 + 12:x1 - 12, :3]
            self.assertGreater((botao > 230).all(axis=2).mean(), 0.5)
            self.assertTrue(self.luz.botao)

    def test_clique_no_botao_reanalisa_uma_vez_e_nao_tira_o_foco(self):
        luz = self.luz
        luz.ao_reanalisar = mock.Mock()
        self.pedir("nada", texto="Não ouvi sua voz", botao=True)
        self.em(1.0)
        self.assertEqual(luz._mensagem(None, 0x21, 0, 0), 3)  # MA_NOACTIVATE
        x0, y0, x1, y1 = luz.area_botao

        def no_meio(p):
            p._obj.x, p._obj.y = round(luz.x + (x0 + x1) / 2), round(luz.y + (y0 + y1) / 2)

        with mock.patch.object(self.m.u32, "GetCursorPos", side_effect=no_meio), \
                mock.patch.object(self.m.u32, "DefWindowProcW", return_value=0):
            for _ in range(2):
                luz._mensagem(None, 0x201, 0, 0)
                luz._mensagem(None, 0x202, 0, 0)
        luz.ao_reanalisar.assert_called_once_with()

    def test_some_sozinha_e_desligada_nao_aparece(self):
        self.pedir("erro", texto="Sem internet")
        self.em(fita.DURACAO["erro"] + 0.1)
        self.luz.saindo = time.perf_counter() - 1
        self.em(fita.DURACAO["erro"] + 1)
        self.assertEqual(self.luz.estado, "idle")
        self.cfg = {**self.cfg, "ligada": False}
        self.pedir("rec")
        self.assertEqual(self.luz.estado, "idle")

    def test_cores_tamanhos_e_posicoes(self):
        for cor in fita.CORES:
            for tamanho in fita.TAMANHOS:
                self.cfg = {"ligada": True, "cor": cor, "espessura": tamanho, "posicao": "topo"}
                self.luz.estado = "idle"
                self.pedir("rec")
                self.assertTrue(self.em(1.0).any())


if __name__ == "__main__":
    unittest.main()
