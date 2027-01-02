"""Palavras erradas e velocidade do modelo offline do Android: medir.py <executável medir> <pasta> <quantas frases>.

A pasta tem o modelo, o VAD, frases.tsv e os WAVs do FLEURS. Roda no CI (.github/workflows/motor.yml).
"""
import csv
import pathlib
import re
import subprocess
import sys

REGRAS = pathlib.Path(__file__).parents[2] / "android/app/src/main/java/com/renantalk/Regras.kt"

TETO = 0.07  # palavras erradas; em 02/01/2027 deu 5,8% sem vocabulário e 5,1% com os nomes das frases


def palavras(texto: str) -> list[str]:
    return re.findall(r"\w+", texto.lower())


def erros(certo: list[str], ouvido: list[str]) -> int:
    """Trocas, faltas e sobras entre as duas frases (distância de edição por palavra)."""
    linha = list(range(len(ouvido) + 1))
    for i, c in enumerate(certo, 1):
        anterior, linha[0] = linha[0], i
        for j, o in enumerate(ouvido, 1):
            anterior, linha[j] = linha[j], min(linha[j] + 1, linha[j - 1] + 1, anterior + (c != o))
    return linha[-1]


def nomes(frase: str) -> list[str]:
    """Palavras com maiúscula no meio da frase."""
    return re.findall(r"(?<=[\w,] )[A-ZÀ-Ý]\w{3,}", frase)


def vocabulario_padrao() -> list[str]:
    lista = re.search(r"VOCAB_PADRAO = listOf\((.*?)\n    \)", REGRAS.read_text(encoding="utf-8"), re.S)
    return re.findall(r'"([^"]+)"', lista[1])


def main() -> None:
    executavel, pasta, quantas = sys.argv[1], pathlib.Path(sys.argv[2]), int(sys.argv[3])
    wavs = {p.name: p for p in pasta.rglob("*.wav")}
    with open(pasta / "frases.tsv", encoding="utf-8") as f:
        linhas = [r for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if r[1] in wavs]
    # número por extenso ou em algarismo contaria como erro sem ser: ficam só frases sem número
    frases = {r[1]: r[2] for r in linhas if not re.search(r"\d", r[2])}
    frases = dict(sorted(frases.items())[:quantas])
    proprios = list(dict.fromkeys(n for frase in frases.values() for n in nomes(frase)))[:60]  # o motor usa até 64
    total = sum(len(palavras(f)) for f in frases.values())
    alvo = {n.lower() for n in proprios}

    print(f"### Modelo offline em {len(frases)} frases ({total} palavras)\n")
    print("| Vocabulário | Palavras erradas | Nomes próprios certos | Tempo |\n|---|---|---|---|")
    for rotulo, termos in (("nenhum", ()), ("padrão do app", vocabulario_padrao()), (f"{len(proprios)} nomes das frases", proprios)):
        lista = pasta / "termos.txt"
        lista.write_text("\n".join(termos), encoding="utf-8")
        r = subprocess.run([executavel, pasta / "en-es-it-pt.tzf", pasta / "silero_vad.onnx", lista,
                            *(wavs[n] for n in frases)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, encoding="utf-8")
        if r.returncode:
            sys.exit(r.stderr)
        errou = certos = ha = 0
        for saida in r.stdout.splitlines():
            arquivo, _, texto = saida.partition("\t")
            certo, ouvido = palavras(frases[pathlib.Path(arquivo).name]), palavras(texto)
            errou += erros(certo, ouvido)
            for nome in alvo.intersection(certo):
                ha += 1
                certos += nome in ouvido
        tempo = r.stderr.strip().replace("\n", "; ")
        print(f"| {rotulo} | {errou / total:.1%} | {certos} de {ha} | {tempo} |", flush=True)
        if errou / total > TETO:
            sys.exit(f"Palavras erradas acima do teto de {TETO:.0%}")


if __name__ == "__main__":
    main()
