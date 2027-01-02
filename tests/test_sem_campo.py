"""Ditado sem campo de texto com o foco: a leitura (`foco.py`) e o botão Copiar no lugar da colagem."""
import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, APP)
import ajustes  # noqa: E402
import foco  # noqa: E402


def ler_app(nome: str) -> str:
    with open(os.path.join(APP, nome), encoding="utf-8") as f:
        return f.read()


class Classificar(unittest.TestCase):
    def test_o_que_recebe_texto_e_o_que_nao_recebe(self):
        for nome, args, resposta in (
            ("campo comum", (50004, "Win32", False, True), True),
            ("campo sem ValuePattern", (50004, "WPF", None, False), True),
            ("campo só leitura", (50004, "Win32", True, False), False),
            ("editor de página (contenteditable)", (foco.GRUPO, "Chrome", False, True), True),
            ("célula do Excel", (50029, "", False, False), True),
            ("página, depois de clicar fora do campo", (foco.DOCUMENTO, "Chrome", True, True), False),
            ("página inteira editável", (foco.DOCUMENTO, "Chrome", False, True), True),
            ("botão", (foco.BOTAO, "Chrome", None, False), False),
            ("arquivo no Explorador, que tem valor", (foco.ITEM_LISTA, "DirectUI", False, False), False),
            ("documento do Word", (foco.DOCUMENTO, "Win32", None, False), None),
            ("terminal", (50025, "XAML", None, False), None),
            ("app sem acessibilidade", (50033, "Win32", None, False), None),
        ):
            self.assertIs(foco.classificar(*args), resposta, nome)


class Leituras(unittest.TestCase):
    def setUp(self):
        foco._acordados.clear()
        foco._pedido = None

    def ler(self, *leituras, navegador=0):
        leituras = [x if isinstance(x, Exception) else (x, navegador) for x in leituras]
        with mock.patch.object(foco, "_uma_leitura", side_effect=leituras) as self.leitura, \
                mock.patch.object(foco, "ENTRE_S", 0), mock.patch.object(foco, "log"):
            return foco.campo_de_texto()

    def test_nao_so_vale_repetido_e_duvida_nao_atrasa(self):
        self.assertIs(self.ler(True), True)
        self.assertIs(self.ler(False, False), False)
        self.assertIs(self.ler(False, True), True)
        self.assertIsNone(self.ler(None))  # terminal: uma leitura só

    def test_navegador_recem_aberto_tem_tempo_de_acordar(self):
        self.assertIs(self.ler(None, False, False, False, True, navegador=7), True)
        self.assertIs(self.ler(*[False] * foco.LEITURAS, navegador=7), False)
        self.assertEqual(self.leitura.call_count, foco.LEITURAS)
        self.assertIs(self.ler(False, False, navegador=7), False)  # já acordado: duas bastam
        self.assertIsNone(self.ler(*[None] * foco.LEITURAS, navegador=8))

    def test_app_que_nao_responde_ou_quebra_vira_nao_sei(self):
        self.assertIsNone(self.ler(OSError("COM")))
        with mock.patch.object(foco, "LIMITE_S", 0.05), mock.patch.object(foco, "log"), \
                mock.patch.object(foco, "_ler", side_effect=lambda: time.sleep(0.3)):
            inicio = time.monotonic()
            self.assertIsNone(foco.campo_de_texto())
            self.assertIsNone(foco.campo_de_texto())  # a presa não segura o próximo ditado
            self.assertLess(time.monotonic() - inicio, 0.25)


