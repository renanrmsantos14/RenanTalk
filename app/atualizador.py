"""Atualização automática pelos releases do GitHub (repositório público, sem token).

Descobre o último release pela página de releases (a API só aceita 60 consultas por hora por
rede), compara com app/VERSION, baixa RenanTalk.zip, copia por cima
da pasta do app e instala dependências novas. Quem reinicia o programa é o ditado.
Enquanto isso, o popup animado (renantalk-config --atualizando) mostra o andamento.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

REPO = "renanrmsantos14/RenanTalk"
RELEASES = f"https://github.com/{REPO}/releases"
APP = os.path.dirname(os.path.abspath(__file__))
SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW
def versao_texto() -> str:
    try:
        with open(os.path.join(APP, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return "0.0.0 · dev"


CAB = {"User-Agent": f"renantalk/{versao_texto().split(' ')[0]}"}


def eh_dev() -> bool:
    return "dev" in versao_texto()


def _tupla(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.lstrip("v").split("·")[0].strip().split("."))


def _baixar(url: str, progresso=None) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=CAB), timeout=120) as r:
        total = int(r.headers.get("Content-Length") or 0)
        if not progresso or not total:
            return r.read()
        partes, lido = [], 0
        while bloco := r.read(64 * 1024):
            partes.append(bloco)
            lido += len(bloco)
            progresso(lido / total)
        return b"".join(partes)


def _ultima_versao() -> str:
    """Versão do último release: releases/latest redireciona para releases/tag/vX.Y.Z."""
    with urllib.request.urlopen(urllib.request.Request(f"{RELEASES}/latest", headers=CAB, method="HEAD"), timeout=30) as r:
        final = r.geturl()
    if "/releases/tag/v" not in final:
        raise ValueError(f"página de releases inesperada: {final}")
    return final.rsplit("/v", 1)[1]


def _sem_acesso(e: Exception) -> str:
    """Motivo para mostrar à pessoa quando o GitHub não respondeu; "" se o erro é outro (fica só no log)."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            espera = e.headers.get("Retry-After") or ""
            quando = time.time() + (int(espera) if espera.isdigit() else 3600)
            return f"O GitHub está ocupado. Tente às {time.strftime('%H:%M', time.localtime(quando))}."
        return "O GitHub está fora do ar. Tente mais tarde." if e.code >= 500 else ""
    if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return "Sem conexão com o GitHub. Confira a internet."
    return ""


def _ler(caminho: str) -> str:
    try:
        with open(caminho, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


PACOTE = "RenanTalk.zip" if sys.platform == "win32" else "RenanTalk-linux.zip"
EXE_JANELA = os.path.join(APP, "renantalk-config.exe" if sys.platform == "win32" else "renantalk-config")
_PASTA_DADOS = (os.path.join(os.environ.get("APPDATA", ""), "RenanTalk") if sys.platform == "win32" else
                os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "RenanTalk"))
PEDIDO = os.path.join(_PASTA_DADOS, "reiniciar.pedido")  # a janela pede e o ditado fecha quando estiver livre
SINAL = os.path.join(_PASTA_DADOS, "atualizado.sinal")  # o ditado novo cria quando está pronto; o popup então fecha


