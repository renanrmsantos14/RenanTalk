"""Conexões HTTPS reaproveitadas com a Groq: o TLS abre uma vez (no começo da gravação) e serve vários ditados.

Sem isso, cada ditado pagava DNS + TCP + TLS (~100-300 ms) depois de soltar o atalho. Com proxy configurado no
sistema, usa o urllib (que respeita o proxy) e não reaproveita nada.
"""
import email.message
import http.client
import io
import socket
import threading
import time
import urllib.error
import urllib.request

HOST = "api.groq.com"
OCIOSA_S = 50  # a Groq fecha conexão parada há ~60 s; reabrir antes evita o erro na primeira tentativa
REAQUECER_S = 45  # o aquecer() abre outra antes de a pronta vencer, sem buraco entre as duas

# (conexão, time.time() do último uso). Relógio de parede, não monotonic: o monotonic não conta o tempo com o
# computador suspenso, e a conexão fechada pela Groq durante a suspensão pareceria nova ao acordar.
_livres: list[tuple[http.client.HTTPSConnection, float]] = []
_trava = threading.Lock()


def _usa_proxy() -> bool:
    return bool(urllib.request.getproxies().get("https"))


def _nova(timeout: float) -> http.client.HTTPSConnection:
    return http.client.HTTPSConnection(HOST, timeout=timeout)


def _pegar(timeout: float, agora: float) -> http.client.HTTPSConnection:
    with _trava:
        while _livres:
            c, usada = _livres.pop()
            if agora - usada < OCIOSA_S:
                c.timeout = timeout
                if c.sock is not None:
                    c.sock.settimeout(timeout)
                return c
            c.close()
    return _nova(timeout)


def _devolver(c: http.client.HTTPSConnection, agora: float) -> None:
    with _trava:
        _livres.append((c, agora))


def _esvaziar() -> None:
    with _trava:
        velhas = [c for c, _ in _livres]
        _livres.clear()
    for c in velhas:
        c.close()


def aquecer() -> None:
    """Deixa uma conexão aberta e pronta. Chamado em thread no começo da gravação e de tempos em tempos enquanto ela
    dura (ditado longo passa do OCIOSA_S); falha fica quieta."""
    if _usa_proxy():
        return
    agora = time.time()
    with _trava:
        vencidas = [c for c, usada in _livres if agora - usada >= OCIOSA_S]
        _livres[:] = [(c, usada) for c, usada in _livres if agora - usada < OCIOSA_S]
        pronta = any(agora - usada < REAQUECER_S for _, usada in _livres)
    for c in vencidas:  # gravação longa reaquece várias vezes: as vencidas não ficam abertas
        c.close()
    if pronta:
        return
    c = _nova(10)
    try:
        c.connect()
    except OSError:
        c.close()
        return
    _devolver(c, time.time())


def post(caminho: str, corpo: bytes, cabecalhos: dict, timeout: float = 30) -> bytes:
    """POST em https://api.groq.com<caminho>. Devolve o corpo da resposta; status >= 400 levanta HTTPError (como o
    urllib); falha de rede levanta OSError. Conexão reaproveitada que caiu é reaberta uma vez."""
    if _usa_proxy():
        req = urllib.request.Request(f"https://{HOST}{caminho}", data=corpo, headers=cabecalhos)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    for tentativa in range(2):
        # 2ª tentativa sempre em conexão nova: as outras do pool podem ter caído junto
        c = _pegar(timeout, time.time()) if tentativa == 0 else _nova(timeout)
        reaproveitada = c.sock is not None
        try:
            c.request("POST", caminho, body=corpo, headers=cabecalhos)
            r = c.getresponse()
            dados = r.read()
        except TimeoutError:
            c.close()
            raise  # repetir só dobraria a espera
        except (OSError, http.client.HTTPException):
            c.close()
            if reaproveitada and tentativa == 0:
                _esvaziar()
                continue  # conexão parada que a Groq fechou (reset, EOF do TLS, aborto no Windows): tenta numa nova
            raise
        if r.will_close:
            c.close()
        else:
            _devolver(c, time.time())
        if r.status >= 400:
            h = email.message.Message()
            for k, v in r.getheaders():
                h[k] = v
            raise urllib.error.HTTPError(f"https://{HOST}{caminho}", r.status, r.reason, h, io.BytesIO(dados))
        return dados
    raise OSError("conexão com a Groq caiu duas vezes")


def sem_rede(e: BaseException) -> bool:
    """Falha de rede (sem internet, DNS, timeout), não erro da Groq (chave, cota)."""
    if isinstance(e, urllib.error.HTTPError):
        return False
    if isinstance(e, urllib.error.URLError):
        return True
    return isinstance(e, (OSError, socket.timeout, http.client.HTTPException))


def cota(e: BaseException) -> bool:
    return isinstance(e, urllib.error.HTTPError) and e.code == 429


def espera_da_cota(e: BaseException) -> float | None:
    """Segundos que a Groq pede para esperar quando recusa por cota; None se não disse."""
    try:
        return float(e.headers["retry-after"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _esgotou(e: BaseException) -> bool:
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


def passageira(e: BaseException) -> bool:
    """Falha que pode sumir sozinha (rede, tempo esgotado, 5xx da Groq): vale tentar de novo. Chave recusada e cota não
    entram."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code >= 500
    return sem_rede(e)


def motivo(e: BaseException) -> str:
    """O erro em uma frase para a notificação. Nunca leva o conteúdo da resposta."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return "Chave Groq recusada"
        if cota(e):
            return "Cota da Groq esgotada"
        if e.code >= 500:
            return f"Groq fora do ar (erro {e.code})"
        try:
            corpo = e.read()
        except Exception:  # noqa: BLE001 - corpo já lido ou fechado: fica o código
            corpo = b""
        if b"model_decommissioned" in corpo or b"model_not_found" in corpo:
            return "A Groq desligou o modelo de transcrição: atualize o RenanTalk"
        return f"A Groq recusou o pedido (erro {e.code})"
    if _esgotou(e):
        return "A Groq demorou demais para responder"
    if sem_rede(e):
        return "Sem internet"
    return f"Erro inesperado ({type(e).__name__})"
