"""Pedidos de microfone entre o PC e o celular: quem liga pergunta ao outro lado, e só um clique lá libera a voz.

Formato em docs/features/microfone-pc/protocolo.md ("Controle"). Aqui não há rede nem tela: a `Mesa` recebe mensagens e o
relógio, e devolve o que enviar e o que mostrar pelas funções passadas a ela.
"""
import hashlib
import hmac
import secrets
import struct
import threading
import time
from typing import NamedTuple

MAGICO = b"RTMC"
PC, CELULAR = 0, 1
OI, PEDIR, RECEBIDO, ACEITAR, RECUSAR, CANCELAR, PARAR = range(1, 8)
CORPO = struct.Struct(">BB16sI")  # tipo, origem, id do pedido, sessão; depois vem o nome em UTF-8
NOME_MAX = 32  # bytes
SEM_CABO = "sem_cabo"  # RECUSAR leva o motivo no lugar do nome
REPETE_S = 1.0
VALE_S = 30.0  # sem resposta nesse tempo, o pedido acaba
ACHAR_S = 5.0  # sem RECEBIDO nesse tempo, o celular não está ouvindo
COMECAR_S = 6.0  # do Permitir até a voz chegar
VOLTA_S = 60.0  # a voz que sumiu sem aviso pode voltar sem perguntar por esse tempo
VISTOS = 64


class Mensagem(NamedTuple):
    tipo: int
    origem: int
    ident: bytes
    sessao: int = 0
    nome: str = ""


def chave_controle(chave: bytes) -> bytes:
    """Chave só dos pedidos: assim o nonce aleatório daqui nunca se encontra com o contado do áudio."""
    return hmac.new(chave, b"renantalk-controle", hashlib.sha256).digest()


def _cortar(nome: str) -> bytes:
    return nome.encode("utf-8")[:NOME_MAX].decode("utf-8", "ignore").encode("utf-8")


def montar(chave: bytes, m: Mensagem, nonce: bytes | None = None) -> bytes:
    """"RTMC" | nonce 12 | AES-256-GCM(mensagem) + tag 16. `chave` é a de chave_controle()."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = nonce or secrets.token_bytes(12)
    corpo = CORPO.pack(m.tipo, m.origem, m.ident, m.sessao) + _cortar(m.nome)
    return MAGICO + nonce + AESGCM(chave).encrypt(nonce, corpo, MAGICO)


def abrir(chave: bytes, pacote: bytes, de: int = CELULAR) -> Mensagem | None:
    """A mensagem, ou None: chave errada, pacote estragado ou eco do próprio lado (`de` é o lado que se espera)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not pacote.startswith(MAGICO) or not 16 + CORPO.size + 16 <= len(pacote) <= 16 + CORPO.size + NOME_MAX + 16:
        return None
    try:
        corpo = AESGCM(chave).decrypt(pacote[4:16], pacote[16:], MAGICO)
        tipo, origem, ident, sessao = CORPO.unpack_from(corpo)
        nome = corpo[CORPO.size:].decode("utf-8")
    except Exception:  # noqa: BLE001 - InvalidTag ou nome que não é UTF-8
        return None
    if origem != de or not OI <= tipo <= PARAR:
        return None
    return Mensagem(tipo, origem, ident, sessao, "".join(c for c in nome if c.isprintable()))