class Popup:
    """Janela animada enquanto a atualização é aplicada (renantalk-config --atualizando <versão> <sinal>).

    Recebe as fases por stdin, uma por linha em JSON. Quando o stdin fecha (este processo terminou),
    espera o ditado novo criar SINAL e some; desiste em 2 min. Sem o executável, não faz nada.
    """

    def __init__(self, nova: str | None = None):
        self.proc = None
        if not nova or not os.path.exists(EXE_JANELA):
            return
        try:
            os.remove(SINAL)  # sobra de uma atualização anterior fecharia o popup antes da hora
        except OSError:
            pass
        try:
            self.proc = subprocess.Popen([EXE_JANELA, "--atualizando", nova, SINAL], cwd=APP, stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True,
                                         encoding="utf-8", start_new_session=sys.platform != "win32")
        except OSError:
            self.proc = None

    @property
    def aberto(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def fase(self, fase: str, fracao: float | None = None) -> None:
        if not self.aberto:
            return
        try:
            self.proc.stdin.write(json.dumps({"fase": fase, "fracao": fracao}) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            self.proc = None

    def erro(self) -> None:
        """Mostra que não deu e fecha (o app segue na versão atual)."""
        self.fase("erro")
        if self.proc:
            try:
                self.proc.stdin.close()
            except OSError:
                pass


def sinalizar_pronto() -> None:
    """Chamado pelo ditado novo depois de uma atualização: o popup vê o arquivo e fecha."""
    try:
        os.makedirs(_PASTA_DADOS, exist_ok=True)
        with open(SINAL, "w", encoding="utf-8") as f:
            f.write(versao_texto())
    except OSError:
        pass


def _liberar_executaveis(novos: str) -> None:
    """Executável aberto (a janela ou o popup) não pode ser sobrescrito: tira do caminho.

    Windows: renomeia para .old (apagado no próximo início). Linux: apaga o arquivo (o processo
    aberto continua com o inode antigo); sobrescrever daria "Text file busy".
    """
    for nome in os.listdir(novos):
        destino = os.path.join(APP, nome)
        executavel = nome.endswith(".exe") or nome == "renantalk-config"
        if not executavel or not os.path.isfile(destino):
            continue
        try:
            if sys.platform == "win32":
                os.replace(destino, destino + ".old")
            else:
                os.remove(destino)
        except OSError:
            pass


def _instalar_dependencias(req: str) -> None:
    """pip install do requirements.txt novo; levanta se falhar."""
    if sys.platform == "win32":
        python = os.path.join(os.path.dirname(sys.executable), "python.exe")  # pythonw não roda pip
        comando, opcoes = [python, "-m", "pip", "install", "--user", "-q", "-r", req], {"creationflags": SEM_JANELA}
    else:
        comando, opcoes = [sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "-q",
                           "-r", req], {}
    codigo = subprocess.run(comando, timeout=600, **opcoes).returncode
    if codigo:
        raise RuntimeError(f"pip terminou com erro {codigo}: dependências não instaladas")


def _trocar_arquivos(novos: str) -> None:
    """Põe a versão nova no lugar. Copia tudo para uma pasta ao lado antes de trocar o primeiro arquivo (disco cheio não
    deixa o app pela metade) e troca o VERSION por último: parou no meio, a próxima checagem refaz."""
    preparo = os.path.join(APP, ".nova")
    shutil.rmtree(preparo, ignore_errors=True)
    try:
        shutil.copytree(novos, preparo)
        _liberar_executaveis(novos)
        arquivos = [os.path.relpath(os.path.join(pasta, nome), preparo)
                    for pasta, _, nomes in os.walk(preparo) for nome in nomes]
        for nome in sorted(arquivos, key=lambda n: n == "VERSION"):
            destino = os.path.join(APP, nome)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            os.replace(os.path.join(preparo, nome), destino)
    finally:
        shutil.rmtree(preparo, ignore_errors=True)


def limpar_antigos() -> None:
    """Apaga os .exe.old deixados por uma atualização anterior (chamado ao iniciar)."""
    for nome in os.listdir(APP):
        if nome.endswith(".old"):
            try:
                os.remove(os.path.join(APP, nome))
            except OSError:
                pass


def verificar_e_aplicar(popup: bool = False, antes_do_popup=None) -> tuple[str, str]:
    """Retorna (situação, detalhe). Situação: 'atualizado', 'em_dia', 'dev', 'erro' ou 'sem_acesso' (detalhe para mostrar).

    popup=True abre a janela animada quando há versão nova (antes_do_popup() roda antes, ex.: esperar
    o ditado em andamento). O popup fica aberto até este processo sair e o ditado novo sinalizar.
    """
    global ultimo_popup
    if eh_dev():
        return "dev", "versão de desenvolvimento: atualização automática desligada"
    janela = ultimo_popup = Popup()
    try:
        nova = _ultima_versao()
        if _tupla(nova) <= _tupla(versao_texto()):
            return "em_dia", f"já está na versão mais recente (v{nova})"
        if popup:
            if antes_do_popup:
                antes_do_popup()
            janela = ultimo_popup = Popup(nova)
        janela.fase("baixando", 0.0)
        pacote = _baixar(f"{RELEASES}/download/v{nova}/{PACOTE}", lambda f: janela.fase("baixando", round(f, 3)))
        with tempfile.TemporaryDirectory() as tmp:
            zipfile.ZipFile(io.BytesIO(pacote)).extractall(tmp)
            if not os.path.exists(os.path.join(tmp, "ditado.pyw")):
                janela.erro()
                return "erro", "pacote do release sem ditado.pyw"
            req = os.path.join(tmp, "requirements.txt")
            if (novo := _ler(req)) and novo != _ler(os.path.join(APP, "requirements.txt")):
                janela.fase("dependencias")
                _instalar_dependencias(req)  # antes do código: se falhar, o app segue inteiro na versão atual
            janela.fase("instalando")
            _trocar_arquivos(tmp)
        if sys.platform != "win32":
            bin_cfg = os.path.join(APP, "renantalk-config")
            if os.path.exists(bin_cfg):
                os.chmod(bin_cfg, 0o755)  # o zip não guarda a permissão de execução
        janela.fase("reiniciando")
        return "atualizado", f"v{nova}"
    except Exception as e:  # noqa: BLE001 - sem internet, GitHub fora etc.: tenta de novo mais tarde
        janela.erro()
        motivo = _sem_acesso(e)
        return ("sem_acesso", motivo) if motivo else ("erro", repr(e))


ultimo_popup = Popup()
