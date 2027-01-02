"""Ajustes do RenanTalk (`ajustes.json` em PASTA): lidos pelo Python a cada ditado, gravados pela janela.

Chaves desconhecidas são preservadas ao salvar (atalhos extras e modos virão depois).
"""
import collections
import contextlib
import functools
import io
import json
import math
import os
import re
import shutil
import sys
import threading
import wave

import numpy as np

from comum import PASTA, esperar, log as _log
from escrita import INSTRUCOES

ARQ_AJUSTES = os.path.join(PASTA, "ajustes.json")
ARQ_DISPOSITIVOS = os.path.join(PASTA, "dispositivos.json")
# falados, ver substituicoes.py
COMANDOS = ("nova_linha", "ponto_final", "virgula", "interrogacao", "abre_parenteses", "fecha_parenteses", "enter")
PADROES = {"volume": 60, "microfone": "", "idioma": "pt", "atalho_ditar": "ctrl+win", "atalho_colar": "alt+win+v",
           "luz": {"ligada": True, "cor": "azul", "espessura": "media", "posicao": "embaixo"},
           "tema": "sistema", "notificacoes": True, "abaixar_outros": False, "volume_outros": 30,
           "microfone_pronto": False,  # True = microfone sempre ligado: começa na hora, mas o ícone de mic fica aceso
           "microfone_pc": False,  # Windows: recebe a voz do celular e toca no VB-CABLE (microfone.py)
           "microfone_ouvir": False,  # Windows: toca a voz do celular também nos fones/caixas deste PC
           "microfone_ouvir_saida": "",  # nome da saída para ouvir; "" = automática (nunca o cabo virtual)
           "saida_aberta_min": 5,  # minutos que a saída do bipe fica aberta após o último bipe; 0 = abre a cada bipe
           "comandos": {c: c != "enter" for c in COMANDOS},  # Enter envia mensagem: só se ligado
           "atalho_traduzir": "shift+win", "atalho_corrigir": "alt+win+c", "modo": "literal",
           "atalhos_desligados": [],  # chaves de ATALHOS que não disparam; a combinação fica guardada para religar
           "modos_apps": {"outlook": "formal", "olk": "formal", "whatsapp": "whatsapp", "code": "literal"}}  # olk = Outlook novo
MODOS = ("literal", *(m for m in INSTRUCOES if m != "ingles"))  # "ingles" só pelo atalho de traduzir; igual ao MODOS do main.rs
ATALHOS = ("atalho_ditar", "atalho_colar", "atalho_traduzir", "atalho_corrigir")  # nenhum pode repetir nem conter outro
ATALHOS_OPCIONAIS = ATALHOS[1:]  # o de ditar só troca de teclas: sem ele o app não serve para nada
DESLIGADOS_DE_FABRICA = ("atalho_traduzir", "atalho_corrigir")  # só em instalação nova
IDIOMAS = ("pt", "auto", "en")
MODIFICADORES = ("ctrl", "alt", "shift", "win")
TECLAS = tuple("abcdefghijklmnopqrstuvwxyz0123456789") + tuple(f"f{i}" for i in range(1, 13)) + ("space",)
ATALHOS_PROIBIDOS = ("ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+a", "ctrl+s", "alt+f4",  # o colar manda Ctrl+V
                     "alt+space")  # menu da janela
FREQ_BIPE_TAXA = 44100
TEMAS = ("sistema", "claro", "escuro")
POSICOES = ("embaixo", "topo")
ESPESSURAS = {"fina": 0.5, "media": 1.0, "grossa": 2.0}  # multiplica a altura, o núcleo e o brilho da luz
# RGB 0-255: centro e ponta do núcleo, brilho e névoa (o azul é o original; os outros seguem o mesmo degradê)
CORES_LUZ = {
    "azul": {"centro": (120, 170, 255), "ponta": (37, 99, 235), "brilho": (45, 110, 255), "nevoa": (30, 64, 200)},
    "verde": {"centro": (134, 239, 172), "ponta": (22, 163, 74), "brilho": (34, 197, 94), "nevoa": (21, 128, 61)},
    "roxo": {"centro": (196, 167, 255), "ponta": (124, 58, 237), "brilho": (139, 92, 246), "nevoa": (91, 33, 182)},
    "ambar": {"centro": (253, 224, 130), "ponta": (217, 119, 6), "brilho": (245, 158, 11), "nevoa": (180, 83, 9)},
}

