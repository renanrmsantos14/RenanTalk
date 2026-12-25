#!/usr/bin/env python3
"""Lê o que está na tela do emulador para o roteiro.

uso: alvo.py ui.xml "Texto" [--caixa] [--parte]
       onde está o elemento com esse texto ou descrição (árvore do uiautomator), sem ligar para maiúsculas.
       Imprime o centro "x y"; com --caixa, os cantos "x1 y1 x2 y2"; com --parte, basta conter o texto.
     alvo.py --janelas dumpsys.txt pacote
       uma linha por janela de acessibilidade do app na tela: "x1 y1 x2 y2 toca|passa".
Sai com 1 se não achar.
"""
import re
import sys
import xml.etree.ElementTree as ET


def elemento(arquivo, alvo, opcoes):
    alvo = alvo.casefold()
    for no in ET.parse(arquivo).iter("node"):
        for campo in ("text", "content-desc"):
            valor = no.get(campo, "").casefold()
            if valor == alvo or ("--parte" in opcoes and alvo in valor):
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", no.get("bounds")))
                print(f"{x1} {y1} {x2} {y2}" if "--caixa" in opcoes else f"{(x1 + x2) // 2} {(y1 + y2) // 2}")
                return True
    return False


def janelas(arquivo, pacote):
    achou = False
    with open(arquivo, encoding="utf-8", errors="replace") as f:
        blocos = re.split(r"\n\s*Window #\d+ ", f.read())
    for bloco in blocos:
        # 2032 = TYPE_ACCESSIBILITY_OVERLAY: o dumpsys do Android 14 não dá nome a esse tipo
        sobreposta = re.search(r"\bty=(2032|ACCESSIBILITY_OVERLAY)\b", bloco)
        if not sobreposta or pacote not in bloco or "mHasSurface=true" not in bloco:
            continue
        quadro = re.search(r"\b(?:frame|mFrame)=\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", bloco)
        if quadro:
            print(*quadro.groups(), "passa" if "NOT_TOUCHABLE" in bloco else "toca")
            achou = True
    return achou


if sys.argv[1] == "--janelas":
    ok = janelas(*sys.argv[2:])
else:
    ok = elemento(sys.argv[1], sys.argv[2], sys.argv[3:])
sys.exit(0 if ok else 1)
