"""O que a pessoa vê do microfone do celular no PC: a pergunta na barra, o menu do ícone e a bolinha de "ao vivo"."""
import time

import ajustes
import microfone
from comum import log

RECADOS = {
    "desligado": "Microfone do celular desligado",
    "sumiu": "O celular parou de enviar a voz",
    "recusado": "O celular recusou o pedido",
    "cancelado": "Pedido cancelado",
    "expirou": "Ninguém respondeu ao pedido",
    "nao_achado": "Celular não encontrado. Abra o RenanTalk nele",
    "sem_voz": "O celular não enviou a voz",
    "sem_cabo": "Falta instalar o VB-CABLE neste PC",
}
LIGAR_S = 3.0  # o receptor acompanha o ajuste a cada segundo


class Tela:
    def __init__(self, luz, bandeja) -> None:
        self.luz, self.bandeja = luz, bandeja
        self.desde = 0.0

    def mostrar(self, evento: str, _nome: str = "") -> None:
        """Chamado pela Mesa a cada passo do pedido; nada aqui espera resposta."""
        log(f"microfone do celular: {evento}")
        self.bandeja.marcar(evento == "ligado")
        if evento == "pergunta":
            self.luz.celular("pergunta", "Usar o microfone do celular?")
            if self.luz.faltando:  # sem o programa da barra, responde pelo menu do ícone
                self.bandeja.notificar("O celular quer ser o microfone deste PC. Responda no menu do ícone.")
        elif evento == "espera":
            self.luz.celular("espera", "Chamando o celular…")
        elif evento == "confirme":
            self.luz.celular("espera", "Confirme no celular")
        elif evento == "ligando":
            self.luz.encolher_para(self.bandeja.centro())
        elif evento == "ligado":
            self.desde = time.monotonic()
        elif evento == "fim":
            self.luz.celular("")
        elif evento in RECADOS:
            self.luz.celular("recado", RECADOS[evento])
            if self.luz.faltando:
                self.bandeja.notificar(RECADOS[evento] + ".")

    def responder(self, resposta: str) -> None:
        mesa = microfone.mesa()
        if mesa is None:
            self.luz.celular("")
        elif resposta == "cancelar":
            mesa.parar()
        else:
            mesa.responder(resposta == "permitir")

    def menu(self) -> tuple[str, list]:
        """(linha de estado, itens) para o menu do ícone."""
        mesa = microfone.mesa()
        fase = mesa.fase if mesa else "livre"
        if fase == "perguntando":
            return "O celular quer ser o microfone", [("Permitir", lambda: self.responder("permitir")),
                                                      ("Recusar", lambda: self.responder("recusar"))]
        if fase == "pedindo":
            return "", [("Cancelar pedido ao celular", mesa.parar)]
        if fase in ("ligando", "ligado"):
            minutos = int((time.monotonic() - self.desde) / 60) if fase == "ligado" else 0
            return ("Celular ao vivo" + (f"  ·  {minutos} min" if minutos else ""),
                    [("Parar microfone do celular", mesa.parar)])
        return "", [("Usar microfone do celular", self.pedir)]

    def pedir(self) -> None:
        if not ajustes.ler()[microfone.AJUSTE]:
            ajustes.salvar({microfone.AJUSTE: True})
        fim = time.monotonic() + LIGAR_S
        while (mesa := microfone.mesa()) is None and time.monotonic() < fim:
            time.sleep(0.1)
        if mesa is None or microfone.ler_celular() is None:  # falta parear, ou o app do celular ainda é o antigo
            self.bandeja.abrir_configuracoes("cel")
            self.luz.celular("recado", "Abra o RenanTalk no celular e ligue por lá")
            return
        if not mesa.pode():
            self.mostrar("sem_cabo")
            self.bandeja.abrir_configuracoes("cel")
            return
        mesa.pedir()


def ligar_tela(luz, bandeja) -> Tela:
    tela = Tela(luz, bandeja)
    microfone.mostrar = tela.mostrar
    luz.ao_pedido = tela.responder
    bandeja.celular = tela.menu
    return tela