_cache: dict = {"mtime": None, "dados": dict(PADROES)}


# ---------- atalho ----------
def validar_atalho(texto) -> tuple[str, ...] | None:
    """'ctrl+win' -> ('ctrl', 'win'); modificadores em ordem fixa e no máximo uma tecla. None se inválido."""
    if not isinstance(texto, str):
        return None
    partes = [p.strip().lower() for p in texto.split("+")]
    partes = ["win" if p in ("super", "windows", "meta") else p for p in partes]
    if len(partes) < 2 or len(set(partes)) != len(partes):
        return None
    mods = [p for p in partes if p in MODIFICADORES]
    teclas = [p for p in partes if p not in MODIFICADORES]
    # só Shift intercepta a digitação comum (Shift+A): precisa de Ctrl, Alt ou Win
    if len(teclas) > 1 or (teclas and teclas[0] not in TECLAS) or not set(mods) - {"shift"}:
        return None
    saida = tuple(sorted(mods, key=MODIFICADORES.index)) + tuple(teclas)
    # do sistema: Alt+Shift troca o idioma do teclado (mesmo com Win junto) e o Windows usa quase todo Win+tecla
    if "+".join(saida) in ATALHOS_PROIBIDOS or {"alt", "shift"} <= set(mods) or (mods == ["win"] and teclas):
        return None
    return saida


def atalhos_conflitam(a: str, b: str) -> bool:
    """Um atalho contido no outro (ctrl+win e ctrl+win+v) faz um disparar no lugar do outro."""
    ca, cb = set(a.split("+")), set(b.split("+"))
    return ca <= cb or cb <= ca


def alvos(dados: dict) -> tuple:
    """Teclas de cada atalho, na ordem de ATALHOS; None no que está desligado."""
    return tuple(None if c in dados["atalhos_desligados"] else validar_atalho(dados[c]) for c in ATALHOS)


class Casador:
    """Casa as teclas apertadas com os atalhos. Sem X nem teclado: recebe só nomes ('ctrl', 'win', 'd'...).

    `evento(nome, descer, alvo, gravando, alvo_colar=None, alvo_traduzir=None, alvo_corrigir=None)` devolve 'iniciar',
    'traduzir', 'corrigir', 'parar', 'colar', 'outra', 'digitou' (tecla comum fora de atalho, sem ditado) ou None. Traduzir e corrigir funcionam como o de ditar (segure,
    fale e solte): traduzir cola em inglês, corrigir aplica o que foi dito ao último trecho colado.
    Regra herdada do Ctrl+Win: com o ditado em andamento, qualquer tecla fora do atalho segurado cancela.
    O atalho de colar só vale com o ditado parado. Todo atalho dispara uma vez por vez apertada (sem repetição da tecla).
    Mãos livres (`travado`, dois toques rápidos no atalho): o atalho de ditar ou de traduzir apertado de novo encerra
    ao soltar ('parar'), e as outras teclas não cancelam: viram 'digitou' (o cursor pode ter mudado).
    """

    def __init__(self) -> None:
        self.apertadas: set[str] = set()
        self._alvos: tuple = ()
        self._segurado: tuple = ()  # atalho que disparou e ainda está apertado: dispara uma vez por vez apertada

    def evento(self, nome: str, descer: bool, alvo: tuple[str, ...], gravando: bool,
               alvo_colar: tuple[str, ...] | None = None, alvo_traduzir: tuple[str, ...] | None = None,
               alvo_corrigir: tuple[str, ...] | None = None, travado: bool = False) -> str | None:
        if alvo_colar == alvo:  # iguais: o de ditar manda
            alvo_colar = None
        if alvo_traduzir in (alvo, alvo_colar):
            alvo_traduzir = None
        if alvo_corrigir in (alvo, alvo_colar, alvo_traduzir):
            alvo_corrigir = None
        alvos = (alvo, alvo_colar, alvo_traduzir, alvo_corrigir)
        if alvos != self._alvos:  # atalho trocado nas configurações: recomeça do zero
            self._alvos, self.apertadas, self._segurado = alvos, set(), ()
        colar, traduzir, corrigir = alvo_colar or (), alvo_traduzir or (), alvo_corrigir or ()
        if descer:
            if nome not in alvo + colar + traduzir + corrigir and nome not in MODIFICADORES:
                return "outra" if gravando and not travado else "digitou"
            self.apertadas.add(nome)
            if gravando:
                if nome in self._segurado:
                    return None
                if not travado:
                    return "outra"
                for combo in (alvo, traduzir):
                    if nome in combo:
                        if self.apertadas == set(combo):
                            self._segurado = combo  # ao soltar: 'parar'
                        return None
                return None if nome in MODIFICADORES else "digitou"
            if self._segurado:
                if set(self._segurado) <= self.apertadas:  # repetição da tecla (atalho recusado não avisa de novo)
                    return None
                self._segurado = ()  # key-up perdido (Win+L, tela do UAC): não engole o próximo atalho
            for r, combo in (("iniciar", alvo), ("traduzir", traduzir), ("corrigir", corrigir), ("colar", colar)):
                if combo and self.apertadas == set(combo):
                    self._segurado = combo
                    return r
            return None if nome in MODIFICADORES else "digitou"
        self.apertadas.discard(nome)
        if nome not in self._segurado:
            return None
        self._segurado = ()
        return "parar" if gravando else None

    def esperar_soltar(self, limite: float = 2.0) -> None:
        """Espera as teclas do atalho serem soltas (ou o limite): colar com Alt/Win apertados vira outro atalho."""
        esperar(lambda: not self.apertadas, limite)

    def so_modificadores(self) -> bool:
        return self.apertadas <= set(MODIFICADORES)

    def esperar_soltar_comuns(self, limite: float = 2.0) -> bool:
        """Espera só as teclas que não são modificadores (a repetição do V viraria texto). False se o limite estourou."""
        return esperar(self.so_modificadores, limite)


