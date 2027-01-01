"""Barra do ditado, perto da borda do monitor ativo: as barras da voz, o tempo, o envio, "Colado", "Não ouvi sua voz" e os
erros (desenho em docs/features/barra-ditado/prototipo.html, medidas em `fita.py`).

Janela em camadas (per-pixel alpha), sempre por cima e sem foco. Só recebe clique no "Não ouvi sua voz", por causa do botão
Reanalisar, e mesmo ali nunca fica ativa: o texto é colado no campo que já estava em uso.
"""
import ctypes
import queue
import threading
import time
from ctypes import wintypes as W

import numpy as np

import ajustes
import bandeira
import fita
import gdip
from comum import log

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
k32 = ctypes.windll.kernel32
try:  # coordenadas em pixels reais em telas com escala
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:  # noqa: BLE001
    pass

FPS = 60
SOMBRA = 22  # px em volta da barra para a sombra
DISTANCIA = 12  # da barra até a borda da tela (ou a barra de tarefas)
ENTRADA_S, SAIDA_S, SOBE = 0.22, 0.18, 10  # aparece subindo 10 px
BOTAO = "Reanalisar"
GWL_EXSTYLE, TRANSPARENTE = -20, 0x20

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]


class BLEND(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("fmt", ctypes.c_ubyte)]


class BMIH(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD), ("biBitCount", W.WORD),
                ("biCompression", W.DWORD), ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG),
                ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]


u32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u32.DefWindowProcW.restype = LRESULT
u32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
u32.CreateWindowExW.restype = W.HWND
u32.UpdateLayeredWindow.argtypes = [W.HWND, W.HDC, ctypes.POINTER(W.POINT), ctypes.POINTER(W.SIZE), W.HDC,
                                    ctypes.POINTER(W.POINT), W.COLORREF, ctypes.POINTER(BLEND), W.DWORD]
u32.GetDC.argtypes = [W.HWND]
u32.GetDC.restype = W.HDC
u32.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
u32.MonitorFromWindow.restype = W.HMONITOR
u32.GetMonitorInfoW.argtypes = [W.HMONITOR, ctypes.c_void_p]
u32.GetForegroundWindow.restype = W.HWND
u32.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
u32.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
u32.PeekMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT]
u32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
u32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
g32.CreateCompatibleDC.argtypes = [W.HDC]
g32.CreateCompatibleDC.restype = W.HDC
g32.CreateDIBSection.argtypes = [W.HDC, ctypes.c_void_p, W.UINT, ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD]
g32.CreateDIBSection.restype = W.HBITMAP
g32.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
g32.SelectObject.restype = W.HGDIOBJ
g32.DeleteObject.argtypes = [W.HGDIOBJ]
k32.GetModuleHandleW.restype = W.HMODULE
g32.DeleteDC.argtypes = [W.HDC]
u32.GetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int]
u32.GetWindowLongPtrW.restype = LRESULT
u32.SetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int, LRESULT]
u32.SetWindowLongPtrW.restype = LRESULT
u32.GetCursorPos.argtypes = [ctypes.POINTER(W.POINT)]
u32.LoadCursorW.argtypes = [W.HINSTANCE, ctypes.c_void_p]
u32.LoadCursorW.restype = W.HANDLE
u32.SetCursor.argtypes = [W.HANDLE]


def _escala(monitor) -> float:
    """1,0 a 96 dpi; 1,5 numa tela a 150%."""
    x, y = W.UINT(96), W.UINT(96)
    try:
        ctypes.windll.shcore.GetDpiForMonitor(W.HMONITOR(monitor), 0, ctypes.byref(x), ctypes.byref(y))
    except Exception:  # noqa: BLE001 - Windows antigo: fica a 100%
        pass
    return x.value / 96


def _sem_animacao() -> bool:
    """"Efeitos de animação" desligado no Windows."""
    liga = W.BOOL(True)
    u32.SystemParametersInfoW(0x1042, 0, ctypes.byref(liga), 0)
    return not liga.value


