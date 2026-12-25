"""A/B do Whisper na Groq: transcreve os mesmos áudios com dois modelos e mostra tempo e texto de cada um.

Uso: python scripts/ab_whisper.py <pasta com .wav> [modelo_a] [modelo_b]
Padrão: whisper-large-v3 contra whisper-large-v3-turbo. Usa a chave salva pelo app (nunca a imprime),
o idioma e o vocabulário dos ajustes, iguais aos do ditado. Grave os WAVs com o que tiver à mão
(16 kHz mono como o app, ou qualquer WAV que a Groq aceite).
"""
import json
import os
import sys
import time
import urllib.request
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import ajustes  # noqa: E402
from comum import cabecalhos_groq, ler_chave, prompt_vocabulario  # noqa: E402

URL = "https://api.groq.com/openai/v1/audio/transcriptions"


def transcrever(audio: bytes, modelo: str) -> tuple[str, float]:
    limite = uuid.uuid4().hex
    campos = {"model": modelo, "temperature": "0", "response_format": "json"}
    if (idioma := ajustes.ler()["idioma"]) != "auto":
        campos["language"] = idioma
    if vocab := prompt_vocabulario():
        campos["prompt"] = vocab
    corpo = b"".join(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                     for k, v in campos.items())
    corpo += (f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
              f"Content-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{limite}--\r\n".encode()
    req = urllib.request.Request(URL, data=corpo, headers=cabecalhos_groq(f"multipart/form-data; boundary={limite}"))
    inicio = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        texto = json.load(r)["text"].strip()
    return texto, time.perf_counter() - inicio


def main() -> int:
    if len(sys.argv) < 2 or not os.path.isdir(sys.argv[1]):
        print(__doc__)
        return 2
    if not ler_chave():
        print("Sem chave da Groq: configure no app antes.")
        return 1
    modelos = (sys.argv[2:4] + ["whisper-large-v3", "whisper-large-v3-turbo"][len(sys.argv[2:4]):])
    arquivos = sorted(f for f in os.listdir(sys.argv[1]) if f.lower().endswith(".wav"))
    tempos = {m: [] for m in modelos}
    for nome in arquivos:
        with open(os.path.join(sys.argv[1], nome), "rb") as f:
            audio = f.read()
        print(f"\n== {nome}")
        for m in modelos:
            try:
                texto, s = transcrever(audio, m)
            except Exception as e:  # noqa: BLE001 - um modelo fora do ar não derruba o A/B do outro
                print(f"  {m:24} ERRO {type(e).__name__}: {e}")
                continue
            tempos[m].append(s)
            print(f"  {m:24} {s:5.2f}s  {texto}")
    print("\n== média")
    for m, t in tempos.items():
        print(f"  {m:24} {sum(t) / len(t):5.2f}s em {len(t)} áudios" if t else f"  {m:24} sem resultado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
