"""Áudio do ditado: detectar fala (Silero VAD), aparar silêncio, achar pausas, codificar em FLAC e transcrever offline
(TinyASR). Tudo opcional: sem sherpa-onnx, sem soundfile ou sem os modelos, cai no comportamento antigo (pico, WAV,
só Groq). O áudio é sempre PCM 16 kHz mono int16 em bytes.
"""
import io
import os
import shutil
import tarfile
import threading
import urllib.request
import wave

import numpy as np

from comum import PASTA, log

TAXA = 16000
SILENCIO = 800  # pico abaixo disso (de 32767) é silêncio, quando não há VAD
MODELOS = os.path.join(PASTA, "modelos")
ARQ_VAD = os.path.join(MODELOS, "silero_vad.onnx")
URL_VAD = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"
NOME_LOCAL = "sherpa-onnx-tiny-asr-zipformer-pt-int8"
PASTA_LOCAL = os.path.join(MODELOS, NOME_LOCAL)
URL_LOCAL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NOME_LOCAL}.tar.bz2"
TAMANHO_LOCAL_MB = 55
PASTA_PARAKEET = os.path.join(MODELOS, "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8")  # o modelo local até a v0.0.61
ARQS_LOCAL = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
MARGEM_INI = int(0.25 * TAXA)  # amostras mantidas antes da primeira fala e depois da última
MARGEM_FIM = int(0.4 * TAXA)
SILENCIO_LONGO = 2 * TAXA  # silêncio entre falas maior que isso é encurtado antes do envio
NIVEL_VAD = 0.25  # volume (0 a 1) a que a fala é levada antes do VAD
GANHO_MAX = 100.0  # acima disso só sobra ruído de quantização
LIMIAR_VAD = 0.5
LIMIAR_DUVIDA = 0.25  # segunda escuta, quando a primeira achou menos que POUCA_FALA da gravação
POUCA_FALA = 0.25
PAUSA_MIN = int(0.3 * TAXA)  # silêncio entre falas que conta como pausa para cortar o pedaço

_sherpa = None
_sherpa_tentado = False


def sherpa():
    """O módulo sherpa_onnx, ou None se não instalou (o ditado segue sem VAD e sem offline)."""
    global _sherpa, _sherpa_tentado
    if not _sherpa_tentado:
        _sherpa_tentado = True
        try:
            import sherpa_onnx
            _sherpa = sherpa_onnx
        except Exception as e:  # noqa: BLE001 - wheel ausente ou quebrada
            log(f"sherpa-onnx indisponível ({type(e).__name__}): sem VAD e sem modo offline")
    return _sherpa


def _baixar(url: str, destino: str, progresso=None) -> None:
    """Baixa para destino.parcial e renomeia no fim: arquivo pela metade nunca fica com o nome final."""
    parcial = destino + ".parcial"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "RenanTalk"}), timeout=30) as r, \
            open(parcial, "wb") as f:
        total, feito = int(r.headers.get("Content-Length") or 0), 0
        while bloco := r.read(1 << 20):
            f.write(bloco)
            feito += len(bloco)
            if progresso and total:
                progresso(feito / total)
    os.replace(parcial, destino)


def garantir_vad() -> None:
    """Baixa o Silero VAD (644 KB) na primeira vez. Chamado em thread na abertura; falha fica no log."""
    if os.path.exists(ARQ_VAD) or sherpa() is None:
        return
    try:
        os.makedirs(MODELOS, exist_ok=True)
        _baixar(URL_VAD, ARQ_VAD)
        log("VAD baixado")
    except Exception as e:  # noqa: BLE001
        log(f"VAD não baixou ({e!r}): segue pelo pico")


def _amostras(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, np.int16).astype(np.float32) / 32768


