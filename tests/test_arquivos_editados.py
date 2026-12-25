"""Arquivos que a pessoa edita à mão: BOM do Bloco de Notas e JSON quebrado não apagam ajustes nem regras."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import ajustes  # noqa: E402
import comum  # noqa: E402
import substituicoes  # noqa: E402


class ArquivosEditados(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.arq = os.path.join(t.name, "arquivo")
        for p in (mock.patch.object(ajustes, "ARQ_AJUSTES", self.arq), mock.patch.object(comum, "ARQ_VOCAB", self.arq),
                  mock.patch.object(comum, "ARQ_CHAVE", self.arq),
                  mock.patch.dict(ajustes._cache, {"mtime": -1, "dados": None}),
                  mock.patch.object(ajustes, "_log")):
            p.start()
            self.addCleanup(p.stop)

    def gravar(self, texto, codificacao="utf-8-sig"):
        with open(self.arq, "w", encoding=codificacao) as f:
            f.write(texto)

    def test_ajustes_com_bom_valem_e_sobrevivem_a_outro_salvamento(self):
        self.gravar('{"notificacoes": false}')
        self.assertIs(ajustes.ler()["notificacoes"], False)
        ajustes.salvar({"volume": 40})
        with open(self.arq, encoding="utf-8") as f:
            disco = json.load(f)
        self.assertEqual((disco["notificacoes"], disco["volume"]), (False, 40))
        self.assertFalse(os.path.exists(self.arq + ".ilegivel"))

    def test_json_quebrado_guarda_copia_antes_de_gravar(self):
        self.gravar('{"notificacoes": false,,', "utf-8")
        ajustes.salvar({"volume": 40})
        with open(self.arq + ".ilegivel", encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"notificacoes": false,,')
        self.assertEqual(ajustes.ler()["volume"], 40)
        self.assertIn("ilegível", ajustes._log.call_args.args[0])

    def test_sem_conseguir_copiar_nao_sobrescreve(self):
        self.gravar("{quebrado", "utf-8")
        with mock.patch.object(ajustes.shutil, "copyfile", side_effect=OSError("disco cheio")), \
                self.assertRaises(OSError):
            ajustes.salvar({"volume": 40})
        with open(self.arq, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{quebrado")

    def test_primeira_linha_com_bom(self):
        self.gravar("betinhus => Betinhos\n")
        self.assertEqual(substituicoes.ler_regras(self.arq), [("betinhus", "Betinhos")])
        self.gravar("Dataverse\nTeams\n")
        self.assertEqual(comum.ler_vocabulario(), ["Dataverse", "Teams"])
        self.gravar("gsk_teste\n")
        self.assertEqual(comum.ler_chave(), "gsk_teste")


if __name__ == "__main__":
    unittest.main()
