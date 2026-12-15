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

_livres: list[tuple[http.client.HTTPSConnection, float]] = []  # (conexão, monotonic do último uso)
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


def aquecer() -> None:
    """Deixa uma conexão aberta e pronta. Chamado em thread no começo da gravação; falha fica quieta."""
    if _usa_proxy():
        return
    agora = time.monotonic()
    with _trava:
        if any(agora - usada < OCIOSA_S for _, usada in _livres):
            return
    c = _nova(10)
    try:
        c.connect()
    except OSError:
        c.close()
        return
    _devolver(c, time.monotonic())


def post(caminho: str, corpo: bytes, cabecalhos: dict, timeout: float = 30) -> bytes:
    """POST em https://api.groq.com<caminho>. Devolve o corpo da resposta; status >= 400 levanta HTTPError (como o
    urllib); falha de rede levanta OSError. Conexão reaproveitada que caiu é reaberta uma vez."""
    if _usa_proxy():
        req = urllib.request.Request(f"https://{HOST}{caminho}", data=corpo, headers=cabecalhos)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    for tentativa in range(2):
        c = _pegar(timeout, time.monotonic())
        reaproveitada = c.sock is not None
        try:
            c.request("POST", caminho, body=corpo, headers=cabecalhos)
            r = c.getresponse()
            dados = r.read()
        except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError, http.client.BadStatusLine):
            c.close()
            if reaproveitada and tentativa == 0:
                continue  # a Groq fechou a conexão parada: tenta uma vez numa nova
            raise
        except (OSError, http.client.HTTPException):
            c.close()
            raise
        if r.will_close:
            c.close()
        else:
            _devolver(c, time.monotonic())
        if r.status >= 400:
            h = email.message.Message()
            for k, v in r.getheaders():
                h[k] = v
            raise urllib.error.HTTPError(f"https://{HOST}{caminho}", r.status, r.reason, h, io.BytesIO(dados))
        return dados
    raise OSError("conexão com a Groq caiu duas vezes")


def sem_rede(e: BaseException) -> bool:
    """Falha de rede (sem internet, DNS, timeout), não erro da Groq (chave, cota): só aí vale o modo offline."""
    if isinstance(e, urllib.error.HTTPError):
        return False
    if isinstance(e, urllib.error.URLError):
        return True
    return isinstance(e, (OSError, socket.timeout, http.client.HTTPException))