def _nivelar(x: np.ndarray, referencia: np.ndarray | None = None) -> np.ndarray:
    """Cópia com o volume que o VAD espera: em microfone baixo ele não reconhece a voz que está lá. Só amplifica.
    `referencia` é o áudio que decide o ganho, quando `x` é só um pedaço curto dele."""
    ref = x if referencia is None else referencia
    media = ref.mean()
    x, ref = x - media, ref - media
    pico = float(np.percentile(np.abs(ref), 99.5))  # percentil: um estalo não decide o ganho
    return np.clip(x * min(GANHO_MAX, max(1.0, NIVEL_VAD / max(pico, 1e-6))), -1.0, 1.0)


def trechos_de_fala(pcm: bytes) -> list[tuple[int, int]] | None:
    """[(início, fim)] em amostras de cada trecho com fala, pelo Silero VAD; None sem VAD disponível. Se acha pouco
    ou nada, ouve de novo com o limiar menor: com ruído, a primeira escuta pega só um pedaço e `aparar` cortaria a fala."""
    trechos = _vad(pcm, LIMIAR_VAD)
    if trechos is None or sum(fim - ini for ini, fim in trechos) >= POUCA_FALA * (len(pcm) // 2):
        return trechos
    return _vad(pcm, LIMIAR_DUVIDA) or trechos


def segundos_de_voz(pcm: bytes, de: float = 0.0, ate: float = float("inf")) -> float | None:
    """Quanto há de voz entre `de` e `ate` (segundos) pelo limiar firme, sem a segunda escuta (na dúvida, não conta);
    None sem VAD."""
    trechos = _vad(pcm, LIMIAR_VAD)
    if trechos is None:
        return None
    return sum(max(0.0, min(fim / TAXA, ate) - max(ini / TAXA, de)) for ini, fim in trechos)


def _detector(limiar: float, segundos: float) -> tuple:
    """(detector do Silero VAD, amostras por janela)."""
    cfg = sherpa().VadModelConfig()
    cfg.silero_vad.model = ARQ_VAD
    cfg.silero_vad.threshold = limiar
    cfg.silero_vad.min_silence_duration = 0.25
    cfg.silero_vad.min_speech_duration = 0.15
    cfg.silero_vad.max_speech_duration = 3600
    cfg.sample_rate = TAXA
    cfg.num_threads = 1
    return sherpa().VoiceActivityDetector(cfg, buffer_size_in_seconds=segundos), cfg.silero_vad.window_size


def _vad(pcm: bytes, limiar: float) -> list[tuple[int, int]] | None:
    if sherpa() is None or not os.path.exists(ARQ_VAD) or not pcm:
        return None
    try:
        x = _nivelar(_amostras(pcm))
        vad, janela = _detector(limiar, len(x) / TAXA + 5)
        for i in range(0, len(x), janela):
            vad.accept_waveform(x[i:i + janela])
        vad.flush()
        trechos = []
        while not vad.empty():
            s = vad.front
            trechos.append((s.start, s.start + len(s.samples)))
            vad.pop()
        return trechos
    except Exception as e:  # noqa: BLE001 - modelo corrompido ou API mudou: segue sem VAD
        log(f"VAD falhou ({e!r})")
        return None


class Escuta:
    """Procura fala enquanto grava, com o limiar menor do fim (na dúvida, não acusa silêncio). Ouve cada pedaço uma vez só:
    `trechos_de_fala` a cada meio segundo ocuparia o processador a gravação inteira."""

    def __init__(self) -> None:
        self.vad, self.janela = None, 512
        self.recente, self.sobra = np.empty(0, np.float32), np.empty(0, np.float32)
        try:
            if sherpa() is not None and os.path.exists(ARQ_VAD):
                self.vad, self.janela = _detector(LIMIAR_DUVIDA, 30)
        except Exception as e:  # noqa: BLE001 - sem detector: vale o volume
            log(f"VAD falhou ({e!r})")

    def ouvir(self, pcm: bytes) -> bool:
        """`pcm` é só o áudio novo. True: há fala nele."""
        if self.vad is not None and pcm:
            try:
                return self._procurar(pcm)
            except Exception as e:  # noqa: BLE001 - a detecção quebrou no meio: daqui em diante vale o volume
                log(f"VAD falhou ({e!r})")
                self.vad = None
        return tem_voz(pcm, None)

    def _procurar(self, pcm: bytes) -> bool:
        novo = _amostras(pcm)
        self.recente = np.concatenate([self.recente, novo])[-3 * TAXA:]
        x = np.concatenate([self.sobra, _nivelar(novo, self.recente)])
        fim = len(x) // self.janela * self.janela
        self.sobra = x[fim:]
        for i in range(0, fim, self.janela):
            self.vad.accept_waveform(x[i:i + self.janela])
            if self.vad.is_speech_detected():
                return True
        return not self.vad.empty()


def tem_voz(pcm: bytes, trechos: list[tuple[int, int]] | None) -> bool:
    """Há fala? Pelo VAD quando há; sem ele, pelo pico (o critério antigo)."""
    if not pcm:
        return False
    if trechos is not None:
        return bool(trechos)
    return int(np.abs(np.frombuffer(pcm, np.int16).astype(np.int32)).max()) >= SILENCIO


def aparar(pcm: bytes, trechos: list[tuple[int, int]] | None) -> bytes:
    """Corta o silêncio antes da primeira fala e depois da última e encurta os longos do meio (menos bytes para subir,
    menos alucinação). Cada fala fica com a margem de antes e de depois."""
    if not trechos:
        return pcm
    n = len(pcm) // 2
    partes = [[max(0, trechos[0][0] - MARGEM_INI), trechos[0][1]]]
    for ini, fim in trechos[1:]:
        if ini - partes[-1][1] > SILENCIO_LONGO:
            partes[-1][1] += MARGEM_FIM
            partes.append([ini - MARGEM_INI, fim])
        else:
            partes[-1][1] = fim
    partes[-1][1] = min(n, partes[-1][1] + MARGEM_FIM)
    return b"".join(pcm[2 * ini:2 * fim] for ini, fim in partes)


def _trechos_energia(pcm: bytes) -> list[tuple[int, int]]:
    """Trechos com som pela energia em janelas de 30 ms: o reserva das pausas quando não há VAD."""
    x = np.frombuffer(pcm, np.int16).astype(np.float32)
    passo = int(0.03 * TAXA)
    n = len(x) // passo
    if n == 0:
        return []
    rms = np.sqrt(np.mean(x[:n * passo].reshape(n, passo) ** 2, axis=1))
    ativo = rms >= 300
    trechos, ini = [], None
    for i, a in enumerate(ativo):
        if a and ini is None:
            ini = i
        elif not a and ini is not None:
            trechos.append((ini * passo, i * passo))
            ini = None
    if ini is not None:
        trechos.append((ini * passo, n * passo))
    return trechos


def pausa(pcm: bytes, a_partir: int) -> int | None:
    """Amostra no meio da primeira pausa (≥ 0,3 s entre falas) que começa depois de `a_partir`; None se não há."""
    trechos = trechos_de_fala(pcm)
    if trechos is None:
        trechos = _trechos_energia(pcm)
    for (_, fim), (ini, _) in zip(trechos, trechos[1:]):
        if ini - fim >= PAUSA_MIN and fim >= a_partir:
            return (fim + ini) // 2
    return None


def wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(pcm)
    return buf.getvalue()


def codificar(pcm: bytes) -> tuple[bytes, str, str]:
    """(bytes, nome do arquivo, MIME) para o envio: FLAC (~metade do WAV) se o soundfile existir; senão WAV."""
    try:
        import soundfile
        buf = io.BytesIO()
        soundfile.write(buf, np.frombuffer(pcm, np.int16), TAXA, format="FLAC", subtype="PCM_16")
        return buf.getvalue(), "audio.flac", "audio/flac"
    except Exception:  # noqa: BLE001 - sem soundfile ou libsndfile: WAV como sempre
        return wav(pcm), "audio.wav", "audio/wav"


# ---------- offline (TinyASR) ----------
_reconhecedor = None
_trava_offline = threading.Lock()
_folga = None  # Timer que tira o modelo da memória
FATIA_LOCAL = 30 * TAXA  # a memória cresce com o quadrado da duração: 10 min de uma vez pediriam 29 GB
BUSCA_CORTE = 10 * TAXA  # o corte fica no ponto mais quieto deste tanto final da fatia
OCIOSO_S = 1800  # segundos sem uso com o modelo na memória (200 a 500 MB); carregar de novo leva de 7 a 25 s


def offline_pronto() -> bool:
    return sherpa() is not None and all(os.path.exists(os.path.join(PASTA_LOCAL, a)) for a in ARQS_LOCAL)


def transcrever_offline(pcm: bytes) -> str:
    """Transcreve no próprio PC com o TinyASR (só português). Carrega no primeiro uso e sai da memória parado."""
    global _reconhecedor, _folga
    so = sherpa()
    with _trava_offline:
        if _reconhecedor is None:
            def arq(nome: str) -> str:
                return os.path.join(PASTA_LOCAL, nome)
            _reconhecedor = so.OfflineRecognizer.from_transducer(
                encoder=arq("encoder.int8.onnx"), decoder=arq("decoder.int8.onnx"), joiner=arq("joiner.int8.onnx"),
                tokens=arq("tokens.txt"), num_threads=2)
        if _folga:
            _folga.cancel()
        _folga = threading.Timer(OCIOSO_S, _soltar_modelo)
        _folga.daemon = True
        _folga.start()
        textos = []
        for fatia in _fatias(_amostras(pcm)):
            s = _reconhecedor.create_stream()
            s.accept_waveform(TAXA, fatia)
            _reconhecedor.decode_stream(s)
            textos.append(s.result.text.strip())
        return " ".join(t for t in textos if t)


def _fatias(x: np.ndarray) -> list[np.ndarray]:
    """O áudio em partes de até FATIA_LOCAL, cortadas nos 100 ms mais quietos do fim de cada uma."""
    partes, passo = [], TAXA // 10
    while len(x) > FATIA_LOCAL:
        ini = FATIA_LOCAL - BUSCA_CORTE
        energia = (x[ini:FATIA_LOCAL].reshape(-1, passo) ** 2).mean(axis=1)
        corte = ini + int(energia.argmin()) * passo + passo // 2
        partes.append(x[:corte])
        x = x[corte:]
    return [*partes, x]


def _soltar_modelo() -> None:
    global _reconhecedor
    with _trava_offline:
        if threading.current_thread() is _folga:  # um uso que começou enquanto esperava a trava já renovou o prazo
            _reconhecedor = None


_FILTRO = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}  # Python sem o filtro: nomes já achatados


