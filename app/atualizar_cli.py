"""Procura atualização agora (chamado pela janela de configurações em Rust).

Uso: python atualizar_cli.py <pid_do_ditado>
Imprime {"situacao": ..., "detalhe": ...} em JSON. Se atualizou, encerra o ditado em execução
e abre a versão nova.
"""
import json
import os
import subprocess
import sys
import time

APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)

import atualizador  # noqa: E402
from comum import ARQ_LOG, ARQ_PID  # noqa: E402


def pid_do_ditado() -> int:
    """PID do ditado em execução, lido de ARQ_PID; 0 se o processo já não é o ditado (PID reaproveitado)."""
    try:
        with open(ARQ_PID, encoding="utf-8") as f:
            pid = int(f.read().strip())
        gravado = os.path.getmtime(ARQ_PID)
    except (OSError, ValueError):
        return 0
    if pid <= 0:
        return 0
    if sys.platform != "win32":
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            return 0
        return pid if any(os.path.basename(a) == b"ditado.pyw" for a in args[1:]) else 0
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return 0
    try:
        buf, tam = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(tam))
        if not ok or os.path.basename(buf.value).lower() not in ("pythonw.exe", "python.exe"):
            return 0
        # o arquivo fica para trás quando o ditado fecha: um Python que nasceu depois de gravado reaproveitou o PID
        criado, x1, x2, x3 = (wintypes.FILETIME() for _ in range(4))
        if not k32.GetProcessTimes(h, ctypes.byref(criado), ctypes.byref(x1), ctypes.byref(x2), ctypes.byref(x3)):
            return 0
        inicio = ((criado.dwHighDateTime << 32) | criado.dwLowDateTime) / 1e7 - 11644473600
        return pid if inicio <= gravado + 1 else 0
    finally:
        k32.CloseHandle(h)


def pedir_para_fechar(pid: int, atende_s: float = 5, limite_s: float = 900) -> bool:
    """Pede ao ditado para fechar e espera: ele termina antes o ditado em andamento. Versão antiga, que não conhece o
    pedido, ou ditado travado: False, e quem chama encerra à força."""
    try:
        with open(atualizador.PEDIDO, "w", encoding="utf-8") as f:
            f.write(str(pid))
    except OSError:
        return False
    comecou = time.monotonic()
    while os.path.exists(atualizador.PEDIDO):  # o ditado apaga o pedido ao atender
        if time.monotonic() - comecou > atende_s:
            try:
                os.remove(atualizador.PEDIDO)
            except OSError:
                pass
            return False
        time.sleep(0.2)
    while pid_do_ditado() == pid:
        if time.monotonic() - comecou > limite_s:
            return False
        time.sleep(0.2)
    return True


# A janela aberta sozinha (atalho, barra de tarefas) passa 0: sem o PID o ditado antigo seguia vivo,
# o novo batia na trava de instância e fechava, e a atualização nunca completava.
pid = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
pid = pid or pid_do_ditado()
situacao, detalhe = atualizador.verificar_e_aplicar(popup=True)
with open(ARQ_LOG, "a", encoding="utf-8") as f:
    f.write(time.strftime("%d/%m/%Y %H:%M:%S ") + f"atualização: {situacao} {detalhe} (manual)\n")
print(json.dumps({"situacao": situacao, "detalhe": detalhe}), flush=True)  # só ASCII: o pipe do Windows não é UTF-8

if situacao == "atualizado":
    if pid:
        if not pedir_para_fechar(pid):
            try:
                os.kill(pid, 9)  # encerra o ditado antigo; a trava de instância é liberada junto
            except OSError:
                pass
        time.sleep(0.5)
    python = sys.executable
    if sys.platform == "win32":
        python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")  # sem janela de console
    # sem herdar a saída de quem chamou: senão um "| tail" no terminal fica preso até o app fechar
    # --janela: quem chamou foi a janela, que se fecha; o ditado novo a reabre já na versão nova
    subprocess.Popen([python, os.path.join(APP, "ditado.pyw"), "--atualizado", "--janela"], cwd=APP, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=sys.platform != "win32")
