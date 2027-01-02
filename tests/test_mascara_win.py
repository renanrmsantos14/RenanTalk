"""Máscara do Win no atalho do Windows: soltar o Alt antes do Win não abre o menu Iniciar.

Roda no Linux: winsound, keyboard, bandeja, luz e a user32 são trocados por stubs."""
import ctypes
import os
import sys
import tempfile
import threading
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


class ColarUltimoComModificadorSegurado(unittest.TestCase):
    """Alt+V com o Alt ainda segurado: cola assim que o V sobe, sem esperar a pessoa soltar o Alt."""
    VK_ALT_ESQUERDO = 0xA4

    def setUp(self):
        ajustes.salvar({"atalho_ditar": "alt+win", "atalho_colar": "alt+v", "atalho_corrigir": "ctrl+win+c"})
        self.ordem = []
        self.fisicas = {self.VK_ALT_ESQUERDO}
        self.gravando = False
        self.colou = threading.Event()
        user32 = mock.Mock()
        user32.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk in self.fisicas else 0
        user32.keybd_event.side_effect = lambda vk, _s, flags, _e: self.ordem.append((vk, flags))
        p = carregar_plataforma(user32)
        p.keyboard.is_pressed = lambda _n: True
        p.keyboard.wait = lambda: None
        p.keyboard.hook = lambda cb: setattr(self, "cb", cb)

        def ao_colar():
            self.ordem.append("colar")
            self.colou.set()

        p.rodar(lambda _r: None, lambda: None, lambda _x: None, lambda: self.gravando, ao_colar)
        self.cb(ev("alt", "down", 56))
        self.cb(ev("v", "down", 47))
        self.ordem.clear()

    def test_solta_o_alt_e_cola_assim_que_o_v_sobe(self):
        self.cb(ev("v", "up", 47))
        self.assertTrue(self.colou.wait(0.5), "esperou o Alt ser solto")
        self.assertEqual(self.ordem, [(VK_MASCARA, 0), (VK_MASCARA, 2), (self.VK_ALT_ESQUERDO, 2), "colar"])

    def test_alt_solto_por_nos_nao_fica_preso_no_casador(self):
        self.cb(ev("v", "up", 47))
        self.assertTrue(self.colou.wait(0.5))
        self.colou.clear()
        self.cb(ev("v", "down", 47))  # sem novo Alt: é um V comum
        self.cb(ev("v", "up", 47))
        self.assertFalse(self.colou.wait(0.2))

    def test_com_o_v_segurado_nao_cola(self):
        self.assertFalse(self.colou.wait(0.2))  # a repetição do V viraria texto
        self.assertEqual(self.ordem, [])
        self.cb(ev("v", "up", 47))
        self.assertTrue(self.colou.wait(0.5))

    def test_ditado_comecado_na_espera_nao_perde_as_teclas(self):
        self.gravando = True
        self.cb(ev("v", "up", 47))
        self.assertTrue(self.colou.wait(0.5))  # quem recusa durante o ditado é o colar_ultimo
        self.assertNotIn((self.VK_ALT_ESQUERDO, 2), self.ordem)

    def test_shift_direito_e_solto_como_tecla_estendida(self):
        self.fisicas = {0xA1}  # sem a flag, o Windows soltaria o Shift esquerdo
        self.cb(ev("v", "up", 47))
        self.assertTrue(self.colou.wait(0.5))
        self.assertIn((0xA1, 1 | 2), self.ordem)

    def test_ditado_abrindo_o_microfone_nao_perde_as_teclas(self):
        self.cb(ev("v", "up", 47))
        self.cb(ev("left windows", "down", 91))  # casou alt+win antes da próxima checagem; gravando ainda é False
        self.assertTrue(self.colou.wait(0.5))
        self.assertNotIn((self.VK_ALT_ESQUERDO, 2), self.ordem)

    def test_modificador_apertado_por_ultimo_espera_soltar_tudo(self):
        self.cb(ev("v", "up", 47))
        self.assertTrue(self.colou.wait(0.5))
        self.colou.clear()
        self.ordem.clear()
        self.cb(ev("v", "down", 47))
        self.cb(ev("alt", "down", 56))  # o Alt é quem repete: soltá-lo por nós não duraria até o Ctrl+V
        self.cb(ev("v", "up", 47))
        self.assertFalse(self.colou.wait(0.2))
        self.cb(ev("alt", "up", 56))
        self.assertTrue(self.colou.wait(0.5))
        self.assertNotIn((self.VK_ALT_ESQUERDO, 2), self.ordem)


if __name__ == "__main__":
    unittest.main()