class SemCampo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        loader = importlib.machinery.SourceFileLoader("ditado_sem_campo", os.path.join(APP, "ditado.pyw"))
        cls.d = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.d)

    def setUp(self):
        d = self.d
        d.gravando, d.para_copiar, d.ultimo = False, "", None
        for p in (mock.patch.object(d, "LUZ"), mock.patch.object(d, "log"), mock.patch.object(d, "avisar"),
                  mock.patch.object(d, "transcrever", return_value="Oi, tudo bem com você?"),
                  mock.patch.object(d.plat, "bipe"), mock.patch.object(d.plat, "enter"),
                  mock.patch.object(d.plat, "app_ativo", return_value="chrome"),
                  mock.patch.object(d.plat, "modificador_apertado", return_value=False),
                  mock.patch.object(d.plat, "colar", return_value=True),
                  mock.patch.object(d.plat, "copiar", return_value=True, create=True),
                  mock.patch.object(d.plat, "campo_de_texto", return_value=False),
                  mock.patch.object(d.historico, "gravar", return_value=1),
                  mock.patch.object(d.ajustes, "ler", return_value=ajustes.normalizar({"modo": "literal"}))):
            p.start()
            self.addCleanup(p.stop)

    def ditar(self):
        self.d.transcrever_e_colar(b"", 2.0)

    def test_sem_campo_nao_cola_e_oferece_copiar(self):
        d = self.d
        self.ditar()
        d.plat.colar.assert_not_called()
        d.LUZ.definir.assert_called_once_with("copiar", texto="Nenhum campo de texto", botao=True)
        d.historico.gravar.assert_called_once()  # "Colar último ditado" continua valendo
        self.assertIsNone(d.ultimo)  # nada para corrigir falando
        d.copiar_oferecido()
        d.plat.copiar.assert_called_once_with("Oi, tudo bem com você?")
        d.LUZ.definir.assert_called_with("colado", texto="Copiado")
        d.copiar_oferecido()  # segundo clique: nada
        d.plat.copiar.assert_called_once()

    def test_com_campo_ou_sem_saber_cola_como_antes(self):
        for resposta in (True, None):
            self.d.plat.campo_de_texto.return_value = resposta
            self.ditar()
            self.d.LUZ.definir.assert_called_with("colado", texto="Colado")
        self.assertEqual(self.d.plat.colar.call_count, 2)

    def test_sem_a_barra_cola_como_antes(self):
        self.d.LUZ.oferece_copia.return_value = False
        self.ditar()
        self.d.plat.colar.assert_called_once()
        self.d.plat.campo_de_texto.assert_not_called()

    def test_com_outro_ditado_na_barra_avisa_que_ficou_no_historico(self):
        d = self.d
        outro = d.vezes.entrar()
        self.addCleanup(d.vezes.sair, outro)
        with mock.patch.object(d.vezes, "esperar", return_value=True):
            self.ditar()
        d.LUZ.definir.assert_not_called()
        self.assertIn("Histórico", d.avisar.call_args.args[1])

    def test_luz_de_cada_sistema_tem_o_que_o_ditado_usa(self):
        usados = set(re.findall(r"\bLUZ\.(\w+)\(", ler_app("ditado.pyw"))) - {"ouviu_voz"}  # só depois de avisa_silencio()
        for arquivo in ("luz.py", "plataforma_linux.py"):
            classe = ler_app(arquivo).split("class Luz", 1)[1].split("\nclass ", 1)[0]
            self.assertLessEqual(usados, set(re.findall(r"    def (\w+)", classe)), arquivo)

    def test_area_de_transferencia_ocupada_avisa(self):
        self.ditar()
        self.d.plat.copiar.return_value = False
        self.d.copiar_oferecido()
        self.assertEqual(self.d.LUZ.definir.call_args.args, ("erro",))

    def test_colar_ultimo_sem_campo_tambem_oferece(self):
        d = self.d
        with mock.patch.object(d.historico, "listar", return_value=[{"texto": "anterior", "id": 3}]), \
                mock.patch.object(d, "reenviar", return_value=False), mock.patch.object(d.threading, "Thread") as fio:
            d.colar_ultimo()
            fio.call_args.kwargs["target"]()
        d.plat.colar.assert_not_called()
        self.assertEqual(d.para_copiar, "anterior")


if __name__ == "__main__":
    unittest.main()
