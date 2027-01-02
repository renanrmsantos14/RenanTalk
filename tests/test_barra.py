"""Barra do ditado: a conversa com o renantalk-barra.exe (`luz.py`) e a Escuta. O desenho é testado em barra/ (cargo test)."""
import io
import os
import re
import sys
import unittest
from unittest import mock

import numpy as np

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RAIZ, "app"))
import ajustes  # noqa: E402
import audio  # noqa: E402
import comum  # noqa: E402
import luz  # noqa: E402


def ler(*caminho) -> str:
    with open(os.path.join(RAIZ, *caminho), encoding="utf-8") as f:
        return f.read()


class NomeCurto(unittest.TestCase):
    def test_nome_curto_do_microfone(self):
        for nome, curto in (("Microfone (2- Realtek(R) Audio)", "Realtek"), ("CABLE Output (VB-Audio Virtual Cable)", "Celular"),
                            ("", "Microfone")):
            self.assertEqual(ajustes.nome_curto(nome), curto)


class Previa(unittest.TestCase):
    def test_previa_dos_ajustes_tem_as_cores_e_os_tamanhos_da_barra(self):
        contas, tela = ler("barra", "src", "contas.rs"), ler("app", "ui", "index.html")
        cores = {n: (a.lower(), b.lower()) for n, a, b in
                 re.findall(r'(?:"(\w+)"|_) => \(0x(\w{6}), 0x(\w{6})\)', contas)}
        cores["azul"] = cores.pop("")  # o padrão
        trecho = re.search(r"const CORES = \{(.*?)\};", tela, re.S)[1]
        self.assertEqual({n: (a, b) for n, a, b in re.findall(r"(\w+): \['#(\w{6})', '#(\w{6})'\]", trecho)}, cores)
        self.assertEqual(set(cores), set(ajustes.CORES_LUZ))
        tamanhos = {n: float(v) for n, v in re.findall(r'"(\w+)" => ([\d.]+),', contas)} | {"media": 1.0}
        trecho = re.search(r"const TAMANHOS = \{(.*?)\}", tela)[1]
        self.assertEqual({n: float(v) for n, v in re.findall(r"(\w+): ([\d.]+)", trecho)}, tamanhos)
        self.assertEqual(set(tamanhos), set(ajustes.ESPESSURAS))

    def test_bloco_da_barra_tem_as_cores_da_janela_e_da_previa(self):
        contas, tela = ler("barra", "src", "contas.rs"), ler("app", "ui", "index.html")
        campos = {"texto": "texto", "apagado": "apagado", "certo": "certo", "aviso": "aviso", "erro": "erro", "sobre": "sobre-azul"}
        claro, escuro = [dict(re.findall(r"(\w+): 0x(\w{6})", t)) for t in re.findall(r"Tema \{\n(.*?)\}", contas, re.S)[1:]]
        previa = re.search(r"\.aju-tela i\{.*?\}", tela, re.S)[0]
        pares = [[c * 2 if len(c) == 3 else c for c in par] for par in re.findall(r"light-dark\(#(\w+),#(\w+)\)", previa)]
        self.assertEqual(pares, [[t[c].lower() for t in (claro, escuro)] for c in ("fundo", "fio")])
        # as amostras de cor também seguem o Windows, não o tema escolhido para a janela
        self.assertIn("color-scheme:light dark", re.search(r"\.aju-amostra\{.*?\}", tela)[0])
        for tema, seletor in ((escuro, ":root{"), (claro, ":root[data-theme=claro]{")):
            janela = dict(re.findall(r"--([\w-]+):#(\w{6})", tela.split(seletor, 1)[1].split("}")[0]))
            self.assertEqual({c: tema[c] for c in campos}, {c: janela[v] for c, v in campos.items()})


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

    def test_detector_que_quebra_no_meio_passa_a_valer_o_volume(self):
        escuta = audio.Escuta()
        escuta.vad = mock.MagicMock(accept_waveform=mock.Mock(side_effect=RuntimeError("quebrou")))
        alto = np.full(8000, 20000, np.int16).tobytes()
        with mock.patch.object(audio, "log") as log:
            self.assertTrue(escuta.ouvir(alto))
        log.assert_called_once()
        self.assertIsNone(escuta.vad)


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
        self.assertTrue(comum.esperar(pronto, 5))

    def test_cada_estado_vira_a_linha_que_a_barra_entende(self):
        """barra/linhas.txt também é lido pelo teste de barra/src/pedido.rs."""
        b = luz.Luz()
        b.definir("rec", True, microfone="Microfone (Realtek Audio)")
        b.audio(0.25)
        b.ouviu_voz(False)
        b.definir("proc")
        b.definir("colado", texto="Colado")
        b.definir("copiar", texto="Nenhum campo de texto", botao=True)
        b.definir("nada", texto="Não ouvi sua voz", botao=True)
        b.definir("erro", texto="Sem\tinternet\nagora")
        b.audio(0.5)  # fora da gravação o volume não interessa
        b.livre_em = 0  # o aviso do ditado já saiu da barra
        b.celular("recado", "O pedido foi recusado")
        b.celular("pergunta", "Usar o microfone do celular?")
        b.celular("espera", "Confirme no celular")
        b.encolher_para((1820, 1056))
        b.definir("done")
        linhas = self.barras[0].linhas
        self.esperar(lambda: linhas[-1:] == ["some\n"])
        self.assertEqual("".join(linhas), ler("barra", "linhas.txt"))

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
        self.esperar(b.pedidos.empty)
        self.popen.assert_not_called()

    def test_desligada_com_a_barra_aberta_some(self):
        b = luz.Luz()
        b.definir("rec")
        self.cfg["ligada"] = False
        b.definir("proc")
        self.esperar(lambda: len(self.barras[0].linhas) == 2)
        self.assertEqual(self.barras[0].linhas[1], "some\n")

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

    def test_clique_em_copiar_chega_ao_ditado(self):
        b = luz.Luz()
        b.ao_copiar = mock.Mock()
        b._ouvir(Barra(b"copiar\n"))
        b.ao_copiar.assert_called_once_with()

    def test_so_oferece_copia_com_a_barra_ligada_e_no_lugar(self):
        b = luz.Luz()
        self.assertTrue(b.oferece_copia())
        b.faltando = True
        self.assertFalse(b.oferece_copia())
        b.faltando, self.cfg["ligada"] = False, False
        self.assertFalse(b.oferece_copia())


if __name__ == "__main__":
    unittest.main()