def colar_ao_soltar(casador: Casador, ao_colar, soltar_modificadores=None) -> None:
    """Atalho de colar: espera soltar as teclas (numa thread, para não travar o listener) e só então cola.

    Com `soltar_modificadores` (Windows), basta a tecla comum subir: ele solta o Alt/Ctrl/Win que a pessoa ainda segura
    e cola na hora. Atalho só de modificadores espera todos: o Windows repete o último deles e o apertaria de novo."""
    tem_comum = not casador.so_modificadores()

    def esperar_e_colar() -> None:
        if not (soltar_modificadores and tem_comum):
            casador.esperar_soltar()
        elif casador.esperar_soltar_comuns():
            soltar_modificadores()
        ao_colar()

    threading.Thread(target=esperar_e_colar, daemon=True).start()


# ---------- leitura e gravação ----------
def _normalizar_luz(bruto) -> dict:
    """Luz com os quatro campos válidos; o que faltar ou for inválido volta ao padrão (chaves extras ficam)."""
    luz = dict(bruto) if isinstance(bruto, dict) else {}
    padrao = PADROES["luz"]
    if not isinstance(luz.get("ligada"), bool):
        luz["ligada"] = padrao["ligada"]
    if luz.get("cor") not in CORES_LUZ:
        luz["cor"] = padrao["cor"]
    if luz.get("espessura") not in ESPESSURAS:
        luz["espessura"] = padrao["espessura"]
    if luz.get("posicao") not in POSICOES:
        luz["posicao"] = padrao["posicao"]
    return luz


def _normalizar_comandos(bruto) -> dict:
    """Liga/desliga dos comandos falados: o que faltar ou não for booleano volta ao padrão (chaves extras ficam)."""
    comandos = dict(bruto) if isinstance(bruto, dict) else {}
    for c in COMANDOS:
        if not isinstance(comandos.get(c), bool):
            comandos[c] = PADROES["comandos"][c]
    return comandos


