"""Peças do RenanTalk específicas do Windows: atalho, colar, bipe, instância única, luz e bandeja."""
import concurrent.futures
import contextlib
import ctypes
import os
import threading
import time
import winsound

import keyboard

import ajustes
from comum import DESCER_S, SUBIR_S, TERMINAIS, log, rampa
from bandeja import Bandeja  # noqa: F401  (reexportado para o ditado)
from foco import campo_de_texto, preparar as preparar_foco  # noqa: F401
from luz import Luz  # noqa: F401

_mutex = None
_com = threading.local()


def com_na_thread() -> None:
    """Inicializa o COM nesta thread, uma vez. A WASAPI do PortAudio só liga em thread com COM (o PortAudio inicia o
    COM só na thread principal): sem ele o start falha com 'Unanticipated host error' e o áudio cai na MME, lenta.
    Chamar nas threads que abrem ou ligam áudio; elas vivem o app todo, então não há CoUninitialize."""
    if not getattr(_com, "ok", False):
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # MTA; já iniciado (S_FALSE ou outro modelo) serve igual
        _com.ok = True


def _abrir_saida(callback):
    """Saída mono para os bipes: WASAPI com latência baixa (~10-20 ms); se não abrir, a saída padrão (MME, ~90 ms)."""
    import sounddevice as sd

    com_na_thread()
    kw = dict(samplerate=ajustes.FREQ_BIPE_TAXA, channels=1, dtype="float32", latency="low", callback=callback)
    api = next((i for i, a in enumerate(sd.query_hostapis()) if a["name"] == "Windows WASAPI"), None)
    padrao = sd.query_hostapis(api)["default_output_device"] if api is not None else -1
    fluxo = None
    try:
        if padrao < 0:
            raise RuntimeError("sem saída padrão na WASAPI")
        fluxo = sd.OutputStream(device=padrao, extra_settings=sd.WasapiSettings(auto_convert=True), **kw)
        fluxo.start()  # o start também pode falhar: conta como não abrir
        return fluxo
    except Exception as e:  # noqa: BLE001
        log(f"saída do bipe pela WASAPI não abriu ({e!r}), usando a padrão")
        if fluxo is not None:
            with contextlib.suppress(Exception):
                fluxo.close()
    fluxo = sd.OutputStream(**kw)
    try:
        fluxo.start()
    except Exception:
        with contextlib.suppress(Exception):
            fluxo.close()  # não deixa um fluxo aberto para trás a cada bipe que falha
        raise
    return fluxo


SAIDA = ajustes.SaidaBipe(_abrir_saida)
_FILA_BIPE = concurrent.futures.ThreadPoolExecutor(max_workers=1)  # uma thread: os bipes saem na ordem pedida


def bipe(freq: int, ms: int) -> None:
    """Tom gerado, no volume dos ajustes, fora da thread do atalho (abrir a saída pode demorar e não pode travá-lo)."""
    aj = ajustes.ler()
    if aj["volume"] <= 0:
        return
    _FILA_BIPE.submit(_tocar, freq, ms, aj["volume"], aj["saida_aberta_min"])


def _tocar(freq: int, ms: int, volume: int, minutos: int) -> None:
    if minutos <= 0:
        SAIDA.fechar()  # o ajuste foi para 0 com a saída aberta: não espera o tempo antigo
    elif SAIDA.tocar(ajustes.onda_bipe(freq, ms, volume), minutos):
        return  # saída aberta sob demanda: do segundo bipe em diante sai em ~100 ms
    try:
        dados = ajustes.wav_bipe(freq, ms, volume)
        winsound.PlaySound(dados, winsound.SND_MEMORY | winsound.SND_NODEFAULT)  # SND_ASYNC não aceita memória
    except Exception:  # noqa: BLE001 - sem saída pelo winsound: tenta o caminho antigo
        ajustes.bipe(freq, ms)


# ---------- colar sem deixar rastro na área de transferência ----------
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_H = ctypes.c_void_p
for _f, _args, _ret in (
    (_u32.OpenClipboard, [_H], ctypes.c_int), (_u32.CloseClipboard, [], ctypes.c_int),
    (_u32.EmptyClipboard, [], ctypes.c_int), (_u32.EnumClipboardFormats, [ctypes.c_uint], ctypes.c_uint),
    (_u32.GetClipboardData, [ctypes.c_uint], _H), (_u32.SetClipboardData, [ctypes.c_uint, _H], _H),
    (_u32.RegisterClipboardFormatW, [ctypes.c_wchar_p], ctypes.c_uint),
    (_k32.GlobalAlloc, [ctypes.c_uint, ctypes.c_size_t], _H), (_k32.GlobalFree, [_H], _H),
    (_k32.GlobalLock, [_H], _H), (_k32.GlobalUnlock, [_H], ctypes.c_int), (_k32.GlobalSize, [_H], ctypes.c_size_t),
):
    _f.argtypes, _f.restype = _args, _ret
