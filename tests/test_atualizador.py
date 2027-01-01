import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import atualizador  # noqa: E402


class Popup(unittest.TestCase):
    def test_sem_executavel_nao_faz_nada(self):
        with mock.patch.object(atualizador, "EXE_JANELA", "/nao/existe"):
            p = atualizador.Popup("9.9.9")
            self.assertFalse(p.aberto)
            p.fase("baixando", 0.5)  # não explode
            p.erro()

    def test_sem_versao_nao_abre(self):
        self.assertFalse(atualizador.Popup().aberto)


class LiberarExecutaveis(unittest.TestCase):
    def test_tira_do_caminho_so_os_executaveis(self):
        with tempfile.TemporaryDirectory() as app, tempfile.TemporaryDirectory() as novos:
            for nome in ("renantalk-config", "renantalk-config.exe", "ditado.pyw"):
                open(os.path.join(app, nome), "w").close()
                open(os.path.join(novos, nome), "w").close()
            with mock.patch.object(atualizador, "APP", app):
                atualizador._liberar_executaveis(novos)
            restantes = set(os.listdir(app))
            self.assertIn("ditado.pyw", restantes)
            self.assertNotIn("renantalk-config", restantes)
            self.assertNotIn("renantalk-config.exe", restantes)


class Aplicar(unittest.TestCase):
    """Atualização inteira com o release, o download e o pip simulados, numa pasta de app descartável."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.app = t.name
        for nome, texto in {"VERSION": "1.0.0 · x", "ditado.pyw": "velho", "requirements.txt": "a==1"}.items():
            self.escrever(nome, texto)
        for p in (mock.patch.object(atualizador, "APP", self.app),
                  mock.patch.object(atualizador, "EXE_JANELA", "/nao/existe")):
            p.start()
            self.addCleanup(p.stop)

    def escrever(self, nome, texto):
        with open(os.path.join(self.app, nome), "w", encoding="utf-8") as f:
            f.write(texto)

    def ler(self, nome):
        with open(os.path.join(self.app, nome), encoding="utf-8") as f:
            return f.read()

    def aplicar(self, codigo_pip=0, requisitos="a==2"):
        pacote = io.BytesIO()
        with zipfile.ZipFile(pacote, "w") as z:
            for nome, texto in {"VERSION": "2.0.0 · y", "ditado.pyw": "novo", "ui/tela.html": "t",
                                "requirements.txt": requisitos}.items():
                z.writestr(nome, texto)

        def pip(*_a, **_k):
            self.no_pip = self.ler("ditado.pyw")
            if isinstance(codigo_pip, Exception):
                raise codigo_pip
            return subprocess.CompletedProcess([], codigo_pip)

        with mock.patch.object(atualizador, "_baixar", return_value=pacote.getvalue()) as self.baixar, \
                mock.patch.object(atualizador, "_ultima_versao", return_value="2.0.0"), \
                mock.patch.object(atualizador.subprocess, "run", side_effect=pip) as self.run:
            return atualizador.verificar_e_aplicar()

    def test_atualiza_com_o_pip_antes_do_codigo(self):
        self.assertEqual(self.aplicar(), ("atualizado", "v2.0.0"))
        self.assertEqual(self.no_pip, "velho")
        self.assertEqual((self.ler("ditado.pyw"), self.ler("VERSION"), self.ler("ui/tela.html")),
                         ("novo", "2.0.0 · y", "t"))
        self.assertEqual(self.baixar.call_args.args[0], "https://github.com/renanrmsantos14/RenanTalk/releases/download/"
                         f"v2.0.0/{atualizador.PACOTE}")
        self.assertFalse(os.path.exists(os.path.join(self.app, ".nova")))

    def test_pip_que_falha_deixa_a_versao_antiga_e_a_proxima_checagem_tenta_de_novo(self):
        for falha in (1, subprocess.TimeoutExpired("pip", 600)):
            self.assertEqual(self.aplicar(falha)[0], "erro")
            self.assertEqual([self.ler(n) for n in ("ditado.pyw", "VERSION", "requirements.txt")],
                             ["velho", "1.0.0 · x", "a==1"])
        self.assertEqual(self.aplicar()[0], "atualizado")
        self.run.assert_called_once()

    def test_mesmas_dependencias_nao_rodam_o_pip(self):
        self.assertEqual(self.aplicar(requisitos="a==1")[0], "atualizado")
        self.run.assert_not_called()

    def test_troca_interrompida_mantem_o_version(self):
        real = os.replace

        def trocar(origem, destino):
            if destino.endswith("tela.html"):
                raise OSError("arquivo em uso")
            real(origem, destino)

        with mock.patch.object(atualizador.os, "replace", side_effect=trocar):
            self.assertEqual(self.aplicar()[0], "erro")
        self.assertEqual(self.ler("VERSION"), "1.0.0 · x")
        self.assertEqual(self.aplicar()[0], "atualizado")

    def procurar(self, **abrir):
        with mock.patch.object(atualizador.urllib.request, "urlopen", **abrir) as self.urlopen:
            return atualizador.verificar_e_aplicar()

    def test_versao_vem_da_pagina_de_releases_e_nao_da_api(self):
        r = mock.MagicMock()
        r.__enter__.return_value.geturl.return_value = f"{atualizador.RELEASES}/tag/v1.0.0"
        self.assertEqual(self.procurar(return_value=r)[0], "em_dia")
        self.assertNotIn("api.github.com", self.urlopen.call_args.args[0].full_url)

    def test_github_sem_acesso_diz_o_motivo(self):
        def http(codigo, **cab):
            return urllib.error.HTTPError("u", codigo, "x", cab, None)

        hora = time.strftime("%H:%M", time.localtime(time.time() + 7200))
        for erro, trecho in ((http(429, **{"Retry-After": "7200"}), hora), (http(403), "ocupado"),
                             (http(503), "fora do ar"), (urllib.error.URLError("dns"), "internet")):
            situacao, motivo = self.procurar(side_effect=erro)
            self.assertEqual(situacao, "sem_acesso")
            self.assertIn(trecho, motivo)
        self.assertEqual(self.procurar(side_effect=http(404))[0], "erro")


if __name__ == "__main__":
    unittest.main()
