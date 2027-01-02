"""Corrigir falando: logo depois de colar um ditado, segure o atalho de corrigir e diga a mudança
("troca terça por quarta", "mais curto"); o trecho colado é trocado no lugar (Shift+← pelo tamanho e cola o novo).

Vale só para o último trecho colado, até JANELA_S segundos depois, no mesmo aplicativo e sem nenhuma tecla digitada
no meio (o listener só vê o teclado: clique do mouse não é percebido). Fora disso, ou se a IA falhar, o campo não é
tocado e quem chama acende a luz vermelha.
"""
import unicodedata
from dataclasses import dataclass

from comum import TERMINAIS

JANELA_S = 10.0
MAXIMO = 1000  # caracteres: acima disso o Shift+← demora e o risco de selecionar errado cresce


@dataclass
class Trecho:
    """O que foi colado por último: texto exato (com o espaço do fim), app em uso, quando (time.time) e id no histórico."""
    texto: str
    app: str
    quando: float
    id: int | None = None
    colou: bool = True  # False: o texto não chegou à área de transferência (o Ctrl+V pode ter colado outra coisa)
    sem_campo: bool = False  # não havia campo de texto com o foco: nada foi colado
    colado_em: float = 0.0  # instante do Ctrl+V (linha de tempos); 0 sem ele


def bloqueio(trecho: Trecho | None, app: str, agora: float) -> str | None:
    """Motivo para não corrigir (vai ao log, sem o conteúdo), ou None se pode."""
    if trecho is None or not trecho.texto.strip():
        return "nada colado para corrigir"
    if not 0 <= agora - trecho.quando <= JANELA_S:
        return f"passou de {JANELA_S:.0f} s do colar"
    if app != trecho.app:
        return "outro aplicativo em uso"
    if any(t in app.casefold() for t in TERMINAIS):
        return "terminal não seleciona com Shift+←"
    if teclas(trecho.texto) > MAXIMO:
        return f"trecho com mais de {MAXIMO} caracteres"
    if any(ord(c) > 0xFFFF or c in "\u200d\ufe0f" or unicodedata.combining(c) for c in trecho.texto):
        return "emoji ou acento solto: a seta pode andar diferente do tamanho"
    return None


def teclas(texto: str) -> int:
    """Quantos Shift+← selecionam o texto colado: um por caractere; a quebra de linha do Windows (\\r\\n) conta um."""
    return len(texto.replace("\r\n", "\n"))