def baixar_offline(progresso=None) -> None:
    """Baixa e extrai o modelo local (~55 MB) em MODELOS. Levanta em falha; o arquivo baixado é apagado no fim."""
    os.makedirs(MODELOS, exist_ok=True)
    pacote = os.path.join(MODELOS, NOME_LOCAL + ".tar.bz2")
    try:
        _baixar(URL_LOCAL, pacote, lambda p: progresso and progresso(p * 0.9))
        temporaria = PASTA_LOCAL + ".extraindo"
        shutil.rmtree(temporaria, ignore_errors=True)
        with tarfile.open(pacote, "r:bz2") as t:
            membros = [m for m in t.getmembers() if m.isfile() and os.path.basename(m.name) in ARQS_LOCAL]
            for m in membros:
                m.name = os.path.basename(m.name)  # sem caminhos do pacote: nada escapa da pasta
                t.extract(m, temporaria, **_FILTRO)
        faltando = [a for a in ARQS_LOCAL if not os.path.exists(os.path.join(temporaria, a))]
        if faltando:
            raise RuntimeError(f"pacote sem {', '.join(faltando)}")
        shutil.rmtree(PASTA_LOCAL, ignore_errors=True)
        os.replace(temporaria, PASTA_LOCAL)
        shutil.rmtree(PASTA_PARAKEET, ignore_errors=True)  # o modelo antigo, de ~650 MB, não serve mais
        if progresso:
            progresso(1.0)
    finally:
        for resto in (pacote, pacote + ".parcial"):
            if os.path.exists(resto):
                os.remove(resto)
