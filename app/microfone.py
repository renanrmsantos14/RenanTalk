"""Microfone do celular (só Windows): recebe a voz do RenanTalk Android por UDP e toca no VB-CABLE.

Protocolo em docs/features/microfone-pc/protocolo.md: pacote "RTM1" | sessão u32 | seq u32 | AES-256-GCM(PCM s16le
mono 48 kHz, 480 amostras) + tag; confirmação "RTMA" no máximo 1 por segundo. A voz é tratada em voz.py (ruído,
clareza, volume) e vai para "CABLE Input"; o Windows a enxerga como o microfone "CABLE Output".

Ligado, o PC escuta pedidos do celular (e pode chamá-lo), mas a voz só toca depois do Permitir: quem decide é a
`controle.Mesa`, e a saída de som só abre quando a voz liberada chega. Desligado = nenhum socket aberto e nada pesado
importado: cryptography, numpy e sounddevice só entram em `ligar()`.

API para a janela de configurações (processo separado, sem importar este módulo):
- Ligar/desligar: gravar `"microfone_pc": true|false` em `ajustes.json` (PASTA). O ditado (bandeja) confere a cada
  segundo e abre/fecha o receptor. Padrão: false.
- Ouvir neste PC: `"microfone_ouvir": true|false` toca a mesma voz também na saída padrão do Windows (fones/caixas),
  além do VB-CABLE. Padrão: false.
- Estado: ler `microfone_estado.json` (PASTA), gravado a cada mudança:
  `{"estado": "desligado"|"sem_vbcable"|"aguardando"|"recebendo"|"erro", "detalhe": str, "uri": str, "porta": int,
    "qr": str, "nivel": float 0..1 (pico recente da voz, ~6 vezes por segundo enquanto recebe), "desde": float
    (time.time() em que começou a receber; 0 fora disso), "ouvindo": bool, "pid": int, "atualizado": float}`. `uri` e `qr` só vêm preenchidos ligado
  (aguardando/recebendo): o texto do QR e a imagem dele (data URI SVG). Se `pid` não for o de `ditado.pid`, o ditado não está rodando e o estado vale como desligado.
- Parear de novo (troca a chave): `python microfone.py nova-chave`. O ditado percebe a chave nova e reabre o receptor.
- Linha de comando (saída JSON, para a janela em Rust): `python microfone.py estado|uri|nova-chave`.
"""
import base64
import collections
import contextlib
import ctypes
import ipaddress
import json
import os
import secrets
import socket
import struct
import sys
import threading
from array import array
import time

import controle
from comum import PASTA, log

ARQ_CHAVE_MIC = os.path.join(PASTA, "microfone_chave.txt")
ARQ_SESSAO = os.path.join(PASTA, "microfone_sessao.txt")  # "sessão seq" aceitos: barra repetição após reiniciar
ARQ_ESTADO = os.path.join(PASTA, "microfone_estado.json")
ARQ_CELULAR = os.path.join(PASTA, "microfone_celular.json")  # onde o celular pareado escuta: {"ip", "porta"}
AJUSTE = "microfone_pc"
AJUSTE_OUVIR = "microfone_ouvir"
AJUSTE_OUVIR_SAIDA = "microfone_ouvir_saida"  # nome da saída WASAPI; "" = automática
NIVEL_INTERVALO = 0.15  # s entre publicações do nível enquanto recebe
NIVEL_QUEDA = 0.97  # por pacote de 10 ms: o pico cai ~95% em 1 s
PORTA = 47800
TAXA = 48000
AMOSTRAS = 480  # 10 ms por pacote
BYTES_PCM = AMOSTRAS * 2
FILA_MAX = 16  # blocos de 10 ms: cheia, o mais velho sai
FILA_ALVO, FILA_ALVO_MAX = 4, 12  # blocos guardados antes de tocar; sobe quando a rede oscila
FILA_REVISAO = 300  # blocos tocados (3 s) entre as revisões do atraso
PERDA_MAX = 3  # pacotes perdidos seguidos que são disfarçados; mais que isso vira pausa
CABECALHO = struct.Struct(">4sII")
MAGICO, MAGICO_ACK = b"RTM1", b"RTMA"
TAG = 16
ACK_INTERVALO = 1.0
RECEBENDO_S = 1.5  # sem pacote aceito por mais que isso: volta a "aguardando"
SUMIU_S = 10.0  # e por mais que isso o ícone deixa de mostrar "ao vivo"
DISPOSITIVO = "CABLE Input"
REDES_LOCAIS = tuple(ipaddress.ip_network(r) for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                                                       "169.254.0.0/16"))
LINK_VBCABLE = "https://vb-audio.com/Cable/"
ESTADOS = ("desligado", "sem_vbcable", "aguardando", "recebendo", "erro")