class Luz:
    def __init__(self) -> None:
        self.ao_reanalisar = lambda: None  # o ditado troca pela reanálise do último áudio
        self.pedidos: queue.SimpleQueue = queue.SimpleQueue()
        self.volume = 0.0
        self.voz: bool | None = None  # None = ainda não deu para saber
        self.estado, self.texto, self.botao, self.ingles, self.microfone = "idle", "", False, False, ""
        self.cfg = ajustes.ler()["luz"]
        self.fita, self.relogio = fita.Gravacao(), fita.Relogio()
        self.tela: gdip.Tela | None = None
        self.medida = None  # (largura, altura, escala) do bitmap atual
        self.hbmp = None
        self.area_botao = (0.0, 0.0, 0.0, 0.0)  # em px da janela
        self.sobre = self.apertado = False
        self.calada = 0.0  # desde quando mostra "Não ouço sua voz"
        threading.Thread(target=self._loop, daemon=True).start()

    # API usada pelo ditado
    def definir(self, estado: str, ingles: bool = False, texto: str = "", microfone: str = "", botao: bool = False) -> None:
        """rec, proc, colado, nada (não ouviu voz), erro ou done (some sem dizer nada)."""
        if estado == "rec":
            self.voz = None
        self.pedidos.put((estado, ingles, texto, microfone, botao, time.perf_counter()))

    def audio(self, v: float) -> None:
        self.volume = max(self.volume, v)

    def ouviu_voz(self, ouviu: bool) -> None:
        """Durante a gravação: há fala no que já foi gravado?"""
        self.voz = ouviu

    # interno: tudo daqui para baixo roda só no laço
    def _loop(self) -> None:
        self._proc = WNDPROC(self._mensagem)
        inst = k32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=inst, lpszClassName="LuzDitado")
        u32.RegisterClassW(ctypes.byref(wc))
        ex = 0x80000 | TRANSPARENTE | 0x8 | 0x80 | 0x8000000  # LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE
        self.hwnd = u32.CreateWindowExW(ex, "LuzDitado", "", 0x80000000, 0, 0, 1, 1, None, None, inst, None)
        self.ecra = u32.GetDC(None)
        self.mem = g32.CreateCompatibleDC(self.ecra)
        self.mao, self.seta = u32.LoadCursorW(None, 32649), u32.LoadCursorW(None, 32512)
        msg = W.MSG()
        quadro = 0
        while True:
            try:
                if self.estado == "idle":
                    u32.ShowWindow(self.hwnd, 0)
                    self._receber(self.pedidos.get())
                while not self.pedidos.empty():
                    self._receber(self.pedidos.get())
                if self.estado == "idle":
                    continue
                while u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    u32.TranslateMessage(ctypes.byref(msg))
                    u32.DispatchMessageW(ctypes.byref(msg))
                self._quadro()
                quadro += 1
                if quadro % (FPS // 4) == 0:  # a barra de tarefas também é "sempre no topo": reafirma
                    self._topo()
            except Exception as e:  # noqa: BLE001 - a barra nunca para: some e volta no próximo ditado
                log(f"barra: falhou ({e!r})")
                self.estado = "idle"
            time.sleep(1 / FPS)

    def _mensagem(self, h, m, w, l):
        if m == 0x21:  # WM_MOUSEACTIVATE: o clique no botão não tira o foco do campo
            return 3  # MA_NOACTIVATE
        if m == 0x20 and self.botao:  # WM_SETCURSOR
            u32.SetCursor(self.mao if self._no_botao() else self.seta)
            return 1
        if m == 0x201:  # WM_LBUTTONDOWN
            self.apertado = self._no_botao()
        elif m == 0x202:  # WM_LBUTTONUP
            clicou, self.apertado = self.apertado and self._no_botao(), False
            if clicou and self.estado == "nada" and not self.saindo:
                self._clicavel(False)  # um clique só
                self.ao_reanalisar()
        return u32.DefWindowProcW(h, m, w, l)

    def _no_botao(self) -> bool:
        p = W.POINT()
        u32.GetCursorPos(ctypes.byref(p))
        x0, y0, x1, y1 = self.area_botao
        return self.botao and x0 <= p.x - self.x < x1 and y0 <= p.y - self.y < y1

    def _clicavel(self, sim: bool) -> None:
        """Fora do "Não ouvi" o clique atravessa a barra."""
        self.botao = sim
        atual = u32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        u32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, atual & ~TRANSPARENTE if sim else atual | TRANSPARENTE)

    def _receber(self, pedido: tuple) -> None:
        estado, ingles, texto, microfone, botao, quando = pedido
        if estado == "idle" or (estado == "done" and self.estado == "idle"):
            return
        nova = estado == "rec" or self.estado == "idle"
        if nova:
            self.cfg = ajustes.ler()["luz"]  # vale a partir deste ditado
        if not self.cfg["ligada"]:  # desligada: não mostra a barra (o bipe e o resto do ditado seguem normais)
            self.estado = "idle"
            return
        if estado == "done":  # some com o que estava mostrando
            self.saindo = self.saindo or quando
            return
        if nova:
            aparecendo = self.estado == "idle"
            self.ingles = ingles
            self.calmo = _sem_animacao()
            self._posicionar()
            if aparecendo:
                self.nascida, self.larga, self.veloc, self.anterior = quando, None, 0.0, time.perf_counter()
        if estado == "rec":
            self.fita, self.relogio, self.volume = fita.Gravacao(self.cores), fita.Relogio(), 0.0
            self.microfone = fita.nome_curto(microfone)
        self.estado, self.texto, self.t0, self.saindo = estado, texto, quando, 0.0
        self.apertado = False
        self._clicavel(botao)
        self.para = self._largura()
        if self.larga is None:
            self.larga = self.para * 0.8
            if estado != "rec":  # reanálise: não há gravação nova para mostrar
                self.fita = fita.Gravacao(self.cores)

    def _posicionar(self) -> None:
        mon = u32.MonitorFromWindow(u32.GetForegroundWindow(), 2)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        u32.GetMonitorInfoW(mon, ctypes.byref(mi))
        self.k = k = _escala(mon) * fita.TAMANHOS[self.cfg["espessura"]]
        self.cores = fita.CORES[self.cfg["cor"]]
        w, h = round((fita.LARGURA_MAX + 2 * SOMBRA) * k), round((fita.ALTURA + 2 * SOMBRA) * k)
        t = mi.rcWork
        self.x = (t.left + t.right - w) // 2
        fora = round((DISTANCIA - SOMBRA) * k)
        self.y = t.top + fora if self.cfg["posicao"] == "topo" else t.bottom - h - fora
        if (w, h, k) != self.medida:
            self._criar_bitmap(w, h)
            self.medida = (w, h, k)
            self.bandeira = bandeira.eua(k)
        self._topo()

    def _criar_bitmap(self, w: int, h: int) -> None:
        bi = BMIH(biSize=ctypes.sizeof(BMIH), biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32)
        bits = ctypes.c_void_p()
        hbmp = g32.CreateDIBSection(self.mem, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        if self.tela:
            self.tela.fechar()
        g32.SelectObject(self.mem, hbmp)
        if self.hbmp:
            g32.DeleteObject(self.hbmp)
        self.hbmp, self.w, self.h = hbmp, w, h
        self.img = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_ubyte)), (h, w, 4))
        self.tela = gdip.Tela(bits, w, h)
        self.dx = np.abs(np.arange(w, dtype=np.float32) + 0.5 - w / 2)[None, :]
        self.dy = (np.arange(h, dtype=np.float32) + 0.5 - h / 2)[:, None]
        self.corpo_de = None

    def _topo(self) -> None:
        u32.SetWindowPos(self.hwnd, W.HWND(-1), 0, 0, 0, 0, 0x10 | 0x2 | 0x1 | 0x40)  # topo, sem foco, mostrar

    def _texto(self, peso: int, px: float) -> float:
        return self.tela.medir(self.texto, peso, px * self.k)[0] / self.k

    def _largura(self) -> float:
        """Largura da barra no estado atual, em px do desenho."""
        extra = fita.COM_BANDEIRA if self.ingles else 0
        if self.estado == "proc":
            return fita.LARGURA_PROC + extra
        if self.estado == "colado":
            return max(fita.LARGURA_COLADO, self._texto(500, 14) + 24 + 2 * 28)
        if self.estado == "erro":
            return min(fita.LARGURA_MAX, max(200, self._texto(500, 14) + 2 * 24))
        if self.estado == "nada":
            return 20 + self._texto(500, 14) + (14 + self._largura_botao() + 7 if self.botao else 20)
        return fita.LARGURA + extra

    def _contorno(self) -> tuple[int, float]:
        """Cor do fio e opacidade dele no alto; embaixo ele quase some, como luz vinda de cima."""
        if self.estado == "rec" and self.voz is False:
            return fita.AVISO, 1.0
        return (fita.ERRO, 1.0) if self.estado in ("nada", "erro") else (fita.FIO, 0.22)

    def _corpo(self, larga: float, contorno: tuple[int, float]) -> None:
        """Cápsula escura em degradê, com fio de 1 px e sombra, por distância até a borda."""
        k, chave = self.k, (round(larga * 4), contorno)
        if self.corpo_de != chave:
            r = fita.ALTURA * k / 2
            meia = larga * k / 2 - r
            qx = np.maximum(self.dx - meia, 0)
            d = np.sqrt(qx * qx + self.dy ** 2) - r
            sombra = np.sqrt(qx * qx + (self.dy - 4 * k) ** 2) - r
            dentro = np.clip(0.5 - d, 0, 1)
            desce = np.clip(self.dy / (fita.ALTURA * k) + 0.5, 0, 1)
            fio = np.clip(d + max(1.0, k) + 0.5, 0, 1) * contorno[1] * (1 - (0.73 if contorno[0] == fita.FIO else 0.6) * desce)
            escuro = 0.38 * np.clip(0.5 - sombra / (14 * k), 0, 1) ** 2 * (1 - dentro)
            corpo = np.empty((self.h, self.w, 4), np.uint8)
            for i, desloca in enumerate((0, 8, 16)):  # BGRA, cor pré-multiplicada
                cor = contorno[0] >> desloca & 255
                fundo = fita.entre(fita.FUNDO_ALTO >> desloca & 255, fita.FUNDO_BAIXO >> desloca & 255, desce)
                corpo[..., i] = (fundo + (cor - fundo) * fio) * dentro
            corpo[..., 3] = (dentro + escuro) * 255
            self.corpo, self.corpo_de = corpo, chave
        self.img[:] = self.corpo

    def _quadro(self) -> None:
        agora = time.perf_counter()
        t = agora - self.t0
        prazo = fita.DURACAO.get(self.estado)
        if self.estado == "nada" and not self.botao:
            prazo = fita.NADA_SEM_BOTAO_S
        self.sobre = self._no_botao()
        if self.sobre:  # com o ponteiro no botão, espera o clique
            self.t0 += 1 / FPS
        elif prazo and t > prazo and not self.saindo:
            self.saindo = agora
        chega = 1.0 if self.calmo else fita.curva((agora - self.nascida) / ENTRADA_S)
        alfa = chega
        if self.saindo:
            alfa *= 0.0 if self.calmo else 1 - (agora - self.saindo) / SAIDA_S
            if alfa <= 0:
                self._clicavel(False)
                self.estado = "idle"
                return
        if self.calmo:
            self.larga = self.para
        else:
            self.larga, self.veloc = fita.mola(self.larga, self.veloc, self.para, agora - self.anterior)
        self.anterior = agora
        self._corpo(self.larga, self._contorno())
        getattr(self, f"_ver_{self.estado}")(t, agora)
        self.tela.terminar()
        sobe = round((1 - chega) * SOBE * self.k) * (-1 if self.cfg["posicao"] == "topo" else 1)
        u32.UpdateLayeredWindow(self.hwnd, self.ecra, ctypes.byref(W.POINT(self.x, self.y + sobe)),
                                ctypes.byref(W.SIZE(self.w, self.h)), self.mem, ctypes.byref(W.POINT(0, 0)), 0,
                                ctypes.byref(BLEND(0, 0, round(255 * min(1.0, max(0.0, alfa))), 1)), 2)

    # o conteúdo de cada estado; x conta da ponta esquerda da barra, em px do desenho
    def _x(self, x: float) -> float:
        return self.w / 2 + (x - self.larga / 2) * self.k

    def _escrever(self, texto: str, x: float, peso: int, px: float, rgb: int, alfa: float = 1.0, desce: float = 0.0) -> None:
        self.tela.texto(texto, self._x(x), self.h / 2 + desce * self.k, peso, px * self.k, rgb, alfa)

    def _subindo(self, texto: str, x: float, peso: int, px: float, rgb: int, t: float) -> None:
        """O texto entra letra por letra, de baixo para cima; depois é desenhado inteiro."""
        if self.calmo or t > fita.LETRA_S + len(texto) * fita.ENTRE_LETRAS_S:
            self._escrever(texto, x, peso, px, rgb)
            return
        for i, letra in enumerate(texto):
            p = fita.curva((t - i * fita.ENTRE_LETRAS_S) / fita.LETRA_S)
            if p > 0:
                antes = self.tela.medir(texto[:i], peso, px * self.k)[0] / self.k if i else 0
                self._escrever(letra, x + antes, peso, px, rgb, p, desce=(1 - p) * 9)

    def _barras(self, barras, grossura: float = fita.BARRA) -> None:
        k, meio = self.k, self.h / 2
        for x, y, altura, cor, alfa in barras:
            if not 8 < x < self.larga - 8:  # a barra encolhe mais rápido do que elas se juntam
                continue
            meia = max(0.0, altura - grossura) / 2 * k
            x, y = self._x(x), meio + y * k
            self.tela.linha(x, y - meia, x, y + meia + 0.01, grossura * k, cor, alfa)

    def _bandeira(self, alfa: float) -> None:
        f = self.bandeira * alfa
        h, w = f.shape[:2]
        y0, x0 = (self.h - h) // 2, round(self._x(fita.MARGEM))
        reg = self.img[y0:y0 + h, x0:x0 + w].astype(np.float32)
        fundo = 1 - f[..., 3:]
        reg[..., :3] = f[..., 2::-1] * 255 + reg[..., :3] * fundo  # BGRA
        reg[..., 3:] = f[..., 3:] * 255 + reg[..., 3:] * fundo
        self.img[y0:y0 + h, x0:x0 + w] = reg.astype(np.uint8)

    def _inicio(self, t: float) -> float:
        """Desenha a bandeira do inglês e devolve o espaço que ela tomou."""
        if not self.ingles:
            return 0
        self._bandeira(1.0 if self.calmo else min(1.0, t / 0.16))
        return fita.COM_BANDEIRA

    def _ver_rec(self, t: float, agora: float) -> None:
        extra = self._inicio(t)
        esq, dir_ = fita.FITA_ESQ + extra, self.larga - self._tempo(t, agora) - 12
        nome = self.tela.caber(self.microfone, 500, 13 * self.k, (fita.FITA_ESQ - fita.MARGEM - 4) * self.k)
        self._subindo(nome, fita.MARGEM + extra, 500, 13, fita.APAGADO, t)
        self.fita.ouvir(fita.nivel(self.volume * 2500))
        self.volume = 0.0
        self.fita.avancar(t)
        if self.voz is False:
            self.calada = self.calada or agora
            aviso = "Não ouço sua voz"
            largo = self.tela.medir(aviso, 500, 13 * self.k)[0] / self.k
            self._subindo(aviso, (esq + dir_ - largo) / 2, 500, 13, fita.AVISO, agora - self.calada)
        else:
            self.calada = 0.0
            self._barras(self.fita.correndo(t, esq, dir_, self.calmo))

    def _tempo(self, t: float, agora: float) -> float:
        """Escreve o tempo na direita e devolve o espaço que ele tomou."""
        digitos = self.relogio.quadro(t, agora)
        passo = max(self.tela.medir(d, 600, 15 * self.k)[0] for d in "0123456789") / self.k  # largura igual: não treme
        pontos = self.tela.medir(":", 600, 15 * self.k)[0] / self.k
        x = self.larga - fita.MARGEM
        for c, antes, p in reversed(digitos):
            casa = pontos if c == ":" else passo
            x -= casa
            trocas = [(c, 1.0, 0.0)] if self.calmo or p >= 1 else [(c, p, (1 - p) * 13), (antes, 1 - p, -p * 13)]
            for letra, alfa, desce in trocas:
                largo = self.tela.medir(letra, 600, 15 * self.k)[0] / self.k
                self._escrever(letra, x + (casa - largo) / 2, 600, 15, fita.TEXTO, alfa, desce)
        return self.larga - x

    def _ver_proc(self, t: float, agora: float) -> None:
        self._barras(self.fita.escrevendo(t, (self._inicio(t) + self.larga) / 2, self.calmo))

    def _ver_colado(self, t: float, agora: float) -> None:
        x = (self.larga - 24 - self._texto(500, 14)) / 2  # ✓ e texto, juntos no meio
        self._barras(self.fita.virando_certo(t, self.larga / 2, x + 7, self.calmo), 2.6)
        self._subindo(self.texto, x + 24, 500, 14, fita.TEXTO, t - 0.22)

    def _largura_botao(self) -> float:
        return self.tela.medir(BOTAO, 600, 13 * self.k)[0] / self.k + 26

    def _ver_nada(self, t: float, agora: float) -> None:
        if not self.botao:
            self._subindo(self.texto, (self.larga - self._texto(500, 14)) / 2, 500, 14, fita.TEXTO, t)
            return
        self._subindo(self.texto, 20, 500, 14, fita.TEXTO, t)
        largo = self._largura_botao()
        x, meio = self.larga - 7 - largo, self.h / 2
        p = 1.0 if self.calmo else fita.curva((t - 0.16) / 0.4)
        alto = 32 * (0.85 + 0.15 * p) * (0.96 if self.apertado else 1)
        cor = fita.mistura(0xFFFFFF, fita.FUNDO_BAIXO, 0.3 if self.apertado else 0.14 if self.sobre else 0.0)
        self.tela.linha(self._x(x + 16), meio, self._x(x + largo - 16), meio, alto * self.k, cor, p)
        self._escrever(BOTAO, x + 13, 600, 13, fita.SOBRE, p)
        self.area_botao = (self._x(x), meio - 16 * self.k, self._x(x + largo), meio + 16 * self.k)

    def _ver_erro(self, t: float, agora: float) -> None:
        texto = self.tela.caber(self.texto, 500, 14 * self.k, (self.larga - 40) * self.k)
        largo = self.tela.medir(texto, 500, 14 * self.k)[0] / self.k
        self._subindo(texto, (self.larga - largo) / 2, 500, 14, fita.TEXTO, t)
