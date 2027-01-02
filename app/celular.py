"""O que a pessoa vê do microfone do celular no PC: a pergunta na barra, o menu do ícone e a bolinha de "ao vivo"."""
import queue
import threading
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


class Tela:
    def __init__(self, luz, bandeja) -> None:
        self.luz, self.bandeja = luz, bandeja
        self.desde = 0.0

    def ouvir(self, eventos: queue.SimpleQueue) -> None:
        """Numa thread própria: a Mesa avisa de dentro da rede, que não pode esperar o Windows redesenhar o ícone."""
        while True:
            evento = eventos.get()
            try:
                self.mostrar(evento)
            except Exception as e:  # noqa: BLE001 - um aviso que falha não pode calar os próximos
                log(f"microfone do celular: aviso {evento} falhou ({e!r})")

    def mostrar(self, evento: str) -> None:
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
        if fase in ("ligando", "ligado") or (mesa and mesa.permitida):  # sumiu há pouco: ainda dá para encerrar
            minutos = int((time.monotonic() - self.desde) / 60) if fase == "ligado" else 0
            titulo = "Celular ao vivo" if fase == "ligado" else "Aguardando a voz do celular"
            return (titulo + (f"  ·  {minutos} min" if minutos else ""),
                    [("Parar microfone do celular", mesa.parar)])
        return "", [("Usar microfone do celular", self.pedir)]

    def pedir(self) -> None:
        if not ajustes.ler()[microfone.AJUSTE]:
            ajustes.salvar({microfone.AJUSTE: True})
        microfone.ligar()  # já ligado, não faz nada
        mesa = microfone.mesa()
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
    tela, eventos = Tela(luz, bandeja), queue.SimpleQueue()
    microfone.mostrar = lambda evento, _nome: eventos.put(evento)
    threading.Thread(target=tela.ouvir, args=(eventos,), daemon=True).start()
    luz.ao_pedido = tela.responder
    bandeja.celular = tela.menu
    return tela
