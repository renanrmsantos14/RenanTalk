"""Ícone do RenanTalk na área de notificação do Windows (perto do relógio), com menu."""
import ctypes
import os
import threading
from ctypes import wintypes as W

import ajustes
from comum import (ARQ_LOG, ICONE, ICONES, NOME, abrir_configuracoes, definir_inicio_automatico,
                   inicio_automatico)

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
try:  # coordenadas em pixels reais em telas com escala
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:  # noqa: BLE001
    pass

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


WM_TRAY = 0x8000 + 1
ITEM_LOG, ITEM_ATUALIZAR, ITEM_SAIR, ITEM_VOCAB, ITEM_INICIO, ITEM_COLAR, ITEM_REANALISAR = 2, 3, 4, 5, 6, 7, 8
ITEM_CELULAR = 20  # e os seguintes, na ordem de `celular()`

s32 = ctypes.windll.shell32


class GUID(ctypes.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT), ("uCallbackMessage", W.UINT),
                ("hIcon", W.HICON), ("szTip", W.WCHAR * 128), ("dwState", W.DWORD), ("dwStateMask", W.DWORD),
                ("szInfo", W.WCHAR * 256), ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


class NOTIFYICONIDENTIFIER(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("guidItem", GUID)]


class MENUITEMINFOW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("fMask", W.UINT), ("fType", W.UINT), ("fState", W.UINT), ("wID", W.UINT),
                ("hSubMenu", W.HMENU), ("hbmpChecked", W.HBITMAP), ("hbmpUnchecked", W.HBITMAP),
                ("dwItemData", ctypes.c_size_t), ("dwTypeData", W.LPWSTR), ("cch", W.UINT), ("hbmpItem", W.HBITMAP)]


class BMIH(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]


g32 = ctypes.windll.gdi32
g32.CreateDIBSection.argtypes = [W.HDC, ctypes.c_void_p, W.UINT, ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD]
g32.CreateDIBSection.restype = W.HBITMAP
k32.GetModuleHandleW.restype = W.HMODULE
u32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u32.DefWindowProcW.restype = LRESULT
u32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
u32.CreateWindowExW.restype = W.HWND
u32.SetMenuItemInfoW.argtypes = [W.HMENU, W.UINT, W.BOOL, ctypes.POINTER(MENUITEMINFOW)]
u32.SetMenuDefaultItem.argtypes = [W.HMENU, W.UINT, W.UINT]
u32.GetMenuItemCount.argtypes = [W.HMENU]
s32.Shell_NotifyIconW.argtypes = [W.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
s32.Shell_NotifyIconGetRect.argtypes = [ctypes.POINTER(NOTIFYICONIDENTIFIER), ctypes.POINTER(W.RECT)]
u32.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
u32.LoadImageW.restype = W.HANDLE
u32.CreatePopupMenu.restype = W.HMENU
u32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR]
u32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, ctypes.c_void_p]
u32.DestroyMenu.argtypes = [W.HMENU]
u32.GetCursorPos.argtypes = [ctypes.POINTER(W.POINT)]
u32.SetForegroundWindow.argtypes = [W.HWND]
u32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u32.RegisterWindowMessageW.argtypes = [W.LPCWSTR]
u32.RegisterWindowMessageW.restype = W.UINT
u32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
u32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
u32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]


