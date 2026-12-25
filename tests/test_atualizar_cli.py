"""Atualização pela janela: o ditado em execução fecha sozinho depois do que está fazendo; se não atende, é encerrado."""
import contextlib
import io
import os
import runpy
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())
os.environ.setdefault("APPDATA", os.environ["XDG_CONFIG_HOME"])
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
import atualizador  # noqa: E402
import comum  # noqa: E402

ATENDE = """import os, sys, time
while not os.path.exists(sys.argv[1]): time.sleep(.05)
os.remove(sys.argv[1]); time.sleep(.8); open(sys.argv[2], "w").close()"""
NAO_ATENDE = "import time; time.sleep(60)"


@unittest.skipIf(sys.platform == "win32", "identifica o processo pelo /proc")
class FecharDitado(unittest.TestCase):
    def rodar(self, codigo):
        with tempfile.TemporaryDirectory() as pasta:
            script, pedido, fim, arq_pid = (os.path.join(pasta, n) for n in ("ditado.pyw", "pedido", "fim", "pid"))
            with open(script, "w") as f:
                f.write(codigo)
            ditado = subprocess.Popen([sys.executable, script, pedido, fim])
            self.addCleanup(ditado.kill)
            with open(arq_pid, "w") as f:
                f.write(str(ditado.pid))
            ordem = []

            def abrir(args, *a, **k):
                ordem.append((ditado.poll(), os.path.exists(fim)))
                return mock.MagicMock()

            with mock.patch.object(atualizador, "PEDIDO", pedido), mock.patch.object(comum, "ARQ_PID", arq_pid), \
                    mock.patch.object(comum, "ARQ_LOG", os.path.join(pasta, "log")), \
                    mock.patch.object(atualizador, "verificar_e_aplicar", return_value=("atualizado", "v9")), \
                    mock.patch.object(sys, "argv", ["atualizar_cli.py", str(ditado.pid)]), \
                    mock.patch.object(subprocess, "Popen", side_effect=abrir), \
                    contextlib.redirect_stdout(io.StringIO()):
                runpy.run_path(os.path.join(APP, "atualizar_cli.py"))
            self.assertFalse(os.path.exists(pedido))
            return ordem

    def test_espera_o_ditado_terminar_antes_de_abrir_a_versao_nova(self):
        self.assertEqual(self.rodar(ATENDE), [(0, True)])

    def test_versao_antiga_que_nao_atende_e_encerrada(self):
        comecou = time.monotonic()
        self.assertEqual(self.rodar(NAO_ATENDE), [(-9, False)])
        self.assertLess(time.monotonic() - comecou, 15)


if __name__ == "__main__":
    unittest.main()
