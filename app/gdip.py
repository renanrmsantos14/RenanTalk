"""O mínimo da GDI+ (já vem no Windows) para a barra do ditado: texto, traço e retângulo com borda suave sobre um bitmap
BGRA pré-multiplicado."""
import ctypes
import os
from ctypes import wintypes as W

g = ctypes.windll.gdiplus
P, F, I = ctypes.c_void_p, ctypes.c_float, ctypes.c_int
PARGB = 0xE200B
FONTES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fontes")
ARQUIVOS = {500: "manrope_medium.ttf", 600: "manrope_semibold.ttf"}


class _Inicio(ctypes.Structure):
    _fields_ = [("versao", W.UINT), ("depurar", P), ("sem_thread", W.BOOL), ("sem_codecs", W.BOOL)]


class RectF(ctypes.Structure):
    _fields_ = [("x", F), ("y", F), ("w", F), ("h", F)]


def _args(nome: str, *tipos) -> None:
    getattr(g, nome).argtypes = tipos


_args("GdiplusStartup", P, P, P)
_args("GdipCreateBitmapFromScan0", I, I, I, I, P, P)
_args("GdipGetImageGraphicsContext", P, P)
_args("GdipDeleteGraphics", P)
_args("GdipDisposeImage", P)
_args("GdipSetSmoothingMode", P, I)
_args("GdipSetPixelOffsetMode", P, I)
_args("GdipSetTextRenderingHint", P, I)
_args("GdipCreateSolidFill", W.DWORD, P)
_args("GdipSetSolidFillColor", P, W.DWORD)
_args("GdipCreatePen1", W.DWORD, F, I, P)
_args("GdipSetPenColor", P, W.DWORD)
_args("GdipSetPenWidth", P, F)
_args("GdipSetPenLineCap197819", P, I, I, I)
_args("GdipDrawLine", P, P, F, F, F, F)
_args("GdipNewPrivateFontCollection", P)
_args("GdipPrivateAddFontFile", P, W.LPCWSTR)
_args("GdipGetFontCollectionFamilyList", P, I, P, P)
_args("GdipCreateFontFamilyFromName", W.LPCWSTR, P, P)
_args("GdipCreateFont", P, F, I, I, P)
_args("GdipStringFormatGetGenericTypographic", P)
_args("GdipCloneStringFormat", P, P)
_args("GdipSetStringFormatFlags", P, I)
_args("GdipMeasureString", P, W.LPCWSTR, I, P, P, P, P, P, P)
_args("GdipDrawString", P, W.LPCWSTR, I, P, P, P, P)


def _conferir(status: int) -> None:
    if status:
        raise OSError(f"GDI+ devolveu {status}")


def _iniciar() -> None:
    ficha = ctypes.c_size_t()
    _conferir(g.GdiplusStartup(ctypes.byref(ficha), ctypes.byref(_Inicio(1, None, False, False)), None))


def _familia(peso: int) -> P:
    """A Manrope do app; sem o arquivo (instalação quebrada), a Segoe UI do Windows."""
    familia, colecao, achadas = P(), P(), I()
    g.GdipNewPrivateFontCollection(ctypes.byref(colecao))
    if g.GdipPrivateAddFontFile(colecao, os.path.join(FONTES, ARQUIVOS[peso])) == 0:
        g.GdipGetFontCollectionFamilyList(colecao, 1, ctypes.byref(familia), ctypes.byref(achadas))
    if not achadas.value:
        _conferir(g.GdipCreateFontFamilyFromName("Segoe UI", None, ctypes.byref(familia)))
    return familia


