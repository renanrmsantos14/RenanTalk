"""Áudios em que o app disse "não ouvi": ficam só neste computador, para dar para conferir a detecção depois. Cada um é
um FLAC e um JSON (microfone, duração, volume, motivo e no que deu a reanálise; nunca o texto)."""
import json
import os
import time

import numpy as np

import audio as som
from comum import PASTA, log

PASTA_AUDIOS = os.path.join(PASTA, "nao-ouvidos")
MAXIMO = 50
DIAS = 30


def _gravacoes() -> list[str]:
    """Caminhos sem extensão, do mais antigo ao mais novo (o nome é a data)."""
    if not os.path.isdir(PASTA_AUDIOS):
        return []
    return sorted({os.path.join(PASTA_AUDIOS, os.path.splitext(n)[0]) for n in os.listdir(PASTA_AUDIOS)})


def _apagar(base: str) -> None:
    for ext in (".flac", ".wav", ".json"):
        if os.path.exists(base + ext):
            os.remove(base + ext)


def limpar() -> None:
    """Fica com os últimos MAXIMO, de até DIAS dias. Nunca levanta."""
    try:
        limite = time.strftime("%Y-%m-%d", time.localtime(time.time() - DIAS * 86400))
        todas = _gravacoes()
        for i, base in enumerate(todas):
            if len(todas) - i > MAXIMO or os.path.basename(base)[:10] < limite:
                _apagar(base)
    except OSError as e:  # arquivo aberto em outro programa: sai na próxima limpeza
        log(f"limpeza dos áudios não ouvidos falhou ({type(e).__name__})")


def guardar(pcm: bytes, **dados) -> str | None:
    """Grava o áudio e os dados; devolve o caminho sem extensão, para `anotar`. Nunca levanta."""
    try:
        x = np.frombuffer(pcm, np.int16).astype(np.float32)
        if not len(x):
            return None
        os.makedirs(PASTA_AUDIOS, exist_ok=True)
        arquivo, nome, _ = som.codificar(pcm)
        agora = time.time()
        base = os.path.join(PASTA_AUDIOS, time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(agora))
                            + f"-{int(agora * 1000) % 1000:03d}")
        with open(base + os.path.splitext(nome)[1], "wb") as f:
            f.write(arquivo)
        _escrever(base, {**dados, "pico": int(np.abs(x).max()), "rms": round(float(np.sqrt(np.mean(x * x))), 1)})
        limpar()
        return base
    except Exception as e:  # noqa: BLE001 - disco cheio ou pasta travada não pode atrapalhar o ditado
        log(f"áudio do não ouvi não foi guardado ({type(e).__name__})")
        return None


def _escrever(base: str, dados: dict) -> None:
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)


def anotar(base: str | None, reanalise: str) -> None:
    """Registra no que deu a reanálise: "virou texto" quer dizer que a detecção errou. Nunca levanta."""
    try:
        if base and os.path.exists(base + ".json"):
            with open(base + ".json", encoding="utf-8") as f:
                dados = json.load(f)
            _escrever(base, {**dados, "reanalise": reanalise})
    except Exception as e:  # noqa: BLE001 - só o registro se perde
        log(f"reanálise não foi anotada ({type(e).__name__})")