CF_UNICODETEXT = 13
# CF_BITMAP, METAFILEPICT, PALETTE, ENHMETAFILE e os de exibição guardam handles GDI, não memória: o Windows
# refaz o CF_BITMAP a partir do CF_DIB, que é copiado
_NAO_MEMORIA = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}
# marcas que tiram o conteúdo do histórico (Win+V) e da sincronização na nuvem
_SEM_HISTORICO = [(_u32.RegisterClipboardFormatW(n), b"\0\0\0\0") for n in (
    "ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")]


def _abrir_area() -> bool:
    for _ in range(50):  # outro app pode estar com ela aberta
        if _u32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def _ler_area() -> list[tuple[int, bytes]]:
    itens, f = [], 0
    while f := _u32.EnumClipboardFormats(f):
        h = _u32.GetClipboardData(f) if f not in _NAO_MEMORIA else None
        p = _k32.GlobalLock(h) if h else None
        if p:
            itens.append((f, ctypes.string_at(p, _k32.GlobalSize(h))))
            _k32.GlobalUnlock(h)
    return itens


def _gravar_area(itens: list[tuple[int, bytes]]) -> None:
    _u32.EmptyClipboard()
    for f, dados in itens:
        h = _k32.GlobalAlloc(0x0002, max(len(dados), 1))  # GMEM_MOVEABLE; o Windows passa a ser o dono
        ctypes.memmove(_k32.GlobalLock(h), dados, len(dados))
        _k32.GlobalUnlock(h)
        if not _u32.SetClipboardData(f, h):
            _k32.GlobalFree(h)


colado_em = 0.0  # time.time() do último Ctrl+V, para a linha de tempos


def colar(texto: str) -> bool:
    """Cola pelo Ctrl+V e devolve a área de transferência como estava, sem o ditado no histórico.
    False se não colou (área de transferência ocupada)."""
    global colado_em
    if not _abrir_area():
        log("colar: área de transferência ocupada por outro app")
        return False
    try:
        anterior = _ler_area()
        _gravar_area([(CF_UNICODETEXT, (texto + "\0").encode("utf-16-le")), *_SEM_HISTORICO])
    finally:
        _u32.CloseClipboard()
    time.sleep(0.05)
    keyboard.send("ctrl+v")
    colado_em = time.time()
    time.sleep(0.3)
    if _abrir_area():
        try:  # devolvido fora do histórico também, senão o item anterior aparece duplicado no Win+V
            _gravar_area([*anterior, *_SEM_HISTORICO] if anterior else [])
        finally:
            _u32.CloseClipboard()
    return True


def copiar(texto: str) -> bool:
    """Deixa o texto na área de transferência, como um Ctrl+C. False se não ficou lá."""
    if not _abrir_area():
        return False
    try:
        _gravar_area([(CF_UNICODETEXT, (texto + "\0").encode("utf-16-le"))])
        return bool(_u32.IsClipboardFormatAvailable(CF_UNICODETEXT))
    finally:
        _u32.CloseClipboard()


def enter() -> None:
    keyboard.send("enter")


_VK_SHIFT, _VK_LEFT = 0x10, 0x25
# Por lado (Shift, Ctrl, Alt, Win): soltar o VK genérico não solta o da direita. 1 = KEYEVENTF_EXTENDEDKEY: é ela que
# escolhe o lado no evento injetado, inclusive no Shift direito
_MODIFICADORES_VK = {0xA0: 0, 0xA1: 1, 0xA2: 0, 0xA3: 1, 0xA4: 0, 0xA5: 1, 0x5B: 1, 0x5C: 1}


def modificador_apertado() -> bool:
    """Ctrl/Alt/Shift/Win apertados no teclado físico (não o estado do hook)."""
    return any(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFICADORES_VK)


def substituir(n: int, texto: str) -> bool:
    """Seleciona os n caracteres à esquerda do cursor (Shift+←) e cola o texto por cima.

    Quem chama espera os modificadores soltarem antes (`modificador_apertado`): Win+Shift+← move a janela de monitor."""
    tecla = ctypes.windll.user32.keybd_event
    tecla(_VK_SHIFT, 0, 0, 0)
    try:
        for _ in range(n):  # KEYEVENTF_EXTENDEDKEY (1): a seta, não o 4 do teclado numérico; 2 = soltar
            tecla(_VK_LEFT, 0, 1, 0)
            tecla(_VK_LEFT, 0, 1 | 2, 0)
    finally:
        tecla(_VK_SHIFT, 0, 2, 0)
    time.sleep(0.05 + n / 1000)  # o app termina as setas antes do Ctrl+V (o colar devolve a área de transferência logo depois)
    return colar(texto)


