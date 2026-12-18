"""Trata a voz do microfone do celular antes do VB-CABLE: tira o ruído de fundo, realça a fala e nivela o volume.

O Android entrega a fonte VOICE_RECOGNITION crua (sem ganho nem redução de ruído): fala a um palmo do celular chega
muito baixa. Tudo em blocos de 10 ms, com 10 ms de atraso. Importa numpy: só carregar com o receptor ligado.
"""
import collections

import numpy as np

TAXA = 48000
BLOCO = 480  # 10 ms
JANELA = 2 * BLOCO  # 20 ms, metade sobreposta

ALVO_RMS = 10 ** (-20 / 20)  # volume da fala na saída
TETO = 0.89  # -1 dBFS: nenhuma amostra passa disso
GANHO_MIN, GANHO_MAX, GANHO_INICIAL = -18.0, 32.0, 12.0  # dB
SOBE, DESCE = 0.12, 0.60  # dB por bloco com fala (12 e 60 dB/s): quem chega perto do celular não fica estourado
RUIDO_MIN = 10 ** (-12 / 20)  # o ruído cai no máximo 12 dB: mais que isso deixa a voz metálica
FALA_SNR = 4.0  # energia da faixa da voz sobre o ruído (6 dB) para contar como fala
VAIVEM = 25  # blocos (0,25 s): a fala sobe e desce nesse tempo; ventilador que acabou de ligar sobe no máximo 3 dB
FALA_MIN = 10 ** (-62 / 10)  # abaixo disso é chiado do próprio microfone, nunca fala
TRECHO = 75  # blocos por trecho do mínimo; 4 trechos: o ruído é o mínimo dos últimos ~3 s
VIES = 1.2  # o mínimo fica abaixo da média do ruído


def _db(x: float) -> float:
    return 10 ** (x / 20)


class Voz:
    """Uma por receptor: guarda a estimativa de ruído e o ganho entre os blocos."""

    def __init__(self) -> None:
        f = np.fft.rfftfreq(JANELA, 1 / TAXA)
        self.janela = np.sqrt(np.hanning(JANELA + 1)[:-1]).astype(np.float32)
        # corta o ronco abaixo de 80 Hz e realça 2 a 6 kHz (consoantes) em até 3 dB
        self.tom = np.clip((f - 50) / 50, 0, 1) * 10 ** (np.interp(f, [1000, 2500, 5500, 9000], [0, 3, 3, 0]) / 20)
        self.faixa = (f >= 200) & (f <= 4000)
        self.escala = 1 / (JANELA * BLOCO)  # |X|² com a janela (energia BLOCO) -> potência média
        self.antes = np.zeros(BLOCO, np.float32)
        self.cauda = np.zeros(BLOCO, np.float32)
        self.suave = None  # espectro de potência suavizado
        self.minimos: list = []
        self.atual = None
        self.n = 0
        self.snr_antes = 0.0
        self.energias = collections.deque(maxlen=VAIVEM)  # da faixa da voz
        self.ganho_db = GANHO_INICIAL
        self.ganho = _db(GANHO_INICIAL)  # o que saiu no fim do bloco anterior
        self.potencia_fala = 0.0
        self.ultimo = np.zeros(BLOCO, np.float32)
        self.perdidos = 0

    def processar(self, pcm: bytes) -> bytes:
        """Um bloco PCM s16le de 10 ms -> o bloco tratado (o do bloco anterior: 10 ms de atraso)."""
        x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
        real = x
        if self.perdidos:  # volta da emenda para a voz sem degrau
            peso = np.minimum(np.arange(BLOCO, dtype=np.float32) / (BLOCO // 2), 1)
            x = self._repetido() * (1 - peso) + x * peso
        self.ultimo, self.perdidos = real, 0
        return self._bloco(x)

    def perdido(self) -> bytes:
        """No lugar de um pacote que não chegou: repete o último, cada vez mais baixo, em vez de um estalo."""
        x = self._repetido()
        self.perdidos += 1
        return self._bloco(x)

    def _repetido(self):
        """O último bloco em vaivém (de trás para a frente, depois direto): começa onde o anterior acabou."""
        x = self.ultimo if self.perdidos % 2 else self.ultimo[::-1]
        return x * np.linspace(0.6 ** self.perdidos, 0.6 ** (self.perdidos + 1), BLOCO, dtype=np.float32)

    def _bloco(self, x) -> bytes:
        espectro = np.fft.rfft(np.concatenate((self.antes, x)) * self.janela)
        self.antes = x
        potencia = espectro.real ** 2 + espectro.imag ** 2
        ruido = self._ruido(potencia)
        # Wiener com SNR "a priori" (Ephraim-Malah): acompanha a fala sem o ruído "musical"
        snr = potencia / ruido
        priori = 0.9 * self.snr_antes + 0.1 * np.maximum(snr - 1, 0)
        filtro = np.maximum(priori / (1 + priori), RUIDO_MIN)
        self.snr_antes = filtro ** 2 * snr
        limpo = espectro * filtro * self.tom
        y = np.fft.irfft(limpo, JANELA).astype(np.float32) * self.janela
        saida, self.cauda = self.cauda + y[:BLOCO], y[BLOCO:]
        energia = float(potencia[self.faixa].sum())
        self.energias.append(energia)
        if energia > FALA_SNR * float(ruido[self.faixa].sum()) and 2 * energia * self.escala > FALA_MIN:
            # som contínuo pode ser ventilador: baixa o volume se estiver alto, mas não sobe
            self._nivelar(2 * float((limpo.real ** 2 + limpo.imag ** 2).sum()) * self.escala,
                          sobe=energia > FALA_SNR * min(self.energias))
        return self._volume(saida)

    def _ruido(self, potencia):
        """Ruído por frequência: o mínimo recente do espectro suavizado (a fala sempre tem pausas)."""
        if self.suave is None or not self.suave.any():
            self.suave = potencia.copy()
            self.atual = self.suave.copy()
        self.suave = 0.85 * self.suave + 0.15 * potencia
        self.atual = np.minimum(self.atual, self.suave)
        self.n += 1
        if self.n % TRECHO == 0:
            self.minimos = [*self.minimos[-2:], self.atual]
            self.atual = self.suave.copy()
        return VIES * np.minimum.reduce([*self.minimos, self.atual]) + 1e-9

    def _nivelar(self, potencia: float, sobe: bool) -> None:
        """Leva a fala ao volume-alvo; só roda com fala, então a pausa não sobe o ruído."""
        self.potencia_fala = potencia if not self.potencia_fala else 0.95 * self.potencia_fala + 0.05 * potencia
        alvo = 20 * np.log10(ALVO_RMS / max(self.potencia_fala ** 0.5, 1e-6))
        passo = float(np.clip(alvo - self.ganho_db, -DESCE, SOBE if sobe else 0))
        self.ganho_db = float(np.clip(self.ganho_db + passo, GANHO_MIN, GANHO_MAX))

    def _volume(self, y) -> bytes:
        """Aplica o ganho sem degrau e segura o pico no teto."""
        pico = float(np.abs(y).max())
        # recupera devagar (~50 ms) depois de um pico, para o volume não tremer
        ganho = min(_db(self.ganho_db), self.ganho * 1.2, TETO / max(pico, 1e-6))
        rampa = np.full(BLOCO, ganho, np.float32)
        rampa[:96] = np.linspace(self.ganho, ganho, 96, dtype=np.float32)  # 2 ms
        self.ganho = ganho
        return (np.clip(y * rampa, -TETO, TETO) * 32767).astype("<i2").tobytes()