class Tela:
    """Desenha sobre a memória `bits` (BGRA pré-multiplicado, linha 0 no alto)."""
    _familias: dict = {}
    _fontes: dict = {}

    def __init__(self, bits, w: int, h: int) -> None:
        if not Tela._familias:
            _iniciar()
            Tela._familias = {peso: _familia(peso) for peso in ARQUIVOS}
        self.img, self.g, self.pincel, self.caneta, self.formato = P(), P(), P(), P(), P()
        _conferir(g.GdipCreateBitmapFromScan0(w, h, w * 4, PARGB, bits, ctypes.byref(self.img)))
        _conferir(g.GdipGetImageGraphicsContext(self.img, ctypes.byref(self.g)))
        g.GdipSetSmoothingMode(self.g, 4)
        g.GdipSetPixelOffsetMode(self.g, 4)
        g.GdipSetTextRenderingHint(self.g, 4)  # suave sem ClearType, que não funciona sobre transparência
        g.GdipCreateSolidFill(0, ctypes.byref(self.pincel))
        g.GdipCreatePen1(0, 1, 2, ctypes.byref(self.caneta))
        g.GdipSetPenLineCap197819(self.caneta, 2, 2, 0)  # pontas redondas
        generico = P()
        g.GdipStringFormatGetGenericTypographic(ctypes.byref(generico))
        g.GdipCloneStringFormat(generico, ctypes.byref(self.formato))
        g.GdipSetStringFormatFlags(self.formato, 0x800 | 0x1000 | 0x4000)  # conta espaço no fim, sem quebra nem corte
        self._medidas: dict = {}

    def fechar(self) -> None:
        g.GdipDeleteGraphics(self.g)
        g.GdipDisposeImage(self.img)
        g.GdipDeleteBrush(self.pincel)
        g.GdipDeletePen(self.caneta)
        g.GdipDeleteStringFormat(self.formato)

    def terminar(self) -> None:
        """Garante na memória tudo o que foi desenhado."""
        g.GdipFlush(self.g, 1)

    def _fonte(self, peso: int, px: float) -> P:
        chave = (peso, round(px, 2))
        if chave not in Tela._fontes:
            fonte = P()
            _conferir(g.GdipCreateFont(Tela._familias[peso], px, 0, 2, ctypes.byref(fonte)))
            Tela._fontes[chave] = fonte
        return Tela._fontes[chave]

    @staticmethod
    def _cor(rgb: int, alfa: float) -> int:
        return round(255 * min(max(alfa, 0.0), 1.0)) << 24 | rgb

    def medir(self, texto: str, peso: int, px: float) -> tuple[float, float]:
        chave = (texto, peso, px)
        if chave not in self._medidas:
            r = RectF()
            g.GdipMeasureString(self.g, texto, -1, self._fonte(peso, px), ctypes.byref(RectF(0, 0, 9999, 999)), self.formato,
                                ctypes.byref(r), None, None)
            self._medidas[chave] = (r.w, r.h)
        return self._medidas[chave]

    def caber(self, texto: str, peso: int, px: float, largura: float) -> str:
        """O texto inteiro, ou cortado com reticências."""
        if self.medir(texto, peso, px)[0] <= largura:
            return texto
        while texto and self.medir(texto.rstrip() + "…", peso, px)[0] > largura:
            texto = texto[:-1]
        return texto.rstrip() + "…"

    def texto(self, texto: str, x: float, meio: float, peso: int, px: float, rgb: int, alfa: float = 1.0) -> None:
        """`x` é a esquerda e `meio` o centro da linha."""
        _, h = self.medir(texto, peso, px)
        g.GdipSetSolidFillColor(self.pincel, self._cor(rgb, alfa))
        g.GdipDrawString(self.g, texto, -1, self._fonte(peso, px), ctypes.byref(RectF(x, meio - h / 2, 9999, h + 4)), self.formato,
                         self.pincel)

    def linha(self, x1: float, y1: float, x2: float, y2: float, grossura: float, rgb: int, alfa: float = 1.0) -> None:
        g.GdipSetPenColor(self.caneta, self._cor(rgb, alfa))
        g.GdipSetPenWidth(self.caneta, grossura)
        g.GdipDrawLine(self.g, self.caneta, x1, y1, x2, y2)