MARGEM_SEQ = 200

# ---------- chave, sessão e pareamento ----------
def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode().rstrip("=")


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _gravar(caminho: str, texto: str) -> None:
    """Grava por arquivo temporário + replace: quem lê nunca vê o arquivo pela metade."""
    tmp = f"{caminho}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texto)
    os.replace(tmp, caminho)


def nova_chave() -> bytes:
    chave = secrets.token_bytes(32)
    _gravar(ARQ_CHAVE_MIC, _b64(chave))
    with contextlib.suppress(OSError):
        os.remove(ARQ_SESSAO)
    gravar_celular(None)  # o celular antigo não vale mais
    return chave


def ler_chave() -> bytes:
    """Chave AES-256 do pareamento; cria na primeira vez (ou se o arquivo estiver estragado)."""
    try:
        with open(ARQ_CHAVE_MIC, encoding="utf-8") as f:
            chave = _de_b64(f.read().strip())
        if len(chave) == 32:
            return chave
    except (OSError, ValueError):
        pass
    return nova_chave()


def ler_sessao() -> tuple[int, int]:
    """(sessão, seq) últimos aceitos; (0, -1) se não houver."""
    try:
        with open(ARQ_SESSAO, encoding="utf-8") as f:
            partes = f.read().split()
        return max(0, int(partes[0])), int(partes[1]) if len(partes) > 1 else -1
    except (OSError, ValueError, IndexError):
        return 0, -1