def app_ativo() -> str:
    """Nome do executável da janela em primeiro plano (ex.: 'code'); vazio se não der para saber."""
    try:
        from ctypes import wintypes

        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        k.OpenProcess.restype = wintypes.HANDLE
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
        h = k.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(len(buf))
            if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return ""
            nome = buf.value.replace("/", "\\").rsplit("\\", 1)[-1]
            return nome[:-4] if nome.lower().endswith(".exe") else nome
        finally:
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return ""


_VK_MASCARA = 0xE8  # tecla sem função


def _mascarar_win() -> None:
    # Toque numa tecla sem função para o Windows não abrir o menu Iniciar ao soltar o Win.
    ctypes.windll.user32.keybd_event(_VK_MASCARA, 0, 0, 0)
    ctypes.windll.user32.keybd_event(_VK_MASCARA, 0, 2, 0)


def _soltar_modificadores() -> None:
    """Solta, para o Windows, os modificadores que a pessoa ainda segura: o Ctrl+V sai sem esperar por ela."""
    u = ctypes.windll.user32
    _mascarar_win()  # Alt ou Win soltos sozinhos abririam o menu do app ou o Iniciar
    for vk, estendida in _MODIFICADORES_VK.items():
        if u.GetAsyncKeyState(vk) & 0x8000:
            u.keybd_event(vk, 0, estendida | 2, 0)


_NOMES = {"ctrl": "ctrl", "left ctrl": "ctrl", "right ctrl": "ctrl", "alt": "alt", "left alt": "alt",
          "right alt": "alt", "alt gr": "alt", "shift": "shift", "left shift": "shift", "right shift": "shift",
          "windows": "win", "left windows": "win", "right windows": "win"}


def rodar(ao_iniciar, ao_parar, ao_outra, esta_gravando, ao_colar=None, ao_digitar=None, esta_travado=None) -> None:
    """Escuta os atalhos de ditar, traduzir, corrigir e colar o último (bloqueia a thread principal). Relidos a cada tecla.

    `ao_iniciar(tipo)` recebe 'iniciar', 'traduzir' ou 'corrigir'; `ao_digitar()` avisa tecla comum fora de atalho;
    `esta_travado()` diz se o ditado está em mãos livres."""
    esta_travado = esta_travado or (lambda: False)
    casador = ajustes.Casador()

    def soltar_modificadores() -> None:
        # um ditado começou na espera: as teclas são dele. `_segurado` cobre o microfone ainda abrindo (gravando só vem depois)
        if esta_gravando() or casador._segurado:
            return
        _soltar_modificadores()
        # o hook não recebe todo evento injetado com o Alt apertado: sem isto o Ctrl do Ctrl+V casaria outro atalho
        casador.apertadas.difference_update(ajustes.MODIFICADORES)

    def evento(ev: keyboard.KeyboardEvent) -> None:
        if ev.scan_code == -_VK_MASCARA:  # o nosso toque de máscara: não é tecla do usuário (cancelaria o ditado)
            return
        bruto = (ev.name or "").lower()
        # Shift+1 chega como "!": a fileira de números (scan 2–11) vira o dígito; o teclado numérico não entra
        if 2 <= (ev.scan_code or 0) <= 11 and not ev.is_keypad:
            bruto = "1234567890"[ev.scan_code - 2]
        nome = _NOMES.get(bruto, bruto)
        descer = ev.event_type == "down"
        a = ajustes.ler()
        ditar, colar, traduzir, corrigir = (ajustes.validar_atalho(a[c]) for c in ajustes.ATALHOS)
        travado = esta_travado()
        if descer and (travado or not esta_gravando()):  # solta teclas "presas" (Win+L, etc. não entregam o key-up)
            for m in list(casador.apertadas):
                if m in ajustes.MODIFICADORES and not keyboard.is_pressed("windows" if m == "win" else m):
                    casador.apertadas.discard(m)
        gravando = esta_gravando()
        segurado = casador._segurado
        r = casador.evento(nome, descer, ditar, gravando, colar, traduzir, corrigir, travado)
        # Mãos livres: o atalho de encerrar arma sem retorno ('parar' só vem ao soltar, tarde para a máscara)
        armou = travado and descer and casador._segurado and casador._segurado != segurado
        if armou or r in ("iniciar", "traduzir", "corrigir", "colar", "parar"):
            # Mascara já ao casar o atalho, com o Win ainda apertado: soltar o Alt um instante antes do Win
            # não abre o Iniciar (antes a máscara só ia depois do parar(), que fecha o microfone, e chegava tarde)
            _mascarar_win()
        if r == "colar" and ao_colar:
            # modificador apertado por último: é ele que o teclado repete e voltaria a descer antes do Ctrl+V; espera soltar tudo
            ajustes.colar_ao_soltar(casador, ao_colar, None if nome in ajustes.MODIFICADORES else soltar_modificadores)
        elif r in ("iniciar", "traduzir", "corrigir"):
            ao_iniciar(r)
        elif r == "parar":
            ao_parar()
        elif r == "outra":
            ao_outra(f"{ev.name!r} scan={ev.scan_code}")  # Ctrl+Win+outra tecla = atalho do Windows
        elif r == "digitou" and ao_digitar and ev.scan_code != 0:
            ao_digitar()

    preparar_foco()
    keyboard.hook(evento)
    keyboard.wait()