class Mesa:
    """O lado do PC de um pedido por vez.

    `enviar(tipo, ident, sessao, nome)` manda ao celular; `mostrar(evento, nome)` conta à tela:
    espera (pedido saiu), confirme (o celular está perguntando), pergunta (o celular pediu), ligando (permitido, falta a voz),
    ligado, desligado, sumiu (a voz parou de chegar), recusado, cancelado, expirou, nao_achado, sem_voz, sem_cabo, e fim
    (a própria pessoa recusou: só sai da tela).
    `pode()` diz se há para onde tocar a voz (VB-CABLE)."""

    def __init__(self, enviar, mostrar, pode=lambda: True, relogio=time.monotonic, maior: int = 0) -> None:
        self.enviar, self.mostrar, self.pode, self.relogio = enviar, mostrar, pode, relogio
        self.trava = threading.RLock()
        self.fase = "livre"  # livre, pedindo (o PC pediu), perguntando (o celular pediu), ligando, ligado
        self.ident, self.sessao, self.nome = b"", 0, ""
        self.inicio = self.ultimo_envio = self.ultima_recusa = 0.0
        self.recebido = False
        self.permitida = 0  # sessão de áudio liberada; 0 = nenhuma
        self.maior = maior  # maior sessão já vista (o receptor guarda em disco): pedido antigo repetido na rede não vale
        self.encerradas: list[int] = []  # recusadas ou paradas: a voz que ainda chegar delas não pergunta de novo
        self.vistos: list[bytes] = []

    # ---------- o que a pessoa faz no PC ----------
    def pedir(self) -> None:
        with self.trava:
            if self.fase != "livre":
                return
            self._abrir("pedindo", secrets.token_bytes(16), 0, "")
            self._mandar(PEDIR)
            self.mostrar("espera", "")

    def responder(self, sim: bool) -> None:
        with self.trava:
            if self.fase != "perguntando":
                return
            if not sim:
                self._mandar(RECUSAR)
                self._fim("fim")
            else:
                self._aceitar()

    def parar(self) -> None:
        """Cancela o pedido ou desliga a voz, conforme a fase. Parado, não faz nada."""
        with self.trava:
            if self.fase == "livre" and not self.permitida:
                return
            if self.fase == "perguntando":
                self.responder(False)
                return
            tipo = CANCELAR if self.fase == "pedindo" else PARAR
            self._mandar(tipo)
            self._fim("cancelado" if tipo == CANCELAR else "desligado")

    # ---------- o que chega do celular ----------
    def receber(self, m: Mensagem) -> None:
        with self.trava:
            if m.tipo == PEDIR:
                self._pedido(m)
            elif m.tipo == PARAR:
                if m.sessao and m.sessao == self.permitida:
                    self._fim("desligado")
            elif m.ident != self.ident or self.fase == "livre":
                return  # resposta a pedido que não existe mais
            elif m.tipo == CANCELAR and self.fase in ("perguntando", "ligando"):
                self._fim("cancelado")
            elif self.fase != "pedindo":
                return
            elif m.tipo == RECEBIDO and not self.recebido:
                self.recebido, self.nome = True, m.nome
                self.mostrar("confirme", m.nome)
            elif m.tipo == RECUSAR:
                self._fim("recusado")
            elif m.tipo == ACEITAR and m.sessao:
                if self.pode():
                    self.nome = m.nome or self.nome
                    self._permitir(m.sessao)
                else:
                    self.sessao = m.sessao
                    self._mandar(PARAR)
                    self._fim("sem_cabo")

    def _pedido(self, m: Mensagem) -> None:
        if m.ident == self.ident and self.fase == "perguntando":
            self._mandar(RECEBIDO)
        elif m.ident == self.ident and self.fase in ("ligando", "ligado"):
            self._mandar(ACEITAR)  # o primeiro se perdeu
        elif m.ident in self.vistos or m.sessao <= self.maior:
            return
        elif self.fase == "pedindo":  # os dois pediram juntos: cada um já disse sim
            self._visto(m.ident)
            self.ident, self.sessao, self.nome, self.maior = m.ident, m.sessao, m.nome, m.sessao
            self._aceitar()
        elif self.fase in ("livre", "ligado", "ligando"):
            if self.permitida:  # o celular religou sem avisar que tinha parado
                self._fim("desligado")
            self.maior = m.sessao
            self._abrir("perguntando", m.ident, m.sessao, m.nome)
            if not self.pode():
                self._sem_cabo()
                return
            self._mandar(RECEBIDO)
            self.mostrar("pergunta", m.nome)

    def voz(self, sessao: int) -> bool:
        """Chegou áudio autêntico dessa sessão: pode tocar? App antigo do celular não pede antes, então o PC pergunta aqui."""
        with self.trava:
            if sessao == self.permitida:
                if self.fase != "ligado":
                    self.fase = "ligado"
                    self.mostrar("ligado", self.nome)
                return True
            if self.fase in ("ligando", "ligado") and sessao > self.permitida:  # o app antigo religou sem avisar
                self._fim("desligado")
            if sessao in self.encerradas:
                if self.relogio() - self.ultima_recusa >= REPETE_S:
                    self.ultima_recusa = self.relogio()
                    self.enviar(PARAR, bytes(16), sessao, "")
            elif self.fase == "livre":
                self.maior = max(self.maior, sessao)
                self._abrir("perguntando", secrets.token_bytes(16), sessao, "")
                if self.pode():
                    self.mostrar("pergunta", "")
                else:
                    self._sem_cabo()
            return False

    def sumiu(self) -> None:
        """A voz parou de chegar sem aviso (Wi-Fi caiu, celular desligou). Se voltar na mesma sessão, não pergunta de novo."""
        with self.trava:
            if self.fase == "ligado":
                self.fase, self.inicio = "livre", self.relogio()
                self.mostrar("sumiu", self.nome)

    def passo(self) -> None:
        """Chamar algumas vezes por segundo: repete o que pode ter se perdido e encerra o que venceu."""
        with self.trava:
            agora = self.relogio()
            espera = agora - self.inicio
            if self.fase == "pedindo":
                if not self.recebido and espera >= ACHAR_S:
                    self._mandar(CANCELAR)
                    self._fim("nao_achado")
                elif espera >= VALE_S:
                    self._mandar(CANCELAR)
                    self._fim("expirou")
                elif not self.recebido and agora - self.ultimo_envio >= REPETE_S:
                    self._mandar(PEDIR)
            elif self.fase == "perguntando" and espera >= VALE_S:
                self._mandar(RECUSAR)
                self._fim("expirou")
            elif self.fase == "livre" and self.permitida and espera >= VOLTA_S:
                self._encerrar(self.permitida)
                self.permitida = 0
            elif self.fase == "ligando" and espera >= COMECAR_S:
                self._mandar(PARAR)
                self._fim("sem_voz")
            elif self.fase == "ligando" and agora - self.ultimo_envio >= REPETE_S:
                self._mandar(ACEITAR)  # até a voz chegar; quem já aceitou ignora

    # ---------- interno ----------
    def _abrir(self, fase: str, ident: bytes, sessao: int, nome: str) -> None:
        self._encerrar(self.permitida)  # a voz que tinha sumido não volta por cima de um pedido novo
        self.permitida = 0
        self.fase, self.ident, self.sessao, self.nome = fase, ident, sessao, nome
        self.inicio, self.recebido = self.relogio(), False
        self._visto(ident)

    def _visto(self, ident: bytes) -> None:
        self.vistos = [*self.vistos, ident][-VISTOS:]

    def _mandar(self, tipo: int, motivo: str = "") -> None:
        self.ultimo_envio = self.relogio()
        self.enviar(tipo, self.ident, self.sessao, motivo)

    def _permitir(self, sessao: int) -> None:
        self.fase, self.sessao, self.permitida, self.inicio = "ligando", sessao, sessao, self.relogio()
        self.mostrar("ligando", self.nome)

    def _aceitar(self) -> None:
        if not self.pode():
            self._sem_cabo()
            return
        self._permitir(self.sessao)
        self._mandar(ACEITAR)

    def _encerrar(self, sessao: int) -> None:
        if sessao:
            self.encerradas = [*self.encerradas, sessao][-VISTOS:]

    def _sem_cabo(self) -> None:
        self._mandar(RECUSAR, SEM_CABO)
        self._fim("sem_cabo")

    def _fim(self, evento: str) -> None:
        self._encerrar(self.sessao)
        self.fase, self.permitida = "livre", 0
        self.mostrar(evento, self.nome)
