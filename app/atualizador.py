"""Atualização automática pelos releases do GitHub (repositório público, sem token).

Lê o último release, compara com app/VERSION, baixa RenanTalk.zip, copia por cima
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
import urllib.request
import zipfile

REPO = "renanrmsantos14/RenanTalk"
APP = os.path.dirname(os.path.abspath(__file__))
SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW
def versao_texto() -> str:
    try:
        with open(os.path.join(APP, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return "0.0.0 · dev"


CAB = {"User-Agent": f"renantalk/{versao_texto().split(' ')[0]}", "Accept": "application/vnd.github+json"}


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


def limpar_antigos() -> None:
    """Apaga os .exe.old deixados por uma atualização anterior (chamado ao iniciar)."""
    for nome in os.listdir(APP):
        if nome.endswith(".old"):
            try:
                os.remove(os.path.join(APP, nome))
            except OSError:
                pass


def verificar_e_aplicar(popup: bool = False, antes_do_popup=None) -> tuple[str, str]:
    """Retorna (situação, detalhe). Situação: 'atualizado', 'em_dia', 'dev' ou 'erro'.

    popup=True abre a janela animada quando há versão nova (antes_do_popup() roda antes, ex.: esperar
    o ditado em andamento). O popup fica aberto até este processo sair e o ditado novo sinalizar.
    """
    global ultimo_popup
    if eh_dev():
        return "dev", "versão de desenvolvimento: atualização automática desligada"
    janela = ultimo_popup = Popup()
    try:
        rel = json.loads(_baixar(f"https://api.github.com/repos/{REPO}/releases/latest"))
        nova = rel["tag_name"].lstrip("v")
        if _tupla(nova) <= _tupla(versao_texto()):
            return "em_dia", f"já está na versão mais recente (v{nova})"
        nome = PACOTE
        asset = next((a for a in rel["assets"] if a["name"] == nome), None)
        if not asset:
            return "erro", f"release sem o arquivo {nome}"
        if popup:
            if antes_do_popup:
                antes_do_popup()
            janela = ultimo_popup = Popup(nova)
        janela.fase("baixando", 0.0)
        pacote = _baixar(asset["browser_download_url"], lambda f: janela.fase("baixando", round(f, 3)))
        janela.fase("instalando")
        req_antes = _ler(os.path.join(APP, "requirements.txt"))
        with tempfile.TemporaryDirectory() as tmp:
            zipfile.ZipFile(io.BytesIO(pacote)).extractall(tmp)
            if not os.path.exists(os.path.join(tmp, "ditado.pyw")):
                janela.erro()
                return "erro", "pacote do release sem ditado.pyw"
            _liberar_executaveis(tmp)
            shutil.copytree(tmp, APP, dirs_exist_ok=True)  # .py não fica travado no Windows: dá para sobrescrever
        if sys.platform != "win32":
            bin_cfg = os.path.join(APP, "renantalk-config")
            if os.path.exists(bin_cfg):
                os.chmod(bin_cfg, 0o755)  # o zip não guarda a permissão de execução
        if _ler(os.path.join(APP, "requirements.txt")) != req_antes:
            janela.fase("dependencias")
            req = os.path.join(APP, "requirements.txt")
            if sys.platform == "win32":
                python = os.path.join(os.path.dirname(sys.executable), "python.exe")  # pythonw não roda pip
                subprocess.run([python, "-m", "pip", "install", "--user", "-q", "-r", req],
                               timeout=600, creationflags=SEM_JANELA)
            else:
                subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "-q",
                                "-r", req], timeout=600)
        janela.fase("reiniciando")
        return "atualizado", f"v{nova}"
    except Exception as e:  # noqa: BLE001 - sem internet, GitHub fora etc.: tenta de novo mais tarde
        janela.erro()
        return "erro", repr(e)


ultimo_popup = Popup()
