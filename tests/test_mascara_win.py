"""Máscara do Win no atalho do Windows: soltar o Alt antes do Win não abre o menu Iniciar.

Roda no Linux: winsound, keyboard, bandeja, luz e a user32 são trocados por stubs."""
import ctypes
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = TMP  # nunca toca nos ajustes reais (Linux e Windows)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import ajustes  # noqa: E402

VK_MASCARA = 0xE8


def carregar_plataforma(user32):
    stubs = {n: types.ModuleType(n) for n in ("winsound", "keyboard", "bandeja", "luz")}
    stubs["bandeja"].Bandeja = stubs["luz"].Luz = object
    stubs["keyboard"].KeyboardEvent = object
    with mock.patch.dict(sys.modules, stubs), \
            mock.patch.object(ctypes, "WinDLL", mock.Mock(), create=True):
        sys.modules.pop("plataforma_windows", None)
        import plataforma_windows as p
    p.keyboard = stubs["keyboard"]
    p.ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(user32=user32))
    return p


def ev(nome, tipo, scan):
    return types.SimpleNamespace(name=nome, event_type=tipo, scan_code=scan, is_keypad=False)


class MascaraWin(unittest.TestCase):
    def setUp(self):
        ajustes.salvar({"atalho_ditar": "alt+win", "atalho_colar": "ctrl+win+v", "atalho_corrigir": "ctrl+win+c"})
        self.assertEqual(ajustes.ler()["atalho_ditar"], "alt+win")
        self.ordem = []
        self.gravando = False
        user32 = mock.Mock()
        user32.keybd_event.side_effect = lambda vk, *_: self.ordem.append(("tecla", vk))
        self.p = carregar_plataforma(user32)
        self.p.keyboard.is_pressed = lambda _n: True
        self.p.keyboard.wait = lambda: None
        self.p.keyboard.hook = lambda cb: setattr(self, "cb", cb)

        def iniciar(r):
            self.gravando = True
            self.ordem.append(r)

        def parar():
            self.gravando = False
            self.ordem.append("parar")

        self.p.rodar(iniciar, parar, lambda _x: self.ordem.append("outra"), lambda: self.gravando)

    def test_mascara_ao_casar_o_atalho_com_win_apertado(self):
        self.cb(ev("alt", "down", 56))
        self.cb(ev("left windows", "down", 91))
        self.assertEqual(self.ordem[:3], [("tecla", VK_MASCARA), ("tecla", VK_MASCARA), "iniciar"])

    def test_toque_da_mascara_nao_cancela_o_ditado(self):
        self.cb(ev("alt", "down", 56))
        self.cb(ev("left windows", "down", 91))
        self.cb(ev("", "down", -VK_MASCARA))  # o hook recebe de volta o toque injetado
        self.cb(ev("", "up", -VK_MASCARA))
        self.assertNotIn("outra", self.ordem)
        self.assertTrue(self.gravando)

    def test_soltar_alt_antes_do_win_mascara_antes_de_parar(self):
        self.cb(ev("alt", "down", 56))
        self.cb(ev("left windows", "down", 91))
        self.ordem.clear()
        self.cb(ev("alt", "up", 56))  # Alt solto milissegundos antes do Win
        self.assertEqual(self.ordem, [("tecla", VK_MASCARA), ("tecla", VK_MASCARA), "parar"])


if __name__ == "__main__":
    unittest.main()