# ---------- bandeja ----------
class Bandeja:
    def __init__(self, ao_sair, ao_atualizar, versao: str, ao_colar=None, ao_reanalisar=None) -> None:
        self.ao_colar, self.ao_reanalisar = ao_colar, ao_reanalisar
        self.ao_sair = ao_sair
        self.ao_atualizar = ao_atualizar
        self.versao = versao
        self.celular = lambda: ("", [])  # (linha de estado, [(texto do item, ação)]), trocado por celular.py
        self.vivo = False  # o microfone do celular está em uso: bolinha no ícone
        self._bitmaps: dict[str, int] = {}
        threading.Thread(target=self._loop, daemon=True).start()

    def _dados(self) -> NOTIFYICONDATAW:
        d = NOTIFYICONDATAW()
        d.cbSize = ctypes.sizeof(d)
        d.hWnd, d.uID = self.hwnd, 1
        d.uFlags = 0x1 | 0x2 | 0x4  # MESSAGE | ICON | TIP
        d.uCallbackMessage = WM_TRAY
        d.hIcon = self.hicon_vivo if self.vivo else self.hicon
        d.szTip = (f"{NOME} · Celular ao vivo" if self.vivo
                   else f"{NOME} v{self.versao.split(' ')[0]} · segure Ctrl+Win para ditar")
        return d

    def notificar(self, texto: str) -> None:
        if not ajustes.ler()["notificacoes"]:  # desligadas: erro continua no bipe grave e no log
            return
        d = self._dados()
        d.uFlags = 0x10  # NIF_INFO: balão do Windows
        d.szInfoTitle = NOME
        d.szInfo = texto
        d.dwInfoFlags = 0x4 | 0x20  # NIIF_USER (ícone do app) | NIIF_LARGE_ICON
        s32.Shell_NotifyIconW(1, ctypes.byref(d))  # NIM_MODIFY

    def _adicionar(self) -> None:
        s32.Shell_NotifyIconW(0, ctypes.byref(self._dados()))  # NIM_ADD

    def marcar(self, vivo: bool) -> None:
        """Bolinha e dica de que a voz do celular está chegando."""
        if vivo != self.vivo:
            self.vivo = vivo
            s32.Shell_NotifyIconW(1, ctypes.byref(self._dados()))  # NIM_MODIFY

    def centro(self) -> tuple[int, int] | None:
        """Meio do ícone na tela (ou da seta dos ocultos, se ele estiver lá); None se o Windows não disser."""
        quem = NOTIFYICONIDENTIFIER(cbSize=ctypes.sizeof(NOTIFYICONIDENTIFIER), hWnd=self.hwnd, uID=1)
        r = W.RECT()
        if s32.Shell_NotifyIconGetRect(ctypes.byref(quem), ctypes.byref(r)) != 0 or r.right <= r.left:
            return None
        return (r.left + r.right) // 2, (r.top + r.bottom) // 2

    def remover(self) -> None:
        s32.Shell_NotifyIconW(2, ctypes.byref(self._dados()))  # NIM_DELETE

    def _bitmap(self, nome: str):
        """Bitmap 32 bits com transparência (gerado de SVG em app/icones) no tamanho de ícone de menu do sistema."""
        if nome not in self._bitmaps:
            alvo = u32.GetSystemMetrics(71)  # SM_CXMENUCHECK: ~16 px a 100%, maior em telas com escala
            tam = min((16, 20, 24, 32), key=lambda t: abs(t - alvo))
            caminho = os.path.join(ICONES, f"{nome}-{tam}.bgra")
            if not os.path.exists(caminho):
                return None
            dados = open(caminho, "rb").read()
            bi = BMIH(biSize=ctypes.sizeof(BMIH), biWidth=tam, biHeight=-tam, biPlanes=1, biBitCount=32)
            bits = ctypes.c_void_p()
            hbmp = g32.CreateDIBSection(None, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
            ctypes.memmove(bits, dados, len(dados))
            self._bitmaps[nome] = hbmp
        return self._bitmaps[nome]

    def _item(self, m, ident: int, texto: str, icone: str | None = None, flags: int = 0) -> None:
        u32.AppendMenuW(m, flags, ident, texto)
        if icone and (bmp := self._bitmap(icone)):
            info = MENUITEMINFOW(cbSize=ctypes.sizeof(MENUITEMINFOW), fMask=0x80, hbmpItem=bmp)  # MIIM_BITMAP
            u32.SetMenuItemInfoW(m, u32.GetMenuItemCount(m) - 1, True, ctypes.byref(info))

    def _menu(self) -> None:
        m = u32.CreatePopupMenu()
        self._item(m, 0, f"{NOME}   ·   v{self.versao.split(' ')[0]}", "marca")
        self._item(m, 0, "Segure Ctrl + Win para ditar", flags=0x1)  # MF_GRAYED
        u32.AppendMenuW(m, 0x800, 0, None)  # separador
        estado, acoes = self.celular()
        if estado:
            self._item(m, 0, estado, flags=0x1)
        for i, (texto, _) in enumerate(acoes):
            self._item(m, ITEM_CELULAR + i, texto)
        if acoes:
            u32.AppendMenuW(m, 0x800, 0, None)
        self._item(m, ITEM_VOCAB, "Configurações…", "menu-config")
        self._item(m, ITEM_COLAR, "Colar último ditado")
        self._item(m, ITEM_REANALISAR, "Reanalisar último áudio")
        self._item(m, ITEM_ATUALIZAR, "Procurar atualização", "menu-atualizar")
        self._item(m, ITEM_LOG, "Ver log", "menu-log")
        self._item(m, ITEM_INICIO, "Iniciar com o Windows", flags=0x8 if inicio_automatico() else 0)  # MF_CHECKED
        u32.AppendMenuW(m, 0x800, 0, None)
        self._item(m, ITEM_SAIR, f"Sair do {NOME}", "menu-sair")
        u32.SetMenuDefaultItem(m, ITEM_VOCAB, False)  # ação principal em negrito
        p = W.POINT()
        u32.GetCursorPos(ctypes.byref(p))
        u32.SetForegroundWindow(self.hwnd)  # sem isso o menu não fecha ao clicar fora
        item = u32.TrackPopupMenu(m, 0x100 | 0x2, p.x, p.y, 0, self.hwnd, None)  # RETURNCMD | RIGHTBUTTON
        u32.PostMessageW(self.hwnd, 0, 0, 0)
        u32.DestroyMenu(m)
        if item == ITEM_VOCAB:  # listar os microfones pode demorar: fora do laço de mensagens da bandeja
            threading.Thread(target=self.abrir_configuracoes, daemon=True).start()
        elif item >= ITEM_CELULAR:
            threading.Thread(target=acoes[item - ITEM_CELULAR][1], daemon=True).start()
        elif item == ITEM_COLAR and self.ao_colar:
            self.ao_colar()  # o foco ainda volta do menu para a janela anterior: o ditado.pyw espera um instante
        elif item == ITEM_REANALISAR and self.ao_reanalisar:
            self.ao_reanalisar()
        elif item == ITEM_ATUALIZAR:
            threading.Thread(target=self.ao_atualizar, args=(True,), daemon=True).start()
        elif item == ITEM_LOG and os.path.exists(ARQ_LOG):
            os.startfile(ARQ_LOG)
        elif item == ITEM_INICIO:
            threading.Thread(target=definir_inicio_automatico, args=(not inicio_automatico(),), daemon=True).start()
        elif item == ITEM_SAIR:
            self.remover()
            self.ao_sair()

    def abrir_configuracoes(self, aba: str = "inicio") -> None:
        abrir_configuracoes(aba)  # processo à parte: só consome memória enquanto a janela está aberta

    def _proc_janela(self, h, msg, wp, lp):
        if msg == WM_TRAY and lp == 0x202:  # LBUTTONUP: abre o app direto
            threading.Thread(target=self.abrir_configuracoes, daemon=True).start()
            return 0
        if msg == WM_TRAY and lp == 0x205:  # RBUTTONUP: menu
            self._menu()
            return 0
        if msg == self.msg_barra:  # Explorer reiniciou: recoloca o ícone
            self._adicionar()
            return 0
        return u32.DefWindowProcW(h, msg, wp, lp)

    def _loop(self) -> None:
        self._proc = WNDPROC(self._proc_janela)
        inst = k32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=inst, lpszClassName="RenanTalkBandeja")
        u32.RegisterClassW(ctypes.byref(wc))
        self.msg_barra = u32.RegisterWindowMessageW("TaskbarCreated")  # antes: a criação já dispara mensagens
        self.hwnd = u32.CreateWindowExW(0, "RenanTalkBandeja", NOME, 0, 0, 0, 0, 0, None, None, inst, None)
        tam = u32.GetSystemMetrics(49)  # SM_CXSMICON
        self.hicon = u32.LoadImageW(None, ICONE, 1, tam, tam, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        self.hicon_vivo = (u32.LoadImageW(None, os.path.join(ICONES, "renantalk-vivo.ico"), 1, tam, tam, 0x10)
                           or self.hicon)
        self._adicionar()
        msg = W.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
