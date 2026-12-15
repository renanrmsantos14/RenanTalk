"""Ditado longo em pedaços: enquanto a pessoa ainda fala, cada trecho pronto já vai para o Whisper. Ao soltar o atalho
só falta transcrever o fim, então a espera não cresce com o tamanho do ditado.

Só corta depois de 20 s de gravação, num silêncio (pausa do VAD) que esteja pelo menos 10 s depois do último corte.
Cada pedaço leva como contexto o fim do texto do pedaço anterior, quando ele já voltou, para o Whisper emendar bem.
"""
import concurrent.futures
import threading

import audio

TAXA = audio.TAXA
INICIO_S = 20  # ditado mais curto que isso vai inteiro, como antes
PEDACO_MIN_S = 10  # a Groq cobra no mínimo 10 s por chamada: pedaço menor custa o mesmo e perde contexto
CONTEXTO = 200  # caracteres do fim do pedaço anterior passados como prompt


class Fatiador:
    def __init__(self, transcrever, executor: concurrent.futures.Executor):
        """`transcrever(pcm, contexto, info) -> str`, rodado no executor; `info` recebe formato, bytes e offline."""
        self._transcrever = transcrever
        self._executor = executor
        self._corte = 0  # em amostras, desde o início da gravação
        self._pedidos: list[concurrent.futures.Future] = []
        self._trava = threading.Lock()  # verificar() roda numa thread própria; concluir() na de quem soltou
        self._fechado = False

    @property
    def pedacos(self) -> int:
        return len(self._pedidos)

    def _contexto(self) -> str:
        if self._pedidos and self._pedidos[-1].done() and not self._pedidos[-1].exception():
            return self._pedidos[-1].result()[0][-CONTEXTO:]
        return ""

    def _enviar(self, pcm: bytes, trechos=None) -> None:
        if trechos is None:
            trechos = audio.trechos_de_fala(pcm)
        if not audio.tem_voz(pcm, trechos):
            return  # pedaço só de silêncio: o Whisper inventaria texto
        self._pedidos.append(self._executor.submit(self._um, audio.aparar(pcm, trechos), self._contexto()))

    def _um(self, pcm: bytes, contexto: str) -> tuple[str, dict]:
        info: dict = {}
        return self._transcrever(pcm, contexto, info), info

    def verificar(self, pcm: bytes) -> None:
        """Chamado de tempos em tempos com tudo o que já foi gravado: corta e envia se achou uma pausa boa."""
        if len(pcm) // 2 < INICIO_S * TAXA:
            return
        with self._trava:
            resto = self.resto(pcm)
            if self._fechado or len(resto) // 2 < PEDACO_MIN_S * TAXA:
                return
            if (meio := audio.pausa(resto, PEDACO_MIN_S * TAXA)) is None:
                return
            self._enviar(resto[:2 * meio])
            self._corte += meio

    def resto(self, pcm: bytes) -> bytes:
        """O que ainda não foi enviado."""
        return pcm[2 * self._corte:]

    def fechar(self) -> None:
        """Soltou o atalho: verificar() não corta mais (o corte em andamento termina antes)."""
        with self._trava:
            self._fechado = True

    def cancelar(self) -> None:
        """Ditado cancelado: fecha e desiste dos pedaços que ainda não começaram (os em envio terminam e são ignorados)."""
        self.fechar()
        for p in self._pedidos:
            p.cancel()

    def concluir(self, pcm: bytes, trechos=None, info: dict | None = None) -> str:
        """Depois de fechar(): transcreve o resto (com os trechos do VAD, se já calculados) e junta tudo em ordem.
        Levanta se um pedaço falhou (o ditado inteiro vira erro, como seria sem pedaços). `info` recebe a soma."""
        self._enviar(self.resto(pcm), trechos)
        resultados = [f.result() for f in self._pedidos]
        if info is not None:
            for _, i in resultados:
                info.update(formato=i.get("formato"), bytes=info.get("bytes", 0) + i.get("bytes", 0))
                info["offline"] = info.get("offline") or i.get("offline", False)
            if len(resultados) > 1:
                info["pedacos"] = len(resultados)
        return " ".join(t for t, _ in resultados if t)
