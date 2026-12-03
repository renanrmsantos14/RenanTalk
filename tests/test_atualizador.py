import os
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
