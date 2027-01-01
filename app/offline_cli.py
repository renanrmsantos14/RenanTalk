"""Modelo offline pela janela de configurações.

Uso: python offline_cli.py estado   -> imprime {"pronto", "baixando", "progresso", "erro", "tamanho_mb"} em JSON
     python offline_cli.py baixar   -> baixa o modelo e vai gravando o andamento em ARQ_ESTADO (a janela lê com "estado")
O download segue mesmo se a janela fechar. Um "baixar" com outro em andamento não faz nada.
"""
import json
import os
import sys
import threading
import time

APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)

import audio  # noqa: E402
from comum import log  # noqa: E402

ARQ_ESTADO = os.path.join(audio.MODELOS, "offline.json")
ARQ_TRAVA = ARQ_ESTADO + ".lock"
_trava = threading.Lock()  # o pulso e o progresso gravam o mesmo arquivo
TENTAR_S = 3600  # o PC pode ligar antes do Wi-Fi: o download da abertura tenta de novo a cada hora
VIVO_S = 30  # sem sinal do download por mais que isso, ele morreu (PC desligou, processo fechado)


def _ler() -> dict:
    try:
        with open(ARQ_ESTADO, encoding="utf-8") as f:
            d = json.load(f)
        d["vivo"] = time.time() - os.path.getmtime(ARQ_ESTADO) < VIVO_S
        return d
    except (OSError, ValueError):
        return {}


def _gravar(d: dict) -> None:
    with _trava:
        os.makedirs(audio.MODELOS, exist_ok=True)
        tmp = ARQ_ESTADO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, ARQ_ESTADO)


def estado() -> dict:
    d = _ler()
    baixando = bool(d.get("baixando") and d.get("vivo"))
    return {
        "pronto": not baixando and audio.offline_pronto(),
        "baixando": baixando,
        "progresso": d.get("progresso", 0) if baixando else 0,
        "erro": "" if baixando else d.get("erro", ""),
        "tamanho_mb": audio.TAMANHO_LOCAL_MB,
        "sem_motor": audio.sherpa() is None,
    }


def _travar() -> bool:
    """Trava entre processos (clique duplo abre dois): só um baixa. Trava sem pulso há VIVO_S é de processo morto."""
    os.makedirs(audio.MODELOS, exist_ok=True)
    for _ in range(2):
        try:
            os.close(os.open(ARQ_TRAVA, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(ARQ_TRAVA) < VIVO_S:
                    return False
                os.remove(ARQ_TRAVA)
            except OSError:
                return False
    return False


def baixar() -> None:
    if estado()["baixando"] or not _travar():
        return
    atual = {"baixando": True, "progresso": 0.0, "erro": ""}
    _gravar(atual)
    fim = threading.Event()

    def pulso() -> None:  # a extração não dá progresso: o pulso mantém o arquivo fresco
        while not fim.wait(5):
            _gravar(atual)
            try:
                os.utime(ARQ_TRAVA)
            except OSError:
                pass

    threading.Thread(target=pulso, daemon=True).start()
    ultimo = [0.0]

    def progresso(p: float) -> None:
        atual["progresso"] = round(p, 3)
        if time.monotonic() - ultimo[0] > 0.5 or p >= 1:
            ultimo[0] = time.monotonic()
            _gravar(atual)

    try:
        audio.baixar_offline(progresso)
        atual.update(baixando=False, progresso=1.0)
        log("offline: modelo baixado")
    except Exception as e:
        atual.update(baixando=False, erro="Não consegui baixar o modelo. Confira a internet e tente de novo.")
        log(f"offline: falha ao baixar: {e!r}")
    finally:
        fim.set()
        _gravar(atual)
        try:
            os.remove(ARQ_TRAVA)
        except OSError:
            pass


def garantir() -> None:
    """Deixa o modelo no PC antes de precisar dele: sem internet não dá para baixar. Chamado em thread na abertura."""
    if audio.sherpa() is None:
        return
    while not audio.offline_pronto():
        baixar()
        if not audio.offline_pronto():
            time.sleep(TENTAR_S)


if __name__ == "__main__":
    if sys.argv[1:] == ["baixar"]:
        baixar()
    else:
        print(json.dumps(estado()))