def ler_celular() -> tuple[str, int] | None:
    """Onde o celular pareado escuta pedidos, pelo último OI dele."""
    try:
        with open(ARQ_CELULAR, encoding="utf-8") as f:
            d = json.load(f)
        return str(d["ip"]), int(d["porta"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def gravar_celular(origem) -> None:
    with contextlib.suppress(OSError):
        _gravar(ARQ_CELULAR, json.dumps({"ip": origem[0], "porta": origem[1]} if origem else {}))


def ip_privado(ip: str) -> bool:
    """IPv4 de rede local (RFC 1918 ou link-local); o resto (público, VPN 100.x) não vai para o QR."""
    try:
        endereco = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return any(endereco in rede for rede in REDES_LOCAIS)


def ips_locais() -> list[str]:
    """IPv4 privados desta máquina: o da rota padrão primeiro; 169.254 (sem DHCP) por último."""
    ips = []
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # UDP não envia nada: só descobre a interface de saída
        ips.append(s.getsockname()[0])
    with contextlib.suppress(OSError):
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM):
            ips.append(info[4][0])
    unicos = [ip for ip in dict.fromkeys(ips) if ip_privado(ip)]
    return sorted(unicos, key=lambda ip: ip.startswith("169.254."))


def uri_pareamento(porta: int = PORTA, chave: bytes | None = None, ips: list[str] | None = None) -> str:
    """Texto do QR: renantalk://mic?h=<ipv4>[,<ipv4>...]&p=<porta>&k=<chave base64url sem =>."""
    chave = ler_chave() if chave is None else chave
    ips = [ip for ip in (ips_locais() if ips is None else ips) if ip_privado(ip)]
    return f"renantalk://mic?h={','.join(ips)}&p={porta}&k={_b64(chave)}"


def qr_svg(texto: str) -> str:
    """QR do texto como data URI SVG (preto no branco, para a câmera ler também no tema escuro); "" se não der."""
    try:
        import segno

        return segno.make(texto, error="m").svg_data_uri(scale=4, border=3, dark="#000", light="#fff")
    except Exception as e:  # noqa: BLE001 - segno ausente: o resto do microfone segue funcionando
        log(f"QR do microfone não foi gerado: {e!r}")
        return ""


# ---------- conferência dos pacotes ----------
class Conferidor:
    """Confere e decifra pacotes; guarda sessão e seq aceitos. Sessão nova só vale depois da tag conferir."""

    def __init__(self, chave: bytes, sessao_minima: int = 0, seq_minimo: int = -1) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self.aes = AESGCM(chave)
        self.sessao = sessao_minima  # última sessão aceita (persistida)
        self.seq = seq_minimo  # último seq aceito nesta sessão (persistido); -1 = nenhum

    def abrir(self, pacote: bytes) -> bytes | None:
        """PCM do pacote, ou None se descartado (formato, sessão antiga, repetido ou tag inválida)."""
        if len(pacote) < CABECALHO.size + TAG + 2:
            return None
        magico, sessao, seq = CABECALHO.unpack_from(pacote)
        if magico != MAGICO or sessao < self.sessao or (sessao == self.sessao and seq <= self.seq):
            return None
        cab = pacote[:CABECALHO.size]
        try:
            pcm = self.aes.decrypt(struct.pack(">III", sessao, 0, seq), pacote[CABECALHO.size:], cab)
        except Exception:  # noqa: BLE001 - InvalidTag: chave errada ou pacote adulterado
            return None
        if len(pcm) % 2:
            return None
        self.sessao, self.seq = sessao, seq
        return pcm

    def confirmacao(self) -> bytes:
        """"RTMA" | sessão | seq | tag (GCM de texto vazio; nonce sessão | 1 | seq)."""
        cab = CABECALHO.pack(MAGICO_ACK, self.sessao, self.seq)
        return cab + self.aes.encrypt(struct.pack(">III", self.sessao, 1, self.seq), b"", cab)


def cifrar(chave: bytes, sessao: int, seq: int, pcm: bytes) -> bytes:
    """O que o celular faz: monta um pacote de áudio (usado nos testes e no envio local de prova)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    cab = CABECALHO.pack(MAGICO, sessao, seq)
    return cab + AESGCM(chave).encrypt(struct.pack(">III", sessao, 0, seq), pcm, cab)


# ---------- saída de áudio ----------
class Fila:
    """Blocos PCM a tocar. Guarda alguns antes de começar, para a oscilação do Wi-Fi não cortar a fala.

    Secou: some com a voz em 10 ms (sem estalo) e junta mais blocos antes de voltar. Sobrou por 3 s: tira um bloco
    com emenda, então o atraso não cresce."""

    def __init__(self, maximo: int = FILA_MAX) -> None:
        self.blocos = collections.deque(maxlen=maximo)
        self.resto = b""
        self.alvo = FILA_ALVO
        self.juntando = True
        self.ultimo = bytes(BYTES_PCM)
        self.menor, self.tocados = maximo, 0

    def por(self, pcm: bytes) -> None:
        self.blocos.append(pcm)

    def esvaziar(self) -> None:
        """Com o celular parado. Tocando, não mexe: quem tira é a thread do áudio, e ela esvazia sozinha."""
        if self.juntando:
            self.blocos.clear()

    def limpar(self) -> None:
        """Com a saída fechada: a sobra não pode abrir a próxima fala."""
        self.blocos.clear()
        self.resto, self.juntando = b"", True

    def tirar(self, n_bytes: int) -> bytes:
        """Exatamente n_bytes para o dispositivo; silêncio se faltar áudio."""
        saida = self.resto
        while len(saida) < n_bytes:
            saida += self._proximo()
        self.resto = saida[n_bytes:]
        return saida[:n_bytes]

    def _proximo(self) -> bytes:
        if self.juntando:
            if len(self.blocos) < self.alvo:
                return bytes(BYTES_PCM)
            self.juntando = False
            self.menor, self.tocados = len(self.blocos), 0
            self.ultimo = self.blocos.popleft()
            return _emendar(bytes(BYTES_PCM), self.ultimo)
        if not self.blocos:
            self.juntando = True
            self.alvo = min(self.alvo + 2, FILA_ALVO_MAX)
            # de trás para a frente: começa na amostra em que o bloco anterior acabou
            return _emendar(array("h", self.ultimo)[::-1].tobytes(), bytes(BYTES_PCM))
        self.menor = min(self.menor, len(self.blocos))
        self.tocados += 1
        bloco = self.blocos.popleft()
        if self.tocados >= FILA_REVISAO:
            if self.menor > self.alvo and self.blocos:
                bloco = _emendar(bloco, self.blocos.popleft())
            elif self.alvo > FILA_ALVO:
                self.alvo -= 1
            self.menor, self.tocados = len(self.blocos) + 1, 0
        self.ultimo = bloco
        return bloco


def _emendar(sai: bytes, entra: bytes) -> bytes:
    """Passa de um bloco para o outro ao longo de 10 ms."""
    import numpy as np

    peso = np.arange(AMOSTRAS, dtype=np.float32) / AMOSTRAS
    return (np.frombuffer(sai, "<i2") * (1 - peso) + np.frombuffer(entra, "<i2") * peso).astype("<i2").tobytes()


def achar_vbcable(dispositivos=None, hostapis=None) -> int | None:
    """Índice da saída "CABLE Input": de preferência pela WASAPI (latência baixa), senão a primeira que houver."""
    if dispositivos is None:
        import sounddevice as sd

        dispositivos, hostapis = list(sd.query_devices()), list(sd.query_hostapis())
    achados = [i for i, d in enumerate(dispositivos)
               if DISPOSITIVO.lower() in d["name"].lower() and d["max_output_channels"] > 0]
    for i in achados:
        if hostapis and "wasapi" in hostapis[dispositivos[i]["hostapi"]]["name"].lower():
            return i
    return achados[0] if achados else None


def virtual(nome: str) -> bool:
    """Cabo de áudio virtual (VB-CABLE e afins): tocar nele mandaria a voz de volta para o microfone."""
    n = nome.lower()
    return "vb-audio" in n or "cable" in n


def saidas_reais(dispositivos=None, hostapis=None) -> list[tuple[int, str]]:
    """(índice, nome) das saídas WASAPI que não são cabo virtual: fones, caixas, headset."""
    if dispositivos is None:
        import sounddevice as sd

        dispositivos, hostapis = list(sd.query_devices()), list(sd.query_hostapis())
    wasapi = [n for n, a in enumerate(hostapis or []) if "wasapi" in a["name"].lower()]
    return [(i, d["name"]) for i, d in enumerate(dispositivos)
            if d.get("hostapi") in wasapi and d["max_output_channels"] > 0 and not virtual(d["name"])]


def saida_padrao(nome: str = "", dispositivos=None, hostapis=None) -> int | None:
    """Saída para "Ouvir neste PC": a escolhida pelo nome; senão a padrão do Windows, se não for cabo virtual;
    senão a primeira saída real. None: não há saída real (só cabos)."""
    if dispositivos is None:
        import sounddevice as sd

        dispositivos, hostapis = list(sd.query_devices()), list(sd.query_hostapis())
    reais = saidas_reais(dispositivos, hostapis)
    if nome:
        for i, n in reais:
            if n == nome:
                return i
    indices = [i for i, _ in reais]
    for api in hostapis or []:
        i = api.get("default_output_device", -1)
        if "wasapi" in api["name"].lower() and i in indices:
            return i
    return indices[0] if indices else None


def pico(pcm: bytes) -> float:
    """Pico do bloco PCM s16le, de 0 a 1."""
    a = array("h", pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder != "little":
        a.byteswap()
    return min(1.0, max(max(a, default=0), -min(a, default=0)) / 32768)


class SaidaVBCable:
    """Toca a Fila no CABLE Input (ou noutra saída: `indice`) pelo sounddevice. abrir() levanta erro se não der."""

    def __init__(self, fila: Fila, indice: int) -> None:
        self.fila, self.indice, self.fluxo = fila, indice, None

    def _tocar(self, saida, frames, _tempo, _status) -> None:
        saida[:] = self.fila.tirar(frames * 2)

    def abrir(self) -> None:
        import sounddevice as sd

        if sys.platform == "win32":  # a saída abre numa thread secundária: sem COM o WASAPI não inicia
            ctypes.windll.ole32.CoInitializeEx(None, 0)

        args = dict(samplerate=TAXA, channels=1, dtype="int16", blocksize=AMOSTRAS, callback=self._tocar,
                    device=self.indice, latency="low")
        try:  # WASAPI: o auto_convert deixa o Windows converter se o cabo estiver em outra taxa
            self.fluxo = sd.RawOutputStream(**args, extra_settings=sd.WasapiSettings(auto_convert=True))
        except Exception:  # noqa: BLE001 - não é WASAPI ou recusou: abre sem
            self.fluxo = sd.RawOutputStream(**args)
        self.fluxo.start()

    def fechar(self) -> None:
        if self.fluxo is not None:
            with contextlib.suppress(Exception):
                self.fluxo.close()
            self.fluxo = None


# ---------- receptor ----------
class Receptor:
    """Socket UDP + Conferidor + Fila numa thread. `saida` e `indice` injetáveis nos testes."""

    def __init__(self, chave: bytes, porta: int = PORTA, host: str = "0.0.0.0", saida=None, fila: Fila | None = None,
                 ao_estado=None, ao_nivel=None, mesa: controle.Mesa | None = None) -> None:
        self.chave, self.porta, self.host = chave, porta, host
        self.chave_controle = controle.chave_controle(chave)
        self.ao_nivel = ao_nivel or (lambda nivel: None)
        self.nivel = 0.0
        self.desde = 0.0  # time.time() em que começou a receber
        self.ultimo_nivel = 0.0
        self.escuta: Fila | None = None  # cópia da voz para a saída padrão ("Ouvir neste PC")
        self.fila = fila or Fila()
        self.saida = saida
        self.ao_estado = ao_estado or (lambda estado, detalhe="": None)
        self.sock = None
        self.parar_evt = threading.Event()
        self.thread = None
        self.ultimo_pacote = 0.0
        self.ultima_conf = 0.0
        self.aceitos = 0
        self.estado = "desligado"
        self.voz = None  # voz.Voz, criada em iniciar()
        self.mesa = mesa  # sem mesa (testes), toda sessão autêntica toca
        self.som_aberto = False
        self.de_controle = self.de_audio = None  # de onde veio o último pedido e a última voz
        self.celular, self.celular_hora = ler_celular(), 0

    def _mudar(self, estado: str, detalhe: str = "") -> None:
        if estado != self.estado:
            self.estado = estado
            if estado == "recebendo":
                self.desde = time.time()
            else:
                self.desde, self.nivel = 0.0, 0.0
            self.ao_estado(estado, detalhe)

    def iniciar(self) -> None:
        from voz import Voz

        self.voz = Voz()
        sessao, seq = ler_sessao()
        # o disco atrasa até ~1 s (100 pacotes): a margem impede repetição depois de uma queda
        self.conferidor = Conferidor(self.chave, sessao, seq + MARGEM_SEQ if sessao else seq)
        if self.mesa is not None:
            self.mesa.maior = sessao
        self.sessao_gravada = self.conferidor.sessao
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind((self.host, self.porta))
            self.sock.settimeout(0.5)
            if self.mesa is None:
                self._abrir_som()
        except Exception:
            if self.saida is not None:
                self.saida.fechar()
            self.sock.close()
            self.sock = None
            raise
        self.porta = self.sock.getsockname()[1]  # porta 0 nos testes: a que o sistema deu
        self.parar_evt.clear()
        self.thread = threading.Thread(target=self._laco, name="microfone", daemon=True)
        self.thread.start()
        self._mudar("aguardando")

    def _laco(self) -> None:
        while not self.parar_evt.is_set():
            try:
                pacote, origem = self.sock.recvfrom(2048)
            except socket.timeout:
                pacote = None
            except OSError:
                if self.parar_evt.is_set():
                    return  # socket fechado pelo parar()
                time.sleep(0.05)  # ex.: WSAECONNRESET de ICMP no Windows
                continue
            agora = time.monotonic()
            if pacote is not None:
                if pacote.startswith(controle.MAGICO):
                    self.receber_controle(pacote, origem)
                else:
                    self.receber(pacote, origem, agora)
            if self.mesa is not None:
                self.mesa.passo()
                if agora - self.ultimo_pacote > SUMIU_S:
                    self.mesa.sumiu()
                if self.mesa.permitida and not self.som_aberto:
                    self._abrir_som()
                elif self.som_aberto and not self.mesa.permitida:
                    self._fechar_som()
            if self.estado == "recebendo" and agora - self.ultimo_pacote > RECEBENDO_S:
                self._mudar("aguardando")
                # sobra da fala antiga não pode tocar quando o celular voltar
                for fila in (self.fila, self.escuta):
                    if fila is not None:
                        fila.esvaziar()

    def receber(self, pacote: bytes, origem, agora: float | None = None) -> bool:
        """Confere, trata a voz, põe na fila e confirma (no máximo 1/s). True se aceito."""
        agora = time.monotonic() if agora is None else agora
        sessao, seq = self.conferidor.sessao, self.conferidor.seq
        pcm = self.conferidor.abrir(pacote)
        if pcm is None:
            return False
        if self.mesa is not None:
            self.de_audio = origem
            if not self.mesa.voz(self.conferidor.sessao):
                if self.conferidor.sessao != self.sessao_gravada:  # voz negada também não pode ser repetida depois
                    self._salvar_sessao()
                return False
        faltam = self.conferidor.seq - seq - 1 if self.aceitos and self.conferidor.sessao == sessao else 0
        for _ in range(faltam if faltam <= PERDA_MAX else 0):
            self._por(self.voz.perdido())
        pcm = self.voz.processar(pcm[:BYTES_PCM].ljust(BYTES_PCM, b"\0"))
        self._por(pcm)
        self.aceitos += 1
        self.ultimo_pacote = agora
        self._mudar("recebendo")
        self.nivel = max(pico(pcm), self.nivel * NIVEL_QUEDA)
        if agora - self.ultimo_nivel >= NIVEL_INTERVALO:
            self.ultimo_nivel = agora
            self.ao_nivel(self.nivel)
        if self.conferidor.sessao != self.sessao_gravada:  # sessão nova: grava já
            self._salvar_sessao()
        if agora - self.ultima_conf >= ACK_INTERVALO or self.aceitos == 1:
            self.ultima_conf = agora
            self._salvar_sessao()  # o seq vai ao disco no mesmo ritmo da confirmação (1/s) e no parar()
            with contextlib.suppress(OSError):
                self.sock.sendto(self.conferidor.confirmacao(), origem)
        return True

    def receber_controle(self, pacote: bytes, origem) -> None:
        m = controle.abrir(self.chave_controle, pacote)
        if m is None or self.mesa is None:
            return
        if m.tipo == controle.OI:  # a hora do celular impede que um OI antigo, repetido na rede, troque o endereço
            if m.sessao >= self.celular_hora and (ip_privado(origem[0]) or origem[0] == "127.0.0.1"):
                self.celular_hora = m.sessao
                if origem != self.celular:
                    self.celular = origem
                    gravar_celular(origem)
            return
        if m.tipo == controle.PEDIR and m.sessao > self.mesa.maior:  # repetido de outro endereço não desvia a resposta
            self.de_controle = origem
        self.mesa.receber(m)
        if self.mesa.maior > self.conferidor.sessao:
            self.conferidor.sessao, self.conferidor.seq = self.mesa.maior, -1
            self._salvar_sessao()

    def enviar_controle(self, tipo: int, ident: bytes, sessao: int, motivo: str = "") -> None:
        """Pedido do PC vai para onde o celular escuta; resposta, para quem perguntou; parar, para todos eles."""
        if tipo in (controle.PEDIR, controle.CANCELAR):
            destinos = {self.celular}
        elif tipo == controle.PARAR:
            destinos = {self.de_audio, self.de_controle, self.celular}
        else:
            destinos = {self.de_controle}
        nome = motivo if tipo == controle.RECUSAR else socket.gethostname()
        pacote = controle.montar(self.chave_controle, controle.Mensagem(tipo, controle.PC, ident, sessao, nome))
        # o que encerra um pedido não tem resposta: vai 3 vezes, porque um pacote pode se perder
        vezes = 3 if tipo in (controle.RECUSAR, controle.CANCELAR, controle.PARAR) else 1
        for destino in [*(destinos - {None})] * vezes:
            with contextlib.suppress(OSError, AttributeError):  # rede fora, ou socket já fechado
                self.sock.sendto(pacote, destino)

    def _abrir_som(self) -> None:
        """Na thread do receptor, depois do Permitir (com mesa), ou já no início (sem)."""
        if self.saida is None:
            return
        try:
            self.saida.abrir()
        except Exception as e:  # noqa: BLE001 - dispositivo recusou
            if self.mesa is None:
                raise
            log(f"saída do microfone do celular não abriu: {e!r}")
            self.saida.fechar()
            self.mesa.parar()
            return
        self.som_aberto = True

    def _fechar_som(self) -> None:
        self.saida.fechar()
        self.som_aberto = False
        self.fila.limpar()

    def _por(self, pcm: bytes) -> None:
        self.fila.por(pcm)
        escuta = self.escuta
        if escuta is not None:
            escuta.por(pcm)

    def _salvar_sessao(self) -> None:
        self.sessao_gravada = self.conferidor.sessao
        _gravar_sessao(self.conferidor.sessao, self.conferidor.seq)

    def parar(self) -> None:
        if self.mesa is not None:
            self.mesa.parar()  # o celular também desliga
        self.parar_evt.set()
        if self.sock is not None:
            with contextlib.suppress(OSError):
                self.sock.close()
        if self.thread is not None:
            self.thread.join(timeout=2)
        if self.sock is not None:
            self._salvar_sessao()
        if self.saida is not None:
            self.saida.fechar()
        self.som_aberto = False
        self.sock = self.thread = None
        self._mudar("desligado")


def _gravar_sessao(sessao: int, seq: int) -> None:
    with contextlib.suppress(OSError):
        _gravar(ARQ_SESSAO, f"{sessao} {seq}")


# ---------- controle pelo ditado (bandeja) ----------
_trava = threading.Lock()
_receptor: Receptor | None = None
_escuta: SaidaVBCable | None = None
_escuta_nome = ""
_escuta_falhou = -1e9  # monotonic da última falha ao abrir a escuta: tenta de novo só depois de 30 s
_chave_mtime = None
_tem_cabo = True
mostrar = lambda evento, nome: None  # noqa: E731 - o ditado troca pela tela (celular.py)
_estado = {"estado": "desligado", "detalhe": "", "uri": "", "qr": "", "porta": PORTA, "nivel": 0.0, "desde": 0.0,
           "ouvindo": False}


def _publicar(estado: str, detalhe: str = "", uri: str = "", qr: str = "") -> None:
    aberto = estado in ("aguardando", "recebendo")
    if estado == "aguardando" and not _tem_cabo:
        estado, detalhe, aberto = "sem_vbcable", LINK_VBCABLE, False
    r = _receptor
    _estado.update(estado=estado, detalhe=detalhe, uri=uri if aberto else "", qr=qr if aberto else "",
                   nivel=round(r.nivel, 3) if r and estado == "recebendo" else 0.0,
                   desde=r.desde if r and estado == "recebendo" else 0.0)
    _salvar_estado()


def _publicar_nivel(nivel: float) -> None:
    _estado["nivel"] = round(nivel, 3)
    _salvar_estado()


def _salvar_estado() -> None:
    with contextlib.suppress(OSError):
        _gravar(ARQ_ESTADO, json.dumps(dict(_estado, pid=os.getpid(), atualizado=time.time()), ensure_ascii=False))


def estado() -> dict:
    """Estado deste processo (o que também vai para microfone_estado.json)."""
    return dict(_estado)


def _mtime(caminho: str):
    with contextlib.suppress(OSError):
        return os.stat(caminho).st_mtime_ns
    return None


def ligar(porta: int = PORTA) -> str:
    """Abre o receptor; devolve o estado. Sem VB-CABLE ele escuta do mesmo jeito, para dizer o que falta a quem pedir."""
    global _receptor, _chave_mtime, _tem_cabo
    with _trava:
        if _receptor is not None:
            return _estado["estado"]
        try:
            indice = achar_vbcable()
            _tem_cabo = indice is not None
            chave = ler_chave()
            _chave_mtime = _mtime(ARQ_CHAVE_MIC)
            ips = ips_locais()
            if not ips:
                _publicar("erro", "Nenhum endereço de rede local: conecte o PC ao Wi-Fi ou ao cabo.")
                return "erro"
            uri = uri_pareamento(porta, chave, ips)
            qr = qr_svg(uri)
            fila = Fila()
            mesa = controle.Mesa(lambda *a: r.enviar_controle(*a), lambda *a: mostrar(*a), pode=lambda: indice is not None)
            r = Receptor(chave, porta, fila=fila, saida=None if indice is None else SaidaVBCable(fila, indice),
                         ao_estado=lambda e, d="": _publicar(e, d, uri, qr), ao_nivel=_publicar_nivel, mesa=mesa)
            r.iniciar()
            _receptor = r
            log(f"microfone do celular ligado na porta {porta}")
            return _estado["estado"]
        except Exception as e:  # noqa: BLE001 - porta ocupada, cryptography ausente, dispositivo recusou
            log(f"microfone do celular não ligou: {e!r}")
            _publicar("erro", str(e))
            return "erro"


def _atualizar_qr() -> None:
    """O IP do PC pode mudar (DHCP, troca de rede): refaz o QR sem reabrir o socket."""
    with _trava:
        r = _receptor
        ips = ips_locais()
        if r is None or not ips:
            return
        uri = uri_pareamento(r.porta, r.chave, ips)
        if uri == _estado["uri"] or _estado["estado"] == "sem_vbcable":
            return
        qr = qr_svg(uri)
        r.ao_estado = lambda e, d="": _publicar(e, d, uri, qr)
        _publicar(r.estado, "", uri, qr)


def ouvir(quer: bool, nome_saida: str = "") -> None:
    """Liga/desliga a cópia da voz nos fones/caixas deste PC. Só vale com o receptor ligado. Trocar a saída reabre."""
    global _escuta, _escuta_falhou, _escuta_nome
    with _trava:
        r = _receptor
        if _escuta is not None and quer and nome_saida != _escuta_nome:  # trocou a saída: fecha e reabre já
            if r is not None:
                r.escuta = None
            _escuta.fechar()
            _escuta, _escuta_falhou = None, -1e9
        if quer and r is not None and _escuta is None:
            if time.monotonic() - _escuta_falhou < 30:
                return
            fila = Fila()
            try:
                indice = saida_padrao(nome_saida)
                if indice is None:
                    raise RuntimeError("nenhuma saída de som além do cabo virtual")
                saida = SaidaVBCable(fila, indice)
                saida.abrir()
            except Exception as e:  # noqa: BLE001 - saída padrão ocupada ou recusou
                log(f"ouvir o microfone do celular não abriu: {e!r}")
                _escuta_falhou = time.monotonic()
                _estado["ouvindo"] = False
                _salvar_estado()
                return
            _escuta, _escuta_nome, r.escuta = saida, nome_saida, fila
            log("ouvindo o microfone do celular neste PC")
        elif not (quer and r is not None) and _escuta is not None:
            if r is not None:
                r.escuta = None
            _escuta.fechar()
            _escuta = None
            log("parou de ouvir o microfone do celular")
        else:
            return
        _estado["ouvindo"] = _escuta is not None
        _salvar_estado()


def mesa() -> controle.Mesa | None:
    """Os pedidos do receptor ligado; None desligado."""
    r = _receptor
    return r.mesa if r is not None else None


def desligar() -> None:
    global _receptor
    ouvir(False)
    with _trava:
        r, _receptor = _receptor, None
        if r is not None:
            r.parar()
            log("microfone do celular desligado")
        _publicar("desligado")


def aceitar_pedidos_de_quem_ja_pareou(aj: dict) -> None:
    """Até a v0.0.65 o ajuste só ficava ligado durante o uso. Agora é ele que deixa o celular chamar o PC: liga uma vez para
    quem já usou o celular aqui. Quem desligar depois continua desligado (o arquivo do celular já existe)."""
    if os.path.exists(ARQ_CELULAR):
        return
    if not aj.get(AJUSTE) and os.path.exists(ARQ_SESSAO):
        import ajustes

        ajustes.salvar({AJUSTE: True})
        log("microfone do celular: pronto para receber pedidos")
    gravar_celular(None)


def acompanhar(ler_ajustes, intervalo: float = 1.0) -> None:
    """Laço do ditado: liga/desliga conforme ajustes[AJUSTE]; chave trocada pela janela reabre o receptor.

    Sem VB-CABLE ou com erro, tenta de novo a cada 30 s enquanto o ajuste estiver ligado."""
    _publicar("desligado")  # apaga o estado deixado por uma execução anterior
    with contextlib.suppress(Exception):
        aceitar_pedidos_de_quem_ja_pareou(ler_ajustes())
    ultima_tentativa = ultimo_ip = 0.0
    while True:
        with contextlib.suppress(Exception):
            aj = ler_ajustes()
            quer = bool(aj.get(AJUSTE))
            ligado = _receptor is not None
            if quer and ligado and _mtime(ARQ_CHAVE_MIC) != _chave_mtime:
                desligar()
                ligado = False
            if ligado and not _tem_cabo and time.monotonic() - ultima_tentativa > 30:
                ultima_tentativa = time.monotonic()
                if achar_vbcable() is not None:  # instalado com o app aberto
                    desligar()
                    ligado = False
            if quer and not ligado:
                if _estado["estado"] != "erro" or time.monotonic() - ultima_tentativa > 30:
                    ultima_tentativa = time.monotonic()
                    ligar()
            elif quer and ligado and time.monotonic() - ultimo_ip > 10:
                ultimo_ip = time.monotonic()
                _atualizar_qr()
            elif not quer and (ligado or _estado["estado"] != "desligado"):
                desligar()
            ao_vivo = (m := mesa()) is not None and m.permitida != 0
            ouvir(quer and ao_vivo and bool(aj.get(AJUSTE_OUVIR)), str(aj.get(AJUSTE_OUVIR_SAIDA) or ""))
        time.sleep(intervalo)


def _cli(args: list[str]) -> int:
    cmd = args[0] if args else "estado"
    if cmd == "estado":
        try:
            with open(ARQ_ESTADO, encoding="utf-8") as f:
                print(f.read())
        except OSError:
            print(json.dumps(dict(_estado, pid=0, atualizado=0)))
    elif cmd == "uri":
        print(json.dumps({"uri": uri_pareamento()}))
    elif cmd == "nova-chave":
        nova_chave()
        print(json.dumps({"uri": uri_pareamento()}))
    else:
        print(json.dumps({"erro": f"comando desconhecido: {cmd}"}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
