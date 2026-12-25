import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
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
        rel = {"tag_name": "v2.0.0", "assets": [{"name": atualizador.PACOTE, "browser_download_url": "u"}]}

        def pip(*_a, **_k):
            self.no_pip = self.ler("ditado.pyw")
            if isinstance(codigo_pip, Exception):
                raise codigo_pip
            return subprocess.CompletedProcess([], codigo_pip)

        with mock.patch.object(atualizador, "_baixar", side_effect=[json.dumps(rel).encode(), pacote.getvalue()]), \
                mock.patch.object(atualizador.subprocess, "run", side_effect=pip) as self.run:
            return atualizador.verificar_e_aplicar()

    def test_atualiza_com_o_pip_antes_do_codigo(self):
        self.assertEqual(self.aplicar(), ("atualizado", "v2.0.0"))
        self.assertEqual(self.no_pip, "velho")
        self.assertEqual((self.ler("ditado.pyw"), self.ler("VERSION"), self.ler("ui/tela.html")),
                         ("novo", "2.0.0 · y", "t"))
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


if __name__ == "__main__":
    unittest.main()
