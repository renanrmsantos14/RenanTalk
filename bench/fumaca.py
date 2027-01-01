"""Teste de fumaça no CI: abre a barra, manda pedidos, confere `pronto`, estilos da janela, foco, `medida` e saída 0."""
import ctypes
import queue
import subprocess
import sys
import threading
import time
from ctypes import wintypes

import psutil
from PIL import ImageGrab

ESTADO = "estado\trec\t0\t0\tazul\tmedia\tembaixo\tRealtek\t\n"
EXIGIDOS = {"NOACTIVATE": 0x08000000, "TRANSPARENT": 0x20, "TOOLWINDOW": 0x80}
u = ctypes.windll.user32


def janelas(pid):
    achadas = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def ver(h, _):
        dono = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(dono))
        if dono.value == pid and u.IsWindowVisible(h):
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            achadas.append((u.GetWindowLongW(h, -20) & 0xFFFFFFFF, (r.left, r.top, r.right, r.bottom)))
        return True

    u.EnumWindows(ver, 0)
    return [j for j in achadas if j[1][2] - j[1][0] > 300]


def falar(p, segundos):
    fim = time.time() + segundos
    i = 0
    while time.time() < fim:
        p.stdin.write(f"volume\t{(i % 7) / 10 + 0.05:.2f}\n".encode())
        p.stdin.flush()
        i += 1
        time.sleep(0.05)


def cpu(raiz):
    total = 0.0
    for x in [raiz, *raiz.children(recursive=True)]:
        t = x.cpu_times()
        total += t.user + t.system
    return total


def main(exe, foto):
    p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    saida = queue.Queue()
    threading.Thread(target=lambda: [saida.put(x.decode("utf-8").strip()) for x in p.stdout], daemon=True).start()
    erros = []
    try:
        def pedir_estado(prazo):
            inicio = time.time()
            p.stdin.write(ESTADO.encode())
            p.stdin.flush()
            linha = saida.get(timeout=prazo)
            assert linha == "pronto", linha
            print(f"pronto em {(time.time() - inicio) * 1000:.0f} ms")

        pedir_estado(60)
        falar(p, 2.5)
        achadas = janelas(p.pid)
        print("janelas visíveis:", [(hex(e), r) for e, r in achadas])
        if not achadas:
            erros.append("nenhuma janela visível")
        for estilo, _ in achadas:
            erros += [f"sem WS_EX_{n}" for n, b in EXIGIDOS.items() if not estilo & b]
        dono = wintypes.DWORD()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(dono))
        if dono.value == p.pid:
            erros.append("a barra pegou o foco")
        img = ImageGrab.grab(include_layered_windows=True)
        if achadas:
            e, d, f, g = achadas[0][1]
            img.crop((max(e - 20, 0), max(d - 20, 0), min(f + 20, img.width), min(g + 20, img.height))).save(foto)
        p.stdin.write(b"some\n")
        p.stdin.flush()
        time.sleep(1.5)
        if janelas(p.pid):
            erros.append("não escondeu")
        raiz = psutil.Process(p.pid)
        antes = cpu(raiz)
        time.sleep(3)
        print(f"CPU escondida: {(cpu(raiz) - antes) / 3 * 100:.1f}% de um núcleo (runner, com os processos filhos)")
        pedir_estado(15)
        falar(p, 1)
        p.stdin.close()
        linha = saida.get(timeout=20)
        print(linha)
        assert linha.startswith("medida: ") and not linha.startswith("medida: ?"), linha
        codigo = p.wait(timeout=20)
        assert codigo == 0, f"saiu com {codigo}"
    finally:
        if p.poll() is None:
            p.kill()
    assert not erros, erros
    print("OK")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