# O Windows guarda o volume por app: um app que fechou ainda baixo voltaria baixo. Fica aqui até reaparecer.
_pendentes: dict[str, float] = {}
_EXPIRADA = 2  # AudioSessionState: o app fechou


def _sessoes() -> list:
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()  # a thread da fila de volume não tem COM iniciado
    # 0 = sons do Windows; o nosso = os bipes, no volume dos ajustes
    return [s for s in AudioUtilities.GetAllSessions() if s.ProcessId not in (0, os.getpid())]


def _rampa(itens: list, segundos: float) -> set:
    """Leva cada (sessão, de, para) ao volume `para` aos poucos. Devolve as posições em `itens` que falharam."""
    return rampa(itens, segundos, lambda it, t: it[0].SimpleAudioVolume.SetMasterVolume(
        it[1] + (it[2] - it[1]) * t, None))


def abaixar_outros(fator: float) -> list:
    """Põe cada app com som em `fator` do volume atual, aos poucos. Devolve o que mudou, para restaurar_outros.

    Chamada sempre da mesma thread (a fila de volume do ditado.pyw): as sessões são objetos COM dela."""
    try:
        sessoes = _sessoes()
    except Exception as e:  # noqa: BLE001 - COM levanta tipos variados; o ditado não pode parar por isso
        log(f"abaixar volume: {e!r}")
        return []
    alvos = []
    for s in sessoes:  # uma sessão com erro não impede abaixar as outras
        try:
            atual = s.SimpleAudioVolume.GetMasterVolume()
            antes = _pendentes.get(s.Identifier, atual)
            alvos.append((s, atual, antes * fator, s.Identifier, antes))
        except Exception as e:  # noqa: BLE001
            log(f"abaixar volume: {e!r}")
    falhou = _rampa(alvos, DESCER_S)
    feitos = []
    for i, (_, _, _, ident, antes) in enumerate(alvos):
        if i not in falhou:
            _pendentes.pop(ident, None)
        feitos.append((ident, antes))  # mesmo na falha: pode ter descido parte do caminho, a restauração acerta
    return feitos


def restaurar_outros(feitos: list) -> None:
    """Volta sempre o volume de antes (como no Linux), aos poucos, pelas sessões de agora: o app que fechou e
    abriu de novo tem sessão nova. O que não está aberto fica pendente para o próximo ditado."""
    falta = dict(feitos)
    try:
        sessoes = _sessoes()
    except Exception as e:  # noqa: BLE001
        log(f"restaurar volume: {e!r}")
        sessoes = []
    itens = []
    for s in sessoes:
        try:
            if s.Identifier in falta and s.State != _EXPIRADA:
                itens.append((s, s.SimpleAudioVolume.GetMasterVolume(), falta[s.Identifier], s.Identifier))
        except Exception as e:  # noqa: BLE001
            log(f"restaurar volume: {e!r}")
    falhou = _rampa(itens, SUBIR_S)
    voltaram = {it[3] for i, it in enumerate(itens) if i not in falhou}
    _pendentes.update({k: v for k, v in falta.items() if k not in voltaram})


def instancia_unica() -> bool:
    global _mutex
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _mutex = k32.CreateMutexW(None, False, "RenanTalk")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def liberar_instancia() -> None:
    ctypes.windll.kernel32.CloseHandle(_mutex)  # libera o "já está rodando" para a nova instância
