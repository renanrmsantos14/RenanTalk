"""Medidas e contas da barra do ditado, sem nada de tela: `luz.py` desenha com elas no Windows.

O desenho aprovado (barras da voz que viram o carregamento e depois o ✓, fonte Manrope) está em
docs/features/barra-ditado/prototipo.html. Medidas em px a 96 dpi."""
import math
import re

ALTURA, LARGURA = 46, 320
LARGURA_MAX = 470  # mensagem de erro comprida; acima disso o texto ganha reticências
LARGURA_PROC, LARGURA_COLADO = 250, 136
MARGEM = 19  # do nome do microfone e do tempo até a ponta da barra
FITA_ESQ = 84  # da borda esquerda até as barras da voz
COM_BANDEIRA = 31  # a bandeira do inglês e o respiro dela empurram o resto
PASSO, BARRA = 5.5, 3
POR_SEGUNDO = 15  # barras novas por segundo
QUANTAS = 34  # barras que ficam enquanto escreve e que formam o ✓
VOLTA_S = 1.35 / 0.95  # a luz percorre a gravação nesse tempo
LETRA_S, ENTRE_LETRAS_S, DIGITO_S = 0.34, 0.016, 0.42
MOLA, FREIO = 260, 23  # a largura passa um pouco do ponto e volta
TAMANHOS = {"fina": 0.85, "media": 1.0, "grossa": 1.25}  # o ajuste "espessura" da luz antiga é o tamanho da barra

FUNDO_ALTO, FUNDO_BAIXO, FIO, TEXTO, APAGADO = 0x25272D, 0x141519, 0xFFFFFF, 0xF5F6F8, 0x9EA3AD
SOBRE, CERTO, AVISO, ERRO = 0x0B0D12, 0x5BE79A, 0xF5B94A, 0xFF6B76
# as barras vão da primeira cor (voz mais antiga) à segunda (agora)
CORES = {"azul": (0xA37AFF, 0x66BFFF), "verde": (0x2BC4D9, 0x5BE79A), "roxo": (0xFF7AC6, 0xA78BFA), "ambar": (0xFF7A6B, 0xF5B94A)}

# quanto cada estado fica na tela antes de a barra sumir; os outros esperam o próximo estado
DURACAO = {"colado": 1.5, "erro": 3.5, "nada": 8.0}
NADA_SEM_BOTAO_S = 4.0


def curva(p: float) -> float:
    """Desaceleração da barra: perto de cubic-bezier(.23, 1, .32, 1)."""
    return 1 - (1 - min(max(p, 0.0), 1.0)) ** 4