def normalizar(bruto) -> dict:
    """Mescla com os padrões e troca valor inválido pelo padrão (a chave desconhecida segue junto)."""
    dados = dict(bruto) if isinstance(bruto, dict) else {}
    for chave, padrao in PADROES.items():
        dados.setdefault(chave, dict(padrao) if isinstance(padrao, dict) else padrao)
    for chave, teto in (("volume", 100), ("volume_outros", 100), ("saida_aberta_min", 60)):
        v = dados[chave]
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)  # json aceita NaN e Infinity
        dados[chave] = max(0, min(teto, int(v))) if ok else PADROES[chave]
    if not isinstance(dados["microfone"], str):
        dados["microfone"] = ""
    if dados["idioma"] not in IDIOMAS:
        dados["idioma"] = PADROES["idioma"]
    desligados = dados["atalhos_desligados"] if isinstance(dados["atalhos_desligados"], list) else []
    dados["atalhos_desligados"] = desligados = [c for c in ATALHOS_OPCIONAIS if c in desligados]
    for i, chave in enumerate(ATALHOS):  # cada um é conferido contra os anteriores, já válidos; desligado não ocupa teclas
        anteriores = [] if chave in desligados else [dados[c] for c in ATALHOS[:i] if dados[c] and c not in desligados]
        proprio = validar_atalho(dados[chave]) or validar_atalho(PADROES[chave])
        for candidato in (dados[chave], PADROES[chave]):
            t = validar_atalho(candidato)
            if t and not any(atalhos_conflitam("+".join(t), o) for o in anteriores):
                break
            _log(f"ajustes: {chave} inválido ou em conflito com outro atalho {candidato!r}")
        else:  # nem o padrão serve (o de ditar ocupou o padrão de outro): desligado, com as teclas guardadas
            t = proprio
            desligados.append(chave)
        dados[chave] = "+".join(t)
    if dados["modo"] not in MODOS:
        dados["modo"] = PADROES["modo"]
    apps = dados["modos_apps"] if isinstance(dados["modos_apps"], dict) else {}
    dados["modos_apps"] = {k.strip().casefold(): v for k, v in apps.items()
                           if isinstance(k, str) and k.strip() and v in MODOS}
    dados["luz"] = _normalizar_luz(dados["luz"])
    dados["comandos"] = _normalizar_comandos(dados["comandos"])
    if dados["tema"] not in TEMAS:
        dados["tema"] = PADROES["tema"]
    if not isinstance(dados["microfone_ouvir_saida"], str):
        dados["microfone_ouvir_saida"] = ""
    for chave in ("notificacoes", "abaixar_outros", "microfone_pronto", "microfone_pc", "microfone_ouvir"):
        if not isinstance(dados[chave], bool):
            dados[chave] = PADROES[chave]
    return dados


def ler() -> dict:
    """Ajustes atuais; relê o arquivo só quando o mtime muda. Ausente ou corrompido: padrões."""
    try:
        mtime = os.stat(ARQ_AJUSTES).st_mtime_ns
    except OSError:
        mtime = None
    if mtime == _cache["mtime"]:
        return _cache["dados"]
    bruto = {}
    if mtime is not None:
        try:
            with open(ARQ_AJUSTES, encoding="utf-8-sig") as f:  # -sig: editado à mão, o Windows pode pôr BOM
                bruto = json.load(f)
            if not isinstance(bruto, dict):
                raise ValueError("não é um objeto")
        except (OSError, ValueError) as e:
            _log(f"ajustes: {ARQ_AJUSTES} ilegível ({e}), usando os padrões")
            bruto = {}
    _cache["mtime"], _cache["dados"] = mtime, normalizar(bruto)
    return _cache["dados"]


def salvar(novos: dict) -> dict:
    """Grava só as chaves recebidas, mantendo as demais do arquivo. Escrita atômica (temporário + rename).
    Arquivo ilegível: guarda uma cópia em ajustes.json.ilegivel antes; se nem copiar dá, levanta sem sobrescrever."""
    try:
        with open(ARQ_AJUSTES, encoding="utf-8-sig") as f:
            atual = json.load(f)
        if not isinstance(atual, dict):
            raise ValueError("não é um objeto")
    except FileNotFoundError:
        atual = {}
    except (OSError, ValueError) as e:
        copia = ARQ_AJUSTES + ".ilegivel"
        shutil.copyfile(ARQ_AJUSTES, copia)
        _log(f"ajustes: arquivo ilegível ({type(e).__name__}), cópia guardada em {copia}")
        atual = {}
    atual.update(novos)
    dados = normalizar(atual)
    _gravar_json(ARQ_AJUSTES, dados)
    return dados


def preparar_instalacao_nova() -> None:
    """Instalação nova (sem ajustes, chave nem histórico): só ditar e colar nascem ligados. Quem já usa não perde nada."""
    if any(os.path.exists(os.path.join(PASTA, n)) for n in ("ajustes.json", "chave.txt", "historico.db")):
        return
    try:
        _gravar_json(ARQ_AJUSTES, {"atalhos_desligados": list(DESLIGADOS_DE_FABRICA)})
    except OSError as e:
        _log(f"ajustes: não gravei os atalhos de fábrica ({e})")


