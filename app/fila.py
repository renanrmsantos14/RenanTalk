"""Ordem dos ditados: cada um pega uma vez ao soltar o atalho e só mexe no campo (colar, Enter, trocar) na sua vez.

Dois ditados seguidos são transcritos em paralelo; sem a vez, o segundo podia colar antes do primeiro.
"""
import threading


class Fila:
    def __init__(self) -> None:
        self._vezes: list[object] = []
        self._mudou = threading.Condition()

    def entrar(self) -> object:
        vez = object()
        with self._mudou:
            self._vezes.append(vez)
        return vez

    def esperar(self, vez: object, limite: float) -> bool:
        """Espera os ditados anteriores terminarem; False se passar do limite (s)."""
        with self._mudou:
            return self._mudou.wait_for(lambda: vez not in self._vezes or self._vezes[0] is vez, limite)

    def sair(self, vez: object) -> None:
        """Terminou, com ou sem texto colado. Sair duas vezes não faz mal."""
        with self._mudou:
            if vez in self._vezes:
                self._vezes.remove(vez)
                self._mudou.notify_all()

    def __len__(self) -> int:
        """Ditados soltos que ainda não terminaram."""
        with self._mudou:
            return len(self._vezes)
