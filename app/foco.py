"""Há um campo de texto com o foco? (Windows, pela UI Automation, a mesma interface dos leitores de tela.)

Três respostas: True (há), False (certeza de que não há) e None (não deu para saber: terminal, app sem acessibilidade, app
travado). Só o False muda o ditado, que deixa de colar e oferece Copiar; na dúvida ele cola. Lê só o tipo do elemento,
nunca o nome nem o conteúdo.
"""
import concurrent.futures
import ctypes
import time
from ctypes import wintypes

from comum import log

LIMITE_S = 0.8  # a leitura inteira; app travado não segura o ditado
LEITURAS = 6  # o Chrome e o Electron só ligam a acessibilidade na primeira pergunta e respondem errado até lá
ENTRE_S = 0.08
AREA_DE_TRABALHO = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
NAVEGADOR = {"Chrome", "Gecko"}  # FrameworkId do conteúdo web, inclusive o do Electron

# UIA_*ControlTypeId
EDITAVEL = {50004}  # Edit
BOTAO, MARCAR, LINK, IMAGEM, ITEM_LISTA, LISTA = 50000, 50002, 50005, 50006, 50007, 50008
MENU, BARRA_MENU, ITEM_MENU, OPCAO, ABAS, ABA = 50009, 50010, 50011, 50013, 50018, 50019
FERRAMENTAS, ARVORE, ITEM_ARVORE, GRUPO, DOCUMENTO = 50021, 50023, 50024, 50026, 50030
NUNCA = {BOTAO, MARCAR, LINK, IMAGEM, ITEM_LISTA, LISTA, MENU, BARRA_MENU, ITEM_MENU, OPCAO, ABAS, ABA, FERRAMENTAS,
         ARVORE, ITEM_ARVORE}
VALOR, EDICAO = 10002, 10032  # UIA_ValuePatternId, UIA_TextEditPatternId

_fila = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="foco")
_uia = None  # (IUIAutomation, módulo de tipos), da thread da fila
_acordados: set[int] = set()  # processos de navegador que já tiveram o tempo de ligar a acessibilidade
_pedido: concurrent.futures.Future | None = None


class _Gui(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                *((n, wintypes.HWND) for n in ("ativa", "foco", "captura", "menu", "move", "cursor")),
                ("rc", wintypes.RECT)]


def classificar(tipo: int, origem: str, so_leitura: bool | None, edita: bool) -> bool | None:
    """O elemento com foco recebe texto? `so_leitura` é None sem o ValuePattern; `edita` é ter o TextEditPattern."""
    if tipo in EDITAVEL:
        return so_leitura is not True
    if tipo in NUNCA:  # antes do valor: o item do Explorador tem valor (o nome do arquivo) e não recebe texto colado
        return edita
    if tipo == DOCUMENTO and origem in NAVEGADOR and so_leitura:  # a página: o Chrome diz que toda ela tem TextEdit
        return False
    if edita or so_leitura is False:  # editor de página, célula de planilha, combo que aceita digitação
        return True
    if tipo in (DOCUMENTO, GRUPO) and origem in NAVEGADOR:  # clicou fora do campo: o foco fica na página
        return False
    return None


def preparar() -> None:
    """Carrega a UI Automation antes do primeiro ditado: a primeira carga gera os tipos e pode passar do limite."""
    _fila.submit(_abrir)


def campo_de_texto() -> bool | None:
    global _pedido
    if _pedido and not _pedido.done():  # presa num app travado: não atrasa a colagem nos outros
        return None
    _pedido = _fila.submit(_ler)
    try:
        return _pedido.result(timeout=LIMITE_S)
    except concurrent.futures.TimeoutError:
        log("foco: o app em uso não respondeu a tempo")
    except Exception as e:  # noqa: BLE001 - COM levanta tipos variados; na dúvida o ditado cola
        log(f"foco: não deu para ler ({type(e).__name__})")
    return None


def _ler() -> bool | None:
    """O "sim" vale na hora e o "não" só repetido. Na primeira vez de cada navegador o "não" tem de durar todas as leituras."""
    lido = None
    for n in range(LEITURAS):
        if n:
            time.sleep(ENTRE_S)
        antes = lido
        lido, navegador = _uma_leitura()
        if lido:
            return True
        if navegador and navegador not in _acordados:
            continue
        if lido is None or antes is False:  # terminal, Word: ler de novo só atrasaria a colagem
            return lido
    if navegador:
        _acordados.add(navegador)
    return False if lido is False and antes is False else None


def _uma_leitura() -> tuple[bool | None, int]:
    """(há campo?, processo do navegador ou do app Electron com o foco; 0 nos outros apps)"""
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    janela = u.GetForegroundWindow()
    if not janela:
        return None, 0
    gui = _Gui(cbSize=ctypes.sizeof(_Gui))
    fio = u.GetWindowThreadProcessId(wintypes.HWND(janela), None)
    if u.GetGUIThreadInfo(fio, ctypes.byref(gui)) and gui.cursor:
        return True, 0  # cursor de texto piscando: vale até para app sem acessibilidade
    classe = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(wintypes.HWND(janela), classe, 64)
    uia, tipos = _abrir()
    e = uia.GetFocusedElement()
    valor = e.GetCurrentPattern(VALOR)
    so_leitura = bool(valor.QueryInterface(tipos.IUIAutomationValuePattern).CurrentIsReadOnly) if valor else None
    origem = e.CurrentFrameworkId or ""
    resposta = classificar(e.CurrentControlType, origem, so_leitura, bool(e.GetCurrentPattern(EDICAO)))
    if resposta is None and classe.value in AREA_DE_TRABALHO:
        return False, 0
    return resposta, e.CurrentProcessId if origem in NAVEGADOR else 0


def _abrir():
    global _uia
    if _uia is None:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as tipos

        _uia = (comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=tipos.IUIAutomation), tipos)
    return _uia
