"""Barra do ditado no Windows: as barras da voz, o tempo, o envio, "Colado", "Nenhum campo de texto", "Não ouvi sua voz" e os erros.

Quem desenha é o renantalk-barra.exe (Rust, pasta barra/), num processo próprio: a animação não para quando o Python está
ocupado. Aqui fica só a conversa com ele, uma linha por pedido (formato em barra/src/pedido.rs). Sem o programa, ou com ele
quebrado, o ditado segue normal, só que sem a barra.
"""
import os
import queue
import subprocess
import threading

import ajustes
from comum import log

APP = os.path.dirname(os.path.abspath(__file__))
LUGARES = (os.path.join(APP, "renantalk-barra.exe"),
           os.path.join(os.path.dirname(APP), "barra", "target", "release", "renantalk-barra.exe"))  # rodando do repositório


class Luz:
    def __init__(self) -> None:
        self.ao_reanalisar = lambda: None  # o ditado troca pela reanálise do último áudio
        self.ao_copiar = lambda: None  # e pela cópia do ditado que não tinha campo
        self.pedidos: queue.SimpleQueue = queue.SimpleQueue()
        self.processo: subprocess.Popen | None = None
        self.faltando = False
        self.gravando = False  # só a gravação usa o volume
        threading.Thread(target=self._enviar, daemon=True).start()

    # API usada pelo ditado; nada aqui espera o outro processo (audio roda na thread do microfone)
    def definir(self, estado: str, ingles: bool = False, texto: str = "", microfone: str = "", botao: bool = False) -> None:
        """rec, proc, colado, copiar (sem campo de texto), nada (não ouviu voz), erro ou done (some sem dizer nada)."""
        cfg = ajustes.ler()["luz"]
        ligada = cfg["ligada"] and estado != "done"
        self.gravando = ligada and estado == "rec"
        if not ligada:  # desligada: o bipe e o resto do ditado seguem normais
            self.pedidos.put(("some",))
            return
        self.pedidos.put(("estado", estado, int(ingles), int(botao), cfg["cor"], cfg["espessura"], cfg["posicao"],
                          ajustes.nome_curto(microfone), texto))

    def audio(self, v: float) -> None:
        if self.gravando:
            self.pedidos.put(("volume", f"{v:.3f}"))

    def oferece_copia(self) -> bool:
        """A barra vai aparecer, com o botão Copiar? Sem ela o ditado cola mesmo sem campo."""
        return ajustes.ler()["luz"]["ligada"] and not self.faltando

    def avisa_silencio(self) -> bool:
        """A gravação está na barra, que pode dizer "Não ouço sua voz"?"""
        return self.gravando

    def ouviu_voz(self, ouviu: bool) -> None:
        """Durante a gravação: há fala no que já foi gravado?"""
        if self.gravando:
            self.pedidos.put(("voz", int(ouviu)))

    # interno
    def _enviar(self) -> None:
        if ajustes.ler()["luz"]["ligada"]:
            self._abrir()  # já aberta, a barra aparece na hora no primeiro ditado
        while True:
            pedido = self.pedidos.get()
            linha = "\t".join(" ".join(str(c).split()) for c in pedido) + "\n"
            if not self._escrever(linha) and pedido[0] == "estado" and self._abrir():  # caiu: volta no próximo aviso
                self._escrever(linha)

    def _escrever(self, linha: str) -> bool:
        if self.processo is None:
            return False
        try:
            self.processo.stdin.write(linha.encode("utf-8"))
            self.processo.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def _abrir(self) -> bool:
        exe = next((e for e in LUGARES if os.path.exists(e)), None)
        try:
            if exe is None:
                raise FileNotFoundError("renantalk-barra.exe não encontrado")
            self.processo = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.processo = None
            if not self.faltando:
                log(f"barra: não abriu ({e})")
            self.faltando = True
            return False
        self.faltando = False
        threading.Thread(target=self._ouvir, args=(self.processo,), daemon=True).start()
        return True

    def _ouvir(self, processo) -> None:
        for linha in processo.stdout:
            linha = linha.decode("utf-8", "replace").strip()
            if linha == "reanalisar":
                self.ao_reanalisar()
            elif linha == "copiar":
                self.ao_copiar()
            elif linha:  # erro do programa; ele nunca escreve o texto ditado
                log(f"barra: {linha[:300]}")
        log(f"barra: fechou ({processo.wait()})")
