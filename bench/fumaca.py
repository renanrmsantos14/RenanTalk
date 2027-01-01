"""Teste de fumaça: pede a barra, espera `pronto`, esconde, pede de novo e confere o código de saída."""
import queue, subprocess, sys, threading, time

p = subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
linhas = queue.Queue()
threading.Thread(target=lambda: [linhas.put(l.decode().strip()) for l in p.stdout], daemon=True).start()


def mandar(texto):
    p.stdin.write((texto + "\n").encode())
    p.stdin.flush()


try:
    for _ in range(2):
        mandar("estado\trec\t0\t0\tazul\tmedia\tembaixo\tMicrofone (Realtek High Definition)\t")
        linha = linhas.get(timeout=20)
        assert linha == "pronto", linha
        for i in range(60):
            mandar(f"volume\t{(i % 10) / 10}")
            time.sleep(0.03)
        mandar("some")
        time.sleep(0.5)
    p.stdin.close()
    medida = linhas.get(timeout=20)
    print(medida)
    assert medida.startswith("medida: "), medida
    assert p.wait(timeout=20) == 0, p.returncode
finally:
    if p.poll() is None:
        p.kill()
    print("código de saída:", p.wait())