def suave(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def entre(a: float, b: float, p: float) -> float:
    return a + (b - a) * p


def mistura(a: int, b: int, p: float) -> int:
    """Cor entre `a` (p = 0) e `b` (p = 1)."""
    return sum(round(entre(a >> d & 255, b >> d & 255, p)) << d for d in (0, 8, 16))


def mola(valor: float, veloc: float, alvo: float, dt: float) -> tuple[float, float]:
    """Um quadro da mola da largura; quadro atrasado, ou relógio que volta, não faz a barra saltar."""
    dt = min(max(dt, 0.0), 0.05) / 8
    for _ in range(8):
        veloc += ((alvo - valor) * MOLA - veloc * FREIO) * dt
        valor += veloc * dt
    return valor, veloc


def no_certo(u: float) -> tuple[float, float]:
    """Ponto do ✓, de u = 0 (ponta esquerda) a 1, em volta do centro dele."""
    d = u * 20.6
    if d < 7.1:
        return entre(-7, -2, d / 7.1), entre(0.5, 5.5, d / 7.1)
    return entre(-2, 7, (d - 7.1) / 13.5), entre(5.5, -4.5, (d - 7.1) / 13.5)


def nivel(rms: float) -> float:
    """Volume (rms de 0 a 32767) em altura de barra, em decibéis: microfone baixo também mexe a fita."""
    db = 20 * math.log10(max(rms, 1.0))
    return min(max((db - 18) / 50, 0.0), 1.0) ** 1.5


def tempo(segundos: float) -> str:
    s = max(0, int(segundos))
    return f"{s // 60}:{s % 60:02d}"


def nome_curto(nome: str) -> str:
    """ "Microfone (2- Realtek(R) Audio)" vira "Realtek"; o cabo virtual é o celular."""
    if re.search(r"cable output|vb-audio", nome, re.I):
        return "Celular"
    dentro = re.search(r"\((.+?)\)?$", nome)
    curto = dentro.group(1) if dentro else nome
    curto = re.sub(r"\((R|TM|C)\)|[®™]", "", curto, flags=re.I)
    curto = re.sub(r"^\d+\s*-\s*", "", " ".join(curto.split()))
    return re.sub(r"(?<=\S) (High Definition )?Audio( Device)?$", "", curto) or "Microfone"


class Gravacao:
    """As barras da voz: uma a cada 1/15 s, com o maior volume desse pedaço.

    Cada barra sai como (x, y do centro, altura, cor, alfa)."""

    def __init__(self, cores: tuple[int, int] = CORES["azul"]) -> None:
        self.cores = cores
        self.barras: list[float] = []
        self.pico = 0.0

    def ouvir(self, v: float) -> None:
        self.pico = max(self.pico, v)

    def avancar(self, t: float) -> None:
        faltam = int(t * POR_SEGUNDO) - len(self.barras)
        if faltam > 0:
            self.barras += [self.pico] * faltam  # quadro atrasado: repete em vez de abrir um buraco
            self.pico = 0.0

    def _ultimas(self) -> list[float]:
        """Sempre QUANTAS; sem gravação (reanálise de um áudio guardado), barras iguais."""
        falta = QUANTAS - len(self.barras)
        return [0.0 if self.barras else 0.3] * falta + self.barras[-QUANTAS:]

    def correndo(self, t: float, esq: float, dir_: float, parado: bool = False) -> list[tuple]:
        """Gravando: a barra cresce na direita e some na esquerda."""
        saida = []
        for i in range(len(self.barras) - 1, -1, -1):
            idade = t * POR_SEGUNDO - i - 1
            x = dir_ - idade * PASSO
            if x < esq:
                break
            u = min((x - esq) / (dir_ - esq), 1.0)
            nasce = 1.0 if parado else min(max(idade / 3.2, 0.0), 1.0)
            pulo = (1 - (1 - nasce) ** 3) * (1 + 0.25 * math.sin(nasce * math.pi))
            saida.append((x, 0.0, 4 + self.barras[i] * 24 * pulo, mistura(*self.cores, u), min(1.0, u * 4) * min(1.0, nasce * 2)))
        return saida

    def escrevendo(self, t: float, centro: float, parado: bool = False) -> list[tuple]:
        """A gravação se junta no meio e a luz passa por ela."""
        saida = []
        luz = t / VOLTA_S % 1 * 1.35 - 0.18
        for i, v in enumerate(self._ultimas()):
            u = i / (QUANTAS - 1)
            p = 1.0 if parado else curva((t - u * 0.12) / 0.5)
            brilho = 0.6 if parado else math.exp(-(((u - luz) / 0.11) ** 2))
            x = centro + entre((i - QUANTAS / 2) * PASSO + 10, (i - (QUANTAS - 1) / 2) * PASSO, p)
            altura = (4 + v * entre(24, 13, p)) * (1 + 0.75 * brilho)
            saida.append((x, 0.0, altura, mistura(mistura(*self.cores, u), 0xFFFFFF, 0.35 * brilho), 0.55 + 0.45 * brilho))
        return saida

    def virando_certo(self, t: float, centro: float, do_certo: float, parado: bool = False) -> list[tuple]:
        """As barras voam do meio da barra para o lugar delas no ✓."""
        saida = []
        for i, v in enumerate(self._ultimas()):
            u = i / (QUANTAS - 1)
            p = 1.0 if parado else suave((t - u * 0.12) / 0.38)
            dx, dy = no_certo(u)
            x = entre(centro + (i - (QUANTAS - 1) / 2) * PASSO, do_certo + dx, p)
            y = dy * p - math.sin(p * math.pi) * 6 * (1 if i % 2 else -1)
            saida.append((x, y, entre(4 + v * 13, 2.6, p), mistura(mistura(*self.cores, u), CERTO, p), entre(0.55, 1.0, p)))
        return saida


class Relogio:
    """O tempo: o dígito novo sobe para o lugar e o antigo sai por cima."""

    def __init__(self) -> None:
        self.texto, self.antes, self.mudou = "", "", []

    def quadro(self, segundos: float, agora: float) -> list[tuple[str, str, float]]:
        """[(caractere, o que estava no lugar dele, progresso de 0 a 1 da troca)]."""
        novo = tempo(segundos)
        if len(novo) != len(self.texto):
            self.antes, self.mudou = novo, [0.0] * len(novo)
        elif novo != self.texto:
            self.antes = "".join(v if a == b else a for a, b, v in zip(self.texto, novo, self.antes))
            self.mudou = [agora if a != b else m for a, b, m in zip(self.texto, novo, self.mudou)]
        self.texto = novo
        return [(c, a, curva((agora - m) / DIGITO_S)) for c, a, m in zip(novo, self.antes, self.mudou)]