def _gravar_json(arquivo: str, dados) -> None:
    """Escrita atômica (temporário + rename): quem lê nunca vê o arquivo pela metade."""
    tmp = arquivo + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, arquivo)


# ---------- som ----------
@functools.lru_cache(maxsize=16)  # gerada uma vez por tom e volume; só lida (fila do bipe, sd.play, WAV)
def onda_bipe(freq: int, ms: int, volume: int, taxa: int = FREQ_BIPE_TAXA) -> np.ndarray:
    """Seno com envelope de 8 ms; o pico é volume/100 do máximo (volume 30 -> 0,3)."""
    t = np.arange(int(taxa * ms / 1000)) / taxa
    env = np.minimum(1, np.minimum(t, t[::-1]) / 0.008)  # sem estalo no começo e no fim
    onda = (max(0, min(100, volume)) / 100 * np.sin(2 * np.pi * freq * t) * env).astype(np.float32)
    onda.flags.writeable = False  # guardada no cache e dividida entre chamadas: ninguém pode alterar
    return onda


@functools.lru_cache(maxsize=16)
def wav_bipe(freq: int, ms: int, volume: int) -> bytes:
    """O bipe como WAV 16 bits mono, pronto para tocar da memória (winsound). Guardado: gerado uma vez por tom."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FREQ_BIPE_TAXA)
        w.writeframes((onda_bipe(freq, ms, volume) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


class SaidaBipe:
    """Saída de áudio aberta sob demanda para os bipes.

    No Windows, abrir a saída a cada bipe (PlaySound ou sd.play) custa ~0,4 s com a CPU ociosa e 1-3 s com ela cheia;
    com a saída já aberta, o bipe sai em ~100 ms. Abre no primeiro bipe e fecha depois de `minutos` sem bipe: aberta
    o tempo todo, seguraria a suspensão do Windows e gastaria bateria."""

    def __init__(self, abrir):
        self._abrir = abrir  # abrir(callback) -> fluxo de saída já ligado, mono float32
        self._fluxo = None
        self._fila = collections.deque()  # ondas a tocar, em ordem; o callback consome
        self._trava = threading.Lock()
        self._timer = None

    def _callback(self, saida, frames, _tempo, _status) -> None:
        saida.fill(0)
        fila = self._fila  # o _fechar troca a fila em vez de esvaziar: esta continua inteira até o fim do bloco
        feito = 0
        while feito < frames and fila:
            onda = fila[0]
            k = min(frames - feito, len(onda))
            saida[feito:feito + k, 0] = onda[:k]
            feito += k
            if k == len(onda):
                fila.popleft()
            else:
                fila[0] = onda[k:]

    def tocar(self, onda: np.ndarray, minutos: float) -> bool:
        """Põe a onda na saída (abrindo se preciso). False = a saída não abriu: quem chama usa outro caminho."""
        with self._trava:
            if self._fluxo is not None and not self._ativo():  # parou sozinha (dispositivo sumiu): reabre
                self._fechar()
            if self._fluxo is None:
                try:
                    self._fluxo = self._abrir(self._callback)
                    _log(f"saída do bipe aberta (fecha após {minutos:g} min sem bipe)")
                except Exception as e:  # noqa: BLE001
                    _log(f"saída do bipe não abriu ({e!r})")
                    return False
            self._fila.append(onda)
            if self._timer is not None:
                self._timer.cancel()
            timer = threading.Timer(minutos * 60, lambda: self.fechar(timer))
            timer.daemon = True
            self._timer = timer
            timer.start()
        return True

    def _ativo(self) -> bool:
        try:
            return bool(self._fluxo.active)
        except Exception:  # noqa: BLE001 - o PortAudio pode levantar com o dispositivo inválido: trata como parada
            return False

    def fechar(self, timer=None) -> None:
        """Fecha a saída. Com `timer`, só se ele ainda for o atual: um bipe que chegou enquanto o timer
        disparava já agendou outro, e a saída fica aberta."""
        with self._trava:
            if timer is not None and timer is not self._timer:
                return
            self._fechar()

    def _fechar(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        fluxo, self._fluxo = self._fluxo, None
        self._fila = collections.deque()  # nova fila: o callback em andamento termina na antiga sem IndexError
        if fluxo is not None:
            with contextlib.suppress(Exception):
                fluxo.close()
            _log("saída do bipe fechada")


def bipe(freq: int, ms: int) -> None:
    """Toca o bipe no volume dos ajustes; volume 0 = mudo."""
    volume = ler()["volume"]
    if volume <= 0:
        return
    try:
        import sounddevice as sd

        sd.play(onda_bipe(freq, ms, volume), FREQ_BIPE_TAXA)
    except Exception:  # noqa: BLE001 - sem saída de áudio não é motivo para travar o ditado
        pass


# ---------- microfone ----------
def nome_curto(nome: str) -> str:
    """ "Microfone (2- Realtek(R) Audio)" vira "Realtek"; o cabo virtual é o celular."""
    if re.search(r"cable output|vb-audio", nome, re.I):
        return "Celular"
    dentro = re.search(r"\((.+?)\)?$", nome)
    curto = dentro.group(1) if dentro else nome
    curto = re.sub(r"\((R|TM|C)\)|[®™]", "", curto, flags=re.I)
    curto = re.sub(r"^\d+\s*-\s*", "", " ".join(curto.split()))
    return re.sub(r"(?<=\S) (High Definition )?Audio( Device)?$", "", curto) or "Microfone"


def listar_entradas() -> list[dict]:
    """Dispositivos de entrada sem nome repetido; marca o padrão do sistema."""
    import sounddevice as sd

    try:
        padrao = sd.query_devices(kind="input")["name"]
    except Exception:  # noqa: BLE001
        padrao = ""
    vistos, lista = set(), []
    for d in sd.query_devices():
        if d["max_input_channels"] > 0 and d["name"] not in vistos and _abre_a_16k(d):
            vistos.add(d["name"])
            lista.append({"nome": d["name"], "padrao": d["name"] == padrao})
    return lista


def listar_saidas() -> list[str]:
    """Saídas reais (sem cabo virtual) para "Ouvir o microfone do celular"; só Windows."""
    if not sys.platform.startswith("win"):
        return []
    try:
        import microfone

        return [n for _, n in microfone.saidas_reais()]
    except Exception:  # noqa: BLE001
        return []


def _abre_a_16k(d: dict) -> bool:
    """No Windows, entradas WDM-KS e saídas listadas como entrada não abrem a 16 kHz: ficam fora da lista."""
    import sounddevice as sd

    try:
        sd.check_input_settings(device=d["index"], channels=1, dtype="int16", samplerate=16000)
        return True
    except Exception:  # noqa: BLE001
        return False


def escrever_dispositivos() -> None:
    """Grava `dispositivos.json` para a janela (que é Rust e não enxerga o sounddevice)."""
    try:
        _gravar_json(ARQ_DISPOSITIVOS, {"dispositivos": listar_entradas(), "saidas": listar_saidas()})
    except Exception as e:  # noqa: BLE001
        _log(f"dispositivos: não consegui listar ({e!r})")


def indice_wasapi(nome: str, dispositivos: list[dict], apis: list[dict]) -> int | None:
    """Índice do microfone na WASAPI do Windows, que liga bem mais rápido que a MME (padrão do PortAudio).

    Nome vazio = entrada padrão da WASAPI. A MME corta o nome em 31 caracteres, então o nome salvo pode ser o
    começo do nome WASAPI. None = sem WASAPI ou microfone não achado nela (fica no caminho antigo)."""
    api = next((i for i, a in enumerate(apis) if a.get("name") == "Windows WASAPI"), None)
    if api is None:
        return None
    if not nome:
        padrao = apis[api].get("default_input_device", -1)
        return padrao if padrao is not None and padrao >= 0 else None
    entradas = [(i, d["name"]) for i, d in enumerate(dispositivos)
                if d.get("hostapi") == api and d["max_input_channels"] > 0]
    exato = [i for i, n in entradas if n == nome]
    comeco = [i for i, n in entradas if n.startswith(nome)]
    return (exato or comeco or [None])[0]


def indice_do_microfone(nome: str, dispositivos: list[dict]) -> int | None:
    """Índice do dispositivo de entrada com esse nome; None = padrão do sistema (nome vazio ou sumiu)."""
    if not nome:
        return None
    for i, d in enumerate(dispositivos):
        if d["name"] == nome and d["max_input_channels"] > 0:
            return i
    _log(f"microfone {nome!r} não encontrado, usando o padrão do sistema")
    return None
