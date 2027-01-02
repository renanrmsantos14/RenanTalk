"""RenanTalk: ditado por voz com Groq (Whisper large-v3), para Windows e Linux (X11).

Segure Ctrl + Win (Ctrl + Super no Linux), fale e solte: o texto é colado onde estiver o cursor.
Logo depois, segure Alt + Win + C e diga a mudança ("troca terça por quarta"): o trecho colado é trocado no lugar.
Ícone na bandeja: configurações, procurar atualização, ver log, sair.
Dados (chave, vocabulário, log): %APPDATA%\\RenanTalk no Windows, ~/.config/RenanTalk no Linux.
"""
import os

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"  # numpy com 1 thread: sem isso reserva ~350 MB para 10 núcleos

import concurrent.futures
import contextlib
import io
import json
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field

import numpy as np
import sounddevice as sd

import ajustes
import atualizador
import audio as som
import corrigir
import escrita
import fila
import historico
import nao_ouvidos
import offline_cli
import pedacos
import rede
import substituicoes
from comum import (ARQ_PID, LIMITE_VOCAB, WINDOWS, cabecalhos_groq, conferir_modelos, esperar, fechar_janela,
                   garantir_atalho_menu, ler_chave, log, prompt_vocabulario)

if WINDOWS:
    import microfone  # leve: cryptography e sounddevice do receptor só entram ao ligar
    import plataforma_windows as plat
else:
    import plataforma_linux as plat

LUZ = plat.Luz()
INTERVALO_ATUALIZACAO = 6 * 3600  # s
CAMINHO = "/openai/v1/audio/transcriptions"
MODELO = "whisper-large-v3"
TAXA = 16000
MINIMO_S = 0.4  # gravações mais curtas são ignoradas (toque acidental)
# Mãos livres: dois toques rápidos no atalho de ditar (ou traduzir) travam a gravação; o próximo toque encerra
TOQUE_S = 0.3  # apertou e soltou em menos que isso: é um toque, não um ditado
DOIS_TOQUES_S = 0.7  # o segundo toque começou até esse tempo depois do primeiro
SEM_FALA = 0.8  # no_speech_prob acima disso: o segmento não é colado
# O que o Whisper escreve quando quase não há fala (aprendeu com legendas de vídeo). O `no_speech_prob` não denuncia essas
# frases (medido: 0,09 a 0,32), então elas só valem com voz de verdade no áudio e com o Whisper confiando no texto.
INVENTADAS = re.compile(r"(muito )?obrigad[oa]( (por assistir|pela atenção|a todos))?|(tchau ?)+|e aí|hã|"
                        r"legendas pela comunidade amara org|inscreva se no canal|"
                        r"thank you( for watching)?|thanks for watching|bye( bye)?|you")
VOZ_DA_FRASE = 0.3  # segundos de voz; falando de verdade, a mais curta ("tchau") tem 0,44
MARGEM_FRASE_S = 0.25  # folga em volta do segmento: os tempos do Whisper são aproximados
FRASE_DUVIDOSA = -0.6  # avg_logprob: falada fica acima de -0,4
FRASE_DUVIDOSA_SEM_VAD = -0.45  # sem a detecção de voz para conferir, só a confiança decide (o mesmo corte do Android)
TEXTO_DUVIDOSO = -1.0  # avg_logprob abaixo disso: o Whisper não confia no próprio texto (corte do Whisper original)
LIMITE_TRAVADO_S = 600  # esqueceu travado: encerra sozinho em 10 min
TECLAS_S = 10  # teclas do atalho apertadas por mais que isso depois da gravação: desiste de colar e avisa
ECO_S = 0.15  # o Ctrl+V do próprio app ainda chega ao listener até esse tempo depois de mandado
VEZ_S = LIMITE_TRAVADO_S + 180  # ditado anterior travado: o seguinte cola mesmo assim
REPETIR_S = 1  # espera antes de tentar a Groq de novo
ESPERA_COTA_S = 8  # a Groq limita pedidos por minuto; até aqui, esperar sai mais rápido que o modelo local
PRESO_S = 1.5  # nenhum modificador apertado de verdade por esse tempo: o "atalho segurado" é um key-up perdido
SEM_VOZ_S = 1.0  # sem voz em gravação mais curta que isso é toque acidental: não avisa
OUVIR_S = 0.5  # de quanto em quanto tempo a barra procura fala no que está sendo gravado
SO_RUIDO_S = 2.5  # gravando há mais que isso sem fala: a barra diz "Não ouço sua voz"
AVISO_S = 300  # a mesma notificação de erro aparece no máximo uma vez nesse tempo

bandeja = None
gravando = False
quadros: list[bytes] = []
inicio = 0.0
outra_tecla = False
tipo = "iniciar"  # atalho que começou o ditado em andamento: "iniciar" (ditar), "traduzir" ou "corrigir"
ultimo: corrigir.Trecho | None = None  # último trecho colado, para corrigir falando; None = esquecido
teclando = False  # o próprio app está mandando teclas (Ctrl+V, Shift+←): não contam como digitação
travado = False  # mãos livres: grava sem segurar o atalho
ultimo_toque = 0.0  # início do último toque curto, para reconhecer o segundo
limite_travado: threading.Timer | None = None  # encerra o mãos livres esquecido
trava = threading.Lock()
trava_teclas = threading.Lock()  # colar, Enter, copiar a seleção e trocar o trecho: um de cada vez
fim_teclas = 0.0  # monotonic do fim da última ação que mandou teclas
vezes = fila.Fila()  # os textos saem na ordem em que foram ditados
avisados: dict[str, float] = {}  # motivo do erro (ou chave do aviso) -> monotonic da última notificação
# Uma thread só para abaixar e restaurar o volume dos outros apps: mantém a ordem, não segura o hook do teclado
# e, no Windows, as sessões de áudio (COM) são usadas na mesma thread em que foram lidas.
fila_volume = concurrent.futures.ThreadPoolExecutor(max_workers=1)
abaixados: list = []
fila_whisper = concurrent.futures.ThreadPoolExecutor(max_workers=4)  # pedaços do ditado longo, em paralelo
fatiador: pedacos.Fatiador | None = None


@dataclass
class Pendente:
    """Ditado que a Groq não transcreveu, para reenviar sem falar de novo. Só em memória, nunca em disco."""
    audio: bytes
    duracao: float
    em_ingles: bool
    desde: float = field(default_factory=time.monotonic)


@dataclass
class NaoOuvido:
    """Último ditado em que o app não achou voz, para reanalisar. `registro` é o áudio guardado por nao_ouvidos."""
    audio: bytes
    duracao: float
    em_ingles: bool
    registro: str | None


pendente: Pendente | None = None  # só o último que falhou
para_copiar = ""  # ditado sem campo de texto, à espera do botão Copiar da barra
nao_ouvido: NaoOuvido | None = None
reenviando = False
reiniciando = False  # a versão nova vai abrir: não começa outro ditado


def abaixar_volume() -> None:
    global abaixados
    a = ajustes.ler()
    if a["abaixar_outros"]:
        abaixados = plat.abaixar_outros(a["volume_outros"] / 100)


def restaurar_volume() -> None:
    global abaixados
    feitos, abaixados = abaixados, []
    if feitos:
        plat.restaurar_outros(feitos)


def sair() -> None:
    with contextlib.suppress(Exception):  # sair no meio do ditado não deixa os outros apps baixos
        fila_volume.submit(restaurar_volume).result(timeout=8)  # a rampa de volta leva SUBIR_S + o tempo de cada chamada
    if WINDOWS:
        with contextlib.suppress(Exception):  # fecha a porta e deixa o estado "desligado" para a janela
            microfone.desligar()
    os._exit(0)


def ao_audio(dados, _frames, _tempo, _status) -> None:
    global ultimo_quadro
    ultimo_quadro = time.monotonic()
    if gravando:
        quadros.append(bytes(dados))
        a = np.frombuffer(dados, np.int16).astype(np.float32)
        LUZ.audio(float(np.sqrt(np.mean(a * a))) / 2500)  # 1 é voz normal; voz alta passa disso


fluxo = None
fluxo_mic = None  # microfone com que o fluxo foi aberto ("" = padrão do sistema)
ultimo_quadro = 0.0  # monotonic do último bloco de áudio: fluxo ligado e sem blocos = microfone morto (suspensão, USB)
VIVO_S = 0.5  # o PortAudio entrega blocos a cada ~10-30 ms; meio segundo sem nenhum é fluxo parado


def garantir_fluxo() -> None:
    """Abre o fluxo no microfone dos ajustes; trocar o microfone recria o fluxo no próximo ditado."""
    global fluxo, fluxo_mic
    mic = ajustes.ler()["microfone"]
    if fluxo is not None and mic == fluxo_mic:
        return
    if fluxo is not None:
        fluxo.close()
        fluxo = None
    if WINDOWS and (rapido := abrir_wasapi(mic)) is not None:
        fluxo, fluxo_mic = rapido, mic
        return
    dispositivo = ajustes.indice_do_microfone(mic, list(sd.query_devices())) if mic else None
    try:
        fluxo, fluxo_mic = abrir(dispositivo), mic
    except Exception as e:  # noqa: BLE001 - dispositivo ocupado ou inválido: cai no padrão
        log(f"microfone {mic!r} não abriu ({e!r}), usando o padrão do sistema")
        fluxo, fluxo_mic = abrir(), None  # None: tenta o escolhido de novo no próximo ditado


def abrir_wasapi(mic: str):
    """Fluxo pela WASAPI com latência baixa: liga em dezenas de ms, contra centenas da MME. O auto_convert deixa o
    Windows converter da taxa do mixer (48 kHz) para 16 kHz. Qualquer falha: None, e o fluxo abre pela MME."""
    try:
        i = ajustes.indice_wasapi(mic, list(sd.query_devices()), list(sd.query_hostapis()))
        if i is None:
            return None
        return sd.RawInputStream(samplerate=TAXA, channels=1, dtype="int16", callback=ao_audio, device=i,
                                 latency="low", extra_settings=sd.WasapiSettings(auto_convert=True))
    except Exception as e:  # noqa: BLE001
        log(f"WASAPI não abriu ({e!r}), usando a MME")
        return None


def abrir(dispositivo=None):
    return sd.RawInputStream(samplerate=TAXA, channels=1, dtype="int16", callback=ao_audio, device=dispositivo)


def fluxo_pronto() -> bool:
    """Fluxo ligado, no microfone dos ajustes e entregando áudio: o ditado pode começar sem ligar nada."""
    return (fluxo is not None and fluxo_mic == ajustes.ler()["microfone"] and fluxo.active
            and time.monotonic() - ultimo_quadro < VIVO_S)


def iniciar_fluxo() -> None:
    """Abre e liga o fluxo. Microfone desligado depois de aberto: descarta o fluxo e tenta o padrão."""
    global fluxo, fluxo_mic
    if fluxo_pronto():
        return  # microfone sempre ligado: nada a fazer, o ditado começa na hora
    if WINDOWS:
        plat.com_na_thread()  # sem COM nesta thread a WASAPI não liga e o microfone cai na MME (centenas de ms)
    if fluxo is not None and fluxo.active and time.monotonic() - ultimo_quadro >= VIVO_S:  # ligado e mudo: recria
        log("microfone ligado sem entregar áudio, reabrindo")
        with contextlib.suppress(Exception):
            fluxo.close()
        fluxo = None
    garantir_fluxo()
    try:
        fluxo.start()
    except Exception as e:  # noqa: BLE001
        log(f"microfone parou de responder ({e!r}), reabrindo no padrão do sistema")
        with contextlib.suppress(Exception):
            fluxo.close()
        fluxo, fluxo_mic = abrir(), None
        fluxo.start()


def falhar(mensagem: str, na_barra: str, estado: str = "erro", botao: bool = False) -> None:
    """Falha no log, com bipe grave, e em poucas palavras na barra."""
    log(mensagem)  # nunca o conteúdo
    if not gravando:  # já começou outro ditado: a barra é dele
        LUZ.definir(estado, texto=na_barra, botao=botao)
    plat.bipe(300, 250)


def avisar(motivo: str, detalhe: str = "", sempre: bool = False, chave: str = "") -> None:
    """Notificação com o motivo do erro: uma por motivo a cada AVISO_S, para não virar uma por ditado. `chave` separa
    casos do mesmo motivo (ex.: outro microfone)."""
    agora = time.monotonic()
    chave = chave or motivo
    if bandeja is None or (not sempre and agora - avisados.get(chave, -AVISO_S) < AVISO_S):
        return
    avisados[chave] = agora
    try:
        bandeja.notificar(f"{motivo}. {detalhe}".strip())
    except Exception as e:  # noqa: BLE001 - sem notificação ficam a luz, o bipe e o log
        log(f"notificação falhou ({type(e).__name__})")


def barra_livre() -> bool:
    """Nenhum outro ditado gravando nem na fila: a barra e o bipe ainda são deste."""
    return not gravando and len(vezes) <= 1


def luz_pronta(texto: str = "") -> None:
    """Terminou: diz o que fez (`texto`) ou só some, a não ser que outro ditado esteja gravando ou na fila (a barra já é
    dele)."""
    if barra_livre():
        LUZ.definir("colado" if texto else "done", texto=texto)


def nome_do_microfone() -> str:
    """O microfone que gravou, como aparece nos ajustes; vazio se não der para saber."""
    try:
        return sd.query_devices(fluxo.device)["name"]
    except Exception:  # noqa: BLE001 - fluxo fechado ou dispositivo que sumiu: o aviso sai sem o nome
        return ""


def nao_ouvi(duracao: float, reenvio: bool = False, audio: bytes = b"", motivo: str = "",
             tipo_atual: str = "iniciar") -> None:
    """Gravou e não achou fala: a barra diz isso todas as vezes, com o botão Reanalisar; a notificação, que traz o
    microfone em uso, sai só de vez em quando.
    No reenvio a pessoa pediu o texto: avisa sempre, e sem o microfone, que pode não ser mais o que gravou.
    Com `audio`, guarda a gravação e deixa pronta para `reanalisar` (menos a instrução do corrigir, que não é texto)."""
    global nao_ouvido
    if duracao < SEM_VOZ_S and not reenvio:
        luz_pronta()
        return
    nome = "" if reenvio else nome_do_microfone()
    if audio:
        registro = nao_ouvidos.guardar(audio, microfone=nome, duracao_s=round(duracao, 1), motivo=motivo, tipo=tipo_atual)
        if tipo_atual != "corrigir":
            nao_ouvido = NaoOuvido(audio, duracao, tipo_atual == "traduzir", registro)
    if barra_livre():  # senão a barra e o bipe são do outro ditado
        falhar("sem voz: nada para colar", "Não achei fala no áudio" if reenvio else "Não ouvi sua voz", "nada",
               botao=bool(audio) and tipo_atual != "corrigir")
    if reenvio:
        avisar("Não ouvi sua voz", "O ditado guardado não tem fala: dite de novo.", sempre=True)
        return
    tentar = "" if tipo_atual == "corrigir" else "Se você falou, use “Reanalisar último áudio” no menu do ícone. "
    avisar("Não ouvi sua voz", (f"Microfone em uso: {nome}. " if nome else "") + tentar
           + "Para trocar: Ajustes › Som › Microfone.",
           chave=f"sem voz: {nome}")  # trocou de microfone e seguiu sem voz: avisa de novo, com o novo


def recusar(motivo: str) -> None:
    falhar(f"corrigir: não trocou ({motivo})", "Não corrigi o texto")


def comecar(tipo_novo: str = "iniciar") -> None:
    global fatiador, gravando, inicio, outra_tecla, tipo
    # o app é conferido depois, fora da thread do teclado (a conexão X do Linux não é thread-safe)
    if tipo_novo == "corrigir" and (motivo := corrigir.bloqueio(ultimo, ultimo and ultimo.app, time.time())):
        recusar(motivo)  # na hora, sem gravar: nada para corrigir
        return
    with trava:
        if gravando or reiniciando:
            return
        quadros.clear()
        outra_tecla, tipo = False, tipo_novo
        inicio = time.time()
        threading.Thread(target=rede.aquecer, daemon=True).start()  # TLS pronto enquanto a pessoa fala
        try:
            iniciar_fluxo()  # com microfone_pronto ligado já está ouvindo e volta na hora
        except Exception as e:  # noqa: BLE001 - sem microfone nenhum: avisa em vez de falhar calado
            falhar(f"erro: nenhum microfone abriu ({e!r})", "Nenhum microfone abriu")
            avisar("Nenhum microfone abriu", "Confira o microfone nas configurações.")
            return
        gravando = True
        fatiador = pedacos.Fatiador(transcrever, fila_whisper) if tipo_novo != "corrigir" else None
        if fatiador:
            threading.Thread(target=fatiar, args=(fatiador, inicio), daemon=True).start()
        threading.Thread(target=vigiar, args=(inicio,), daemon=True).start()
        fila_volume.submit(abaixar_volume)  # dentro da trava: o parar() não enfileira a restauração antes
    plat.bipe(880, 60)  # só depois do microfone ouvindo: falar logo após o bipe não perde nada
    LUZ.definir("rec", tipo_novo == "traduzir", microfone=nome_do_microfone())  # inglês: bandeira dos EUA na barra
    if LUZ.avisa_silencio():  # o detector de voz só trabalha quando há barra para avisar
        threading.Thread(target=escutar_voz, args=(inicio,), daemon=True).start()
    log(f"microfone pronto em {(time.time() - inicio) * 1000:.0f} ms")


def escutar_voz(sessao: float) -> None:
    """Enquanto grava, diz à barra se já há fala, pela mesma detecção que decide no fim. Achou: para de procurar (pausa
    para pensar não vira aviso). Só ruído por SO_RUIDO_S: a barra avisa antes de a pessoa soltar o atalho."""
    escuta, lidos = som.Escuta(), 0
    while True:
        time.sleep(OUVIR_S)
        novos = quadros[lidos:]
        if not (gravando and inicio == sessao):
            return
        lidos += len(novos)
        if escuta.ouvir(b"".join(novos)):
            LUZ.ouviu_voz(True)
            return
        if time.time() - sessao > SO_RUIDO_S:
            LUZ.ouviu_voz(False)


def vigiar(sessao: float) -> None:
    """Encerra a gravação esquecida: o Windows não entrega o key-up de Win+L, da tela do UAC etc., e o atalho ficaria
    "segurado" para sempre. O mãos livres tem limite próprio (parar_travado)."""
    solto_desde = None
    while gravando and inicio == sessao and not travado:
        agora = time.monotonic()
        try:
            apertado = plat.modificador_apertado()
        except Exception:  # noqa: BLE001 - sem saber, vale o limite de tempo
            apertado = True
        solto_desde = None if apertado else solto_desde or agora
        if solto_desde and agora - solto_desde >= PRESO_S:
            parar(sessao, "O atalho ficou preso")
        elif time.time() - sessao > LIMITE_TRAVADO_S:
            parar(sessao, f"A gravação passou de {LIMITE_TRAVADO_S // 60} min")
        time.sleep(0.25)


def fatiar(f: pedacos.Fatiador, comecou: float) -> None:
    """Enquanto este ditado grava, manda os trechos prontos de um ditado longo para o Whisper."""
    while gravando and inicio == comecou:
        time.sleep(1)
        if gravando and inicio == comecou:
            rede.aquecer()  # ditado longo sem pedaço enviado: a conexão do começo já teria vencido
        try:
            f.verificar(b"".join(list(quadros)))
        except Exception as e:  # noqa: BLE001 - sem pedaços o ditado segue inteiro no fim, como antes
            log(f"pedaços: falhou ({e!r})")
            return


def marcar_outra_tecla(qual: str) -> None:
    global outra_tecla
    if teclas_do_app():  # eco do nosso Ctrl+V: não cancela o ditado que acabou de começar
        return
    if not outra_tecla:
        log(f"outra tecla: {qual}")
    outra_tecla = True  # Ctrl+Win+outra tecla = atalho do sistema, não ditado
    esquecer()  # a tecla pode ter chegado ao campo


def esquecer() -> None:
    """Tecla comum apertada: o cursor ou o texto podem ter mudado, o último trecho não é mais corrigível."""
    global ultimo
    if not teclando:
        ultimo = None


def colar(texto: str, app: str, enter: bool = False) -> corrigir.Trecho:
    """Cola (e manda Enter, se pedido) e guarda o trecho para corrigir falando. Sem campo de texto com o foco não manda
    tecla nenhuma: quem chama oferece a cópia."""
    global ultimo
    # antes de teclar(): a leitura pode demorar, e entre a espera do atalho solto e o Ctrl+V não pode caber outro ditado
    if LUZ.oferece_copia() and plat.campo_de_texto() is False:
        ultimo = None
        return corrigir.Trecho(texto, app, time.time(), colou=False, sem_campo=True)
    colado_em = 0.0

    def acao() -> bool:
        nonlocal colado_em
        antes = time.time()
        colou = plat.colar(texto)
        if plat.colado_em >= antes:  # o Ctrl+V saiu: daqui até a volta é só devolver a área de transferência
            colado_em = plat.colado_em
        if colou and enter:  # colagem falha não manda Enter: enviaria o que já estava no campo
            plat.enter()
        return bool(colou)

    colou = teclar(acao)
    trecho = corrigir.Trecho(texto, app, time.time(), colou=bool(colou), colado_em=colado_em)
    ultimo = trecho if colou else None  # não colou: Shift+← apagaria texto do usuário
    return trecho


def oferecer_copia(texto: str) -> None:
    """Nenhum campo de texto com o foco: a barra oferece Copiar, a não ser que já seja de outro ditado."""
    global para_copiar
    log("não colou: nenhum campo de texto com o foco")
    if barra_livre():
        para_copiar = texto.strip()
        LUZ.definir("copiar", texto="Nenhum campo de texto", botao=True)
    else:
        avisar("Um ditado não foi colado: nenhum campo de texto", "O texto está no Histórico do RenanTalk.", sempre=True)
    plat.bipe(300, 150)


def copiar_oferecido() -> None:
    """O clique em Copiar: o ditado vai para a área de transferência e a barra fecha."""
    global para_copiar
    texto, para_copiar = para_copiar, ""
    if not texto:
        return
    with trava_teclas:  # uma colagem em andamento devolveria a área de transferência antiga por cima
        copiou = plat.copiar(texto)
    if copiou:
        log("copiado pela barra")
        luz_pronta("Copiado")
    else:
        falhar("copiar: área de transferência ocupada por outro app", "Não consegui copiar")


def esperar_livre() -> bool:
    """Espera não haver atalho segurado: as nossas teclas cancelariam o ditado novo e, com Win ou Alt apertados, o
    Ctrl+V vira outro atalho. No mãos livres as teclas não cancelam: basta soltar os modificadores.
    False se eles seguirem apertados TECLAS_S depois da gravação."""
    fim = time.monotonic() + TECLAS_S
    while True:
        if gravando and not travado:
            fim = time.monotonic() + TECLAS_S
        elif not plat.modificador_apertado():
            return True
        elif time.monotonic() > fim:
            log("teclas do atalho continuaram apertadas")
            return False
        time.sleep(0.02)


def teclar(acao):
    """Roda uma ação que manda teclas (Ctrl+V, Ctrl+C, Enter), uma por vez e sem atalho segurado, sem que o esquecer()
    as tome por digitação do usuário. None se os modificadores não soltaram (a ação não rodou)."""
    global teclando, fim_teclas
    with trava_teclas:
        if not esperar_livre():
            return None
        teclando = True
        try:
            return acao()
        finally:
            fim_teclas = time.monotonic()
            teclando = False


def teclas_do_app() -> bool:
    return teclando or time.monotonic() - fim_teclas < ECO_S


def soltar() -> None:
    """Atalho solto. O fim do nosso próprio Ctrl+V também chega como "ctrl solto": se o ditado começou bem no meio da
    colagem, só encerra quando a pessoa soltar de verdade."""
    if not (gravando and teclas_do_app()):
        parar()
        return

    sessao = inicio

    def conferir() -> None:
        esperar(lambda: not teclando, 5)
        esperar(lambda: not plat.modificador_apertado(), LIMITE_TRAVADO_S)
        if inicio == sessao:
            parar()

    threading.Thread(target=conferir, daemon=True).start()


def parar_travado(sessao: float) -> None:
    """Limite do mãos livres: encerra o ditado travado que começou em `sessao`, se ainda for ele."""
    if travado and inicio == sessao:
        log("mãos livres: limite de tempo")
        parar()


def guardar_preso(gravado: bytes, tipo_atual: str, duracao: float, motivo: str) -> None:
    """Gravação esquecida: não cola (o cursor já pode estar em outro lugar) e guarda para "Colar último ditado"."""
    if tipo_atual == "corrigir" or not som.tem_voz(gravado, som.trechos_de_fala(gravado)):
        log(f"{motivo}: encerrado, nada para guardar")
        if not gravando:  # já começou outro ditado: a barra é dele
            LUZ.definir("done")
        return
    guardar(gravado, duracao, tipo_atual == "traduzir")
    falhar(f"{motivo}: encerrado sem colar", "Encerrado sem colar")
    avisar(motivo, "O ditado foi encerrado sem colar: use “Colar último ditado” para transcrever.")


def parar(sessao_presa: float | None = None, motivo: str = "") -> None:
    """Atalho solto: transcreve e cola, ou trava no mãos livres. Com `sessao_presa` (vigiar), encerra só aquela
    gravação e não cola."""
    global gravando, travado, ultimo_toque, limite_travado
    soltou = time.time()  # antes de parar o microfone: essa espera também é de quem soltou o atalho
    marcas: dict = {}
    with trava:
        if not gravando or (sessao_presa is not None and (inicio != sessao_presa or travado)):
            return
        travou = False
        if travado:
            travado = False  # o toque que encerra o mãos livres: segue o ditado normal
            if limite_travado:
                limite_travado.cancel()
        elif not motivo and tipo in ("iniciar", "traduzir") and not outra_tecla and time.time() - inicio < TOQUE_S:
            # com outra tecla (Ctrl+Win+→ duas vezes troca de área de trabalho) não é toque: não trava
            if inicio - ultimo_toque < DOIS_TOQUES_S:
                travado = travou = True
                ultimo_toque = 0.0
            else:
                ultimo_toque = inicio
        if travou:
            sessao = inicio
        else:
            gravando = False
            tipo_atual, comecou = tipo, inicio  # lidos na trava: um comecar() logo depois não troca este ditado
            f, cancelado = fatiador, outra_tecla
            gravado = b"".join(quadros)
            vez = vezes.entrar()
            if not ajustes.ler()["microfone_pronto"]:
                try:
                    fluxo.stop()  # sempre ligado: o fluxo segue rodando, só para de guardar (gravando = False)
                except Exception as e:  # noqa: BLE001 - microfone desconectado no meio: o que já foi gravado segue
                    log(f"microfone não parou ({type(e).__name__})")
            marcas["parar_fluxo"] = time.time()
            fila_volume.submit(restaurar_volume)
    if travou:  # segue gravando; o próximo toque no atalho encerra
        log("mãos livres: travado")
        plat.bipe(1100, 60)
        limite_travado = threading.Timer(LIMITE_TRAVADO_S, parar_travado, (sessao,))
        limite_travado.daemon = True
        limite_travado.start()
        return
    duracao = soltou - comecou
    log(f"gravou {duracao:.1f}s, outra_tecla={cancelado}")
    if cancelado or duracao < MINIMO_S:
        vezes.sair(vez)
        if f:
            f.cancelar()
        LUZ.definir("done")
        return
    if motivo:
        if f:
            f.cancelar()
        try:
            guardar_preso(gravado, tipo_atual, duracao, motivo)
        finally:
            vezes.sair(vez)
        return
    # responde já: a espera do fatiador e o VAD crescem com o ditado e pareciam gravação que não parava
    if not gravando:  # já começou outro ditado: a luz é dele
        LUZ.definir("proc", tipo_atual == "traduzir")
    plat.bipe(660, 60)
    # VAD e espera do fatiador fora da thread do teclado: no Windows, o gancho de teclado travado atrasa todas as teclas
    threading.Thread(target=processar, args=(gravado, f, tipo_atual, comecou, soltou, duracao, vez, marcas),
                     daemon=True).start()


def processar(gravado: bytes, f, tipo_atual: str, comecou: float, soltou: float, duracao: float, vez: object,
              marcas: dict) -> None:
    try:
        encaminhar(gravado, f, tipo_atual, comecou, soltou, duracao, vez, marcas)
    except Exception as e:  # noqa: BLE001 - falha antes de transcrever (VAD, corte): avisa e guarda o áudio
        nao_transcrito(e, gravado if tipo_atual != "corrigir" else b"", duracao, tipo_atual == "traduzir")
    finally:
        vezes.sair(vez)


def encaminhar(gravado: bytes, f, tipo_atual: str, comecou: float, soltou: float, duracao: float, vez: object,
               marcas: dict) -> None:
    if f:
        f.fechar()  # espera um corte em andamento; depois disso o fatiador não corta mais
    resto = f.resto(gravado) if f else gravado
    trechos = som.trechos_de_fala(resto)
    marcas["voz"] = time.time()
    if not (f and f.pedacos) and not som.tem_voz(resto, trechos):
        log("ignorado: sem voz")  # o Whisper inventa texto quando recebe silêncio
        if not gravando and len(vezes) > 1:  # este acabou aqui; a barra volta ao que ainda está na fila
            LUZ.definir("proc")
        nao_ouvi(duracao, audio=gravado, motivo="a detecção não achou voz", tipo_atual=tipo_atual)
        return
    if tipo_atual == "corrigir":
        alvo, args = corrigir_falando, (som.aparar(gravado, trechos), comecou, vez)
    else:
        alvo, args = transcrever_e_colar, (gravado, duracao, tipo_atual == "traduzir", f, trechos, soltou, vez, False, marcas)
    alvo(*args)


def multipart(campos: dict, arquivo: bytes, nome: str, mime: str) -> tuple[bytes, str]:
    limite = uuid.uuid4().hex
    corpo = io.BytesIO()
    for chave, valor in campos.items():
        corpo.write(f'--{limite}\r\nContent-Disposition: form-data; name="{chave}"\r\n\r\n{valor}\r\n'.encode())
    corpo.write(f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="{nome}"\r\n'
                f"Content-Type: {mime}\r\n\r\n".encode())
    corpo.write(arquivo)
    corpo.write(f"\r\n--{limite}--\r\n".encode())
    return corpo.getvalue(), limite


def prompt(contexto: str = "") -> str:
    """Vocabulário (para o Whisper grafar certo; relido a cada ditado) e, no fim, o texto do pedaço anterior."""
    vocab = prompt_vocabulario()
    if not contexto:
        return vocab
    cabe = LIMITE_VOCAB - len(contexto) - 1
    if len(vocab) > cabe:  # o contexto do pedaço anterior vale mais que o fim do vocabulário
        vocab = vocab[:max(0, cabe)].rpartition(", ")[0]
    return f"{vocab} {contexto}".strip()


def transcrever(pcm: bytes, contexto: str = "", info: dict | None = None, reanalise: bool = False) -> str:
    """Whisper da Groq, com uma nova tentativa em falha passageira; sem internet, sem cota ou com a Groq fora do ar, o
    modelo local. `info` recebe formato, bytes, se tentou de novo e se foi offline, para a linha de tempos."""
    info = {} if info is None else info
    arquivo, nome, mime = som.codificar(pcm)  # FLAC: ~40% menos bytes para subir
    info.update(formato=nome.rpartition(".")[2], bytes=info.get("bytes", 0) + len(arquivo))
    campos = {"model": MODELO, "temperature": "0", "response_format": "verbose_json"}  # traz os segmentos
    if (idioma := ajustes.ler()["idioma"]) != "auto":  # automático: sem `language`, o Whisper detecta
        campos["language"] = idioma
    if texto_prompt := prompt(contexto):
        campos["prompt"] = texto_prompt
    corpo, limite = multipart(campos, arquivo, nome, mime)
    for tentativa in range(2):
        try:
            resposta = rede.post(CAMINHO, corpo, cabecalhos_groq(f"multipart/form-data; boundary={limite}"))
            break
        except Exception as e:
            cota = rede.cota(e)
            if not cota and not rede.passageira(e):
                raise  # chave recusada: repetir não resolve, e o modelo local esconderia o problema
            offline = idioma != "en" and som.offline_pronto()  # o modelo local só entende português
            if cota:
                espera = rede.espera_da_cota(e)
            else:  # sem rede e com o offline: não gasta a espera
                espera = None if offline and rede.sem_rede(e) else REPETIR_S
            if tentativa == 0 and espera is not None and 0 <= espera <= ESPERA_COTA_S:
                log(f"{rede.motivo(e)}: tentando de novo em {espera:.0f} s")
                info["repetiu"] = True
                time.sleep(espera)
                continue
            if not offline:
                raise
            log(f"{rede.motivo(e)}: transcrevendo offline")
            try:
                texto = som.transcrever_offline(pcm)
            except Exception as local:  # noqa: BLE001 - modelo corrompido ou sherpa-onnx antigo: vale o erro da Groq
                log(f"modelo local falhou ({local!r})")
                raise e from None
            if not texto and idioma == "auto":  # outra língua sai vazia: o áudio fica guardado para reenviar à Groq
                log("modelo local não entendeu o áudio")
                raise
            info["offline"] = True
            return texto  # o TinyASR não inventa no silêncio: devolve vazio
    return texto_ouvido(json.loads(resposta), reanalise, pcm)


def inventada(segmento: dict, pcm: bytes, reanalise: bool = False) -> bool:
    """Só pontuação, ou uma frase que o Whisper inventa e o áudio daquele segmento não sustenta. Na reanálise a detecção
    de voz já errou com esse áudio: não é consultada."""
    frase = " ".join(re.findall(r"\w+", segmento["text"].lower()))
    confianca = segmento.get("avg_logprob", 0.0)
    if not INVENTADAS.fullmatch(frase):
        return not frase
    if confianca < FRASE_DUVIDOSA:
        return True
    voz = None if reanalise else som.segundos_de_voz(pcm, segmento.get("start", 0.0) - MARGEM_FRASE_S,
                                                    segmento.get("end", float("inf")) + MARGEM_FRASE_S)
    return confianca < FRASE_DUVIDOSA_SEM_VAD if voz is None else voz < VOZ_DA_FRASE


def texto_ouvido(resposta: dict, reanalise: bool = False, pcm: bytes = b"") -> str:
    """O texto sem os segmentos que o próprio Whisper marca como provável silêncio (é onde ele inventa frases). Na
    reanálise a pessoa garante que falou: só sai o segmento em que ele também não confia no texto."""
    segmentos = resposta.get("segments") or []
    ficam = [s for s in segmentos if s.get("no_speech_prob", 0) <= SEM_FALA
             or (reanalise and s.get("avg_logprob", -9) > TEXTO_DUVIDOSO)]
    ouvidos = [s for s in ficam if not inventada(s, pcm, reanalise)]
    if len(ouvidos) == len(segmentos):  # nada a descartar (ou resposta sem segmentos): o texto como veio
        return resposta["text"].strip()
    log(f"descartado(s) {len(segmentos) - len(ouvidos)} de {len(segmentos)} segmento(s) sem fala")
    return "".join(s["text"] for s in ouvidos).strip()


def guardar(audio: bytes, duracao: float, em_ingles: bool, reenvio: bool = False) -> None:
    global pendente
    with trava:
        if reenvio and pendente:  # no reenvio, um ditado que falhou depois é o mais recente
            return
        if pendente:
            log("ditado pendente anterior descartado: só o último fica guardado")
        pendente = Pendente(audio, duracao, em_ingles)


def nao_transcrito(e: Exception, audio: bytes, duracao: float, em_ingles: bool, reenvio: bool = False,
                   reanalise: NaoOuvido | None = None) -> None:
    """O ditado não virou texto: guarda o áudio em memória para reenviar e diz o motivo. A reanálise que falhou volta
    para "Reanalisar último áudio": pelo reenvio comum, a detecção recusaria o áudio de novo."""
    global nao_ouvido
    if audio and reanalise:
        with trava:
            nao_ouvido = nao_ouvido or reanalise  # um "não ouvi" que veio depois é o mais recente
        falhar(f"erro: {e!r}", rede.motivo(e))
        avisar(rede.motivo(e), "O áudio continua guardado: use “Reanalisar último áudio” para tentar de novo.", sempre=True)
        return
    if audio:
        guardar(audio, duracao, em_ingles, reenvio)
    falhar(f"erro: {e!r}", rede.motivo(e))
    avisar(rede.motivo(e), "O último ditado ficou guardado: use “Colar último ditado” para reenviar." if audio else "",
           sempre=reenvio)


def transcrever_e_colar(audio: bytes, duracao: float = 0.0, em_ingles: bool = False,
                        f: pedacos.Fatiador | None = None, trechos=None, soltou: float | None = None,
                        vez: object | None = None, reenvio: bool = False, marcas: dict | None = None,
                        reanalise: NaoOuvido | None = None) -> None:
    soltou = soltou or time.time()
    vez = vez or vezes.entrar()
    info: dict = {}
    marcas = {} if marcas is None else marcas  # parar() já marcou a parada do microfone
    entregue = False  # já mexeu no campo: reenviar colaria duas vezes
    try:
        if reanalise:
            texto = transcrever(audio, info=info, reanalise=True)  # inteiro, sem passar pela detecção que errou
            nao_ouvidos.anotar(reanalise.registro, "virou texto" if texto else "sem fala")
        elif f:
            texto = f.concluir(audio, trechos, info)  # os pedaços já enviados usam este mesmo transcrever()
        else:
            texto = transcrever(som.aparar(audio, trechos), info=info)
        marcas["whisper"] = time.time()
        log(f"transcrito {len(texto)} caracteres")
        if not vezes.esperar(vez, VEZ_S):
            log("o ditado anterior não terminou: colando fora da ordem")
        colado = None
        if texto:
            a = ajustes.ler()
            app = plat.app_ativo()  # com o foco na janela de destino: escolhe o modo; nunca levanta
            resto, enter = substituicoes.separar_enter(texto, a["comandos"])  # "…, aperta enter": cola e manda Enter
            try:
                final = substituicoes.aplicar(resto, a["comandos"])
            except Exception as e:  # noqa: BLE001 - regra ou comando com defeito não pode perder o ditado: cola como veio
                log(f"substituições falharam ({type(e).__name__})")
                final = resto
            pedido = "ingles" if em_ingles else escrita.modo_para(app, a)
            final, modo = escrita.aplicar(final, pedido) if final.strip() else (final, pedido)  # nunca levanta
            marcas["ia"] = time.time()
            if final.strip():
                colado = colar(final if enter else final + " ", app, enter)  # com Enter, sem o espaço no fim da mensagem
                entregue = True
            if colado and colado.colado_em:
                marcas.update(colar=colado.colado_em, devolver=time.time())
            else:
                marcas["colar"] = time.time()
            if enter and not resto.strip():  # só "aperta enter": manda o Enter sozinho
                teclar(plat.enter)
            if modo != pedido and pedido in escrita.INSTRUCOES:  # a IA falhou: bipe grave
                plat.bipe(300, 150)
        if colado and colado.sem_campo:
            oferecer_copia(final)
        elif colado and not colado.colou:
            falhar("não colou: teclas do atalho apertadas ou área de transferência ocupada", "Não consegui colar")
            avisar("Não consegui colar o ditado", "Use “Colar último ditado” para colar de novo.")
        elif not texto:  # o Whisper não achou fala, ou só devolveu a frase que inventa no silêncio
            nao_ouvi(duracao, reenvio, b"" if reanalise else audio, "a transcrição veio vazia",
                     "traduzir" if em_ingles else "iniciar")
        else:
            luz_pronta("Colado" if colado else "")  # antes de gravar: banco travado ou recálculo das sugestões não atrasam a luz
        if colado:
            colado.id = historico.gravar(final, app=app, modo=modo, idioma=a["idioma"], duracao_s=duracao,
                                         original=texto)  # nunca levanta
    except Exception as e:  # noqa: BLE001 - qualquer falha vira log, luz vermelha, bipe grave e notificação
        info["erro"] = type(e).__name__
        nao_transcrito(e, b"" if entregue else audio, duracao, em_ingles, reenvio, reanalise)
    finally:
        vezes.sair(vez)
        log(linha_tempos(duracao, soltou, marcas, info))


def linha_tempos(duracao: float, soltou: float, marcas: dict, info: dict) -> str:
    """`tempos: gravar=4.2s parar_fluxo=20ms voz=90ms whisper=610ms ia=380ms colar=45ms total=1145ms devolver=300ms
    formato=flac bytes=81234`: a espera depois de soltar o atalho, etapa por etapa, para comparar versões pelo log.
    `total` vai até o texto colar; `devolver` (a área de transferência volta ao que era) vem depois e fica de fora."""
    partes, antes = [f"gravar={duracao:.1f}s"], soltou
    for etapa in ("parar_fluxo", "voz", "whisper", "ia", "colar"):
        if etapa in marcas:
            partes.append(f"{etapa}={(marcas[etapa] - antes) * 1000:.0f}ms")
            antes = marcas[etapa]
    partes.append(f"total={(antes - soltou) * 1000:.0f}ms")
    if "devolver" in marcas:
        partes.append(f"devolver={(marcas['devolver'] - antes) * 1000:.0f}ms")
    partes += [f"{k}={v}" for k, v in info.items() if v not in (None, False)]
    return "tempos: " + " ".join(partes)


def trocar_trecho(audio: bytes, quando: float, vez: object) -> str | None:
    """Corrigir falando: aplica a instrução falada ao último trecho e o troca no campo. Devolve o motivo de não ter
    trocado (o campo fica intacto) ou None. `quando` é a hora em que o atalho foi apertado."""
    global ultimo
    trecho = ultimo
    if motivo := corrigir.bloqueio(trecho, plat.app_ativo(), quando):  # antes do Whisper: não gasta à toa
        return motivo
    instrucao = transcrever(audio)
    if not instrucao:
        return "instrução vazia"
    anterior = trecho.texto.strip()
    antes, _, depois = trecho.texto.partition(anterior)  # quebra de linha ("nova linha") e espaço das pontas ficam
    novo = escrita.corrigir(anterior, instrucao)  # nunca levanta
    if novo is None:
        return "a IA falhou"
    if novo == anterior:
        return "a IA devolveu o mesmo texto"
    vezes.esperar(vez, VEZ_S)
    if not esperar(lambda: not plat.modificador_apertado(), 2):  # com Win/Shift apertados, Shift+← vira outro atalho
        return "as teclas do atalho continuaram apertadas"
    texto = antes + novo + depois
    mudou = False

    def trocar() -> bool:
        nonlocal mudou  # conferido já com a trava das teclas: a espera por ela pode ter sido longa
        mudou = ultimo is not trecho or plat.app_ativo() != trecho.app  # digitou, colou ou trocou de janela
        return not mudou and plat.substituir(corrigir.teclas(trecho.texto), texto)

    trocou = teclar(trocar)
    if trocou is None:
        return "as teclas do atalho continuaram apertadas"
    if mudou:
        return "o campo mudou durante a correção"
    if not trocou:
        ultimo = None
        return "área de transferência ocupada (o trecho pode ter ficado selecionado)"
    ultimo = corrigir.Trecho(texto, trecho.app, time.time(), trecho.id)  # dá para corrigir de novo
    if trecho.id is not None:  # colar último e o histórico seguem o texto que ficou no campo
        try:
            historico.editar(trecho.id, novo)
        except Exception as e:  # noqa: BLE001 - o campo já foi trocado: histórico desatualizado não vira luz vermelha
            log(f"corrigir: histórico não atualizou ({type(e).__name__})")
    return None


def corrigir_falando(audio: bytes, quando: float, vez: object | None = None) -> None:
    vez = vez or vezes.entrar()
    try:
        motivo = trocar_trecho(audio, quando, vez)
    except Exception as e:  # noqa: BLE001 - Whisper fora do ar e afins: o campo não foi tocado
        motivo = f"erro {type(e).__name__}"
        avisar(rede.motivo(e), "A correção não foi aplicada.")
    finally:
        vezes.sair(vez)
    if motivo:
        recusar(motivo)
    else:
        log("corrigir: trocado")
        luz_pronta("Corrigido")


def reenviar() -> bool:
    """Transcreve e cola o ditado que falhou, sem falar de novo. False se não há nenhum guardado."""
    global pendente, reenviando
    with trava:
        if reenviando:  # segundo aperto enquanto o primeiro ainda transcreve
            return True
        p, pendente = pendente, None
        if p is None:
            return False
        reenviando = True
    try:
        log(f"reenviando o ditado que falhou ({p.duracao:.1f}s)")
        if not gravando:  # já começou outro ditado: a barra é dele
            LUZ.definir("proc", p.em_ingles)
        transcrever_e_colar(p.audio, p.duracao, p.em_ingles, trechos=som.trechos_de_fala(p.audio), reenvio=True)
    finally:
        reenviando = False
    return True


def reanalisar(atraso: float = 0.0) -> None:
    """Manda de novo, inteiro e direto para a transcrição, o último áudio em que o app não achou voz."""
    def fazer() -> None:
        global nao_ouvido, reenviando
        if atraso:
            time.sleep(atraso)
        with trava:
            ocupado = gravando or reiniciando or reenviando
            if not ocupado:
                n, nao_ouvido = nao_ouvido, None
                reenviando = n is not None
        if ocupado:  # o áudio continua guardado
            log("reanalisar: ocupado com outro ditado")
            avisar("Ainda não dá para reanalisar", "Espere o ditado em andamento terminar e use “Reanalisar último áudio”.",
                   sempre=True)
            return
        if n is None:
            avisar("Nada para reanalisar", "Nenhum ditado ficou sem voz desde que o RenanTalk abriu.", sempre=True)
            return
        try:
            log(f"reanalisando o áudio sem voz ({n.duracao:.1f}s)")
            if not gravando:  # já começou outro ditado: a luz é dele
                LUZ.definir("proc", n.em_ingles)
            transcrever_e_colar(n.audio, n.duracao, n.em_ingles, reenvio=True, reanalise=n)
        finally:
            reenviando = False

    threading.Thread(target=fazer, daemon=True).start()


def colar_ultimo(atraso: float = 0.0) -> None:
    """Reenvia o ditado que falhou, se houver; senão cola o texto do mais recente (já corrigido). Histórico vazio:
    bipe grave e nada colado.

    `atraso` deixa o menu da bandeja fechar e o foco voltar para a janela anterior antes do Ctrl+V."""
    inicio = time.time()

    def fazer() -> None:
        vez = None
        try:
            if gravando or reiniciando:
                return
            if atraso:
                time.sleep(atraso)
            if reenviar():
                return
            vez = vezes.entrar()  # na fila: uma atualização não reinicia o app no meio da colagem
            itens = historico.listar(limite=1)
            if not itens:
                log("colar último: histórico vazio")
                plat.bipe(300, 150)
                return
            trecho = colar(itens[0]["texto"] + " ", plat.app_ativo())
            trecho.id = itens[0].get("id")
            if trecho.colou:
                log(f"colar último: colado em {(trecho.colado_em or time.time()) - inicio:.2f}s")
                luz_pronta("Colado")
            elif trecho.sem_campo:
                oferecer_copia(itens[0]["texto"])
            else:
                falhar("colar último: não colou", "Não consegui colar")
        except Exception as e:  # noqa: BLE001 - nunca derruba o app; o motivo vai ao log
            log(f"colar último: falhou ({type(e).__name__})")
            plat.bipe(300, 150)
        finally:
            vezes.sair(vez)

    threading.Thread(target=fazer, daemon=True).start()


def reiniciar() -> None:
    """Fecha esta instância e abre a versão nova que acabou de ser copiada."""
    import subprocess

    reabrir = ["--janela"] if fechar_janela() else []  # a janela aberta volta já na versão nova
    bandeja.remover()
    plat.liberar_instancia()
    # --atualizado: o ditado novo avisa o popup de atualização quando estiver pronto
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--atualizado", *reabrir], cwd=os.path.dirname(os.path.abspath(__file__)),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=sys.platform != "win32")  # não herda o terminal de quem chamou
    sair()


def esperar_ditado(reservar: bool = False) -> None:
    """Espera acabar a gravação, a transcrição e a colagem. Com `reservar`, nenhum ditado novo começa depois disso."""
    global reiniciando
    while True:
        with trava:
            if not (gravando or reenviando or len(vezes)):
                reiniciando = reservar
                return
        time.sleep(0.2)


def acompanhar_pedido() -> None:
    """A janela de configurações aplicou uma atualização e pede para este processo fechar: só depois do ditado."""
    while True:
        try:
            with open(atualizador.PEDIDO, encoding="utf-8") as f:
                pedido = f.read().strip()
            if pedido == str(os.getpid()):
                os.remove(atualizador.PEDIDO)  # atendido: quem pediu passa a esperar este processo sair
                log("atualização pela janela: fechando quando o ditado acabar")
                esperar_ditado(reservar=True)
                bandeja.remover()
                sair()
        except OSError:
            pass
        time.sleep(1)


def atualizar(manual: bool = False) -> None:
    global reiniciando
    # reiniciar apagaria o ditado que falhou e ainda não foi reenviado: dá um intervalo inteiro para reenviar
    if not manual and (p := pendente) and time.monotonic() - p.desde < INTERVALO_ATUALIZACAO:
        log("atualização adiada: há um ditado guardado para reenviar")
        return
    situacao, detalhe = atualizador.verificar_e_aplicar(popup=True, antes_do_popup=esperar_ditado)
    log(f"atualização: {situacao} {detalhe}")
    if situacao == "atualizado":
        if not atualizador.ultimo_popup.aberto:  # sem o popup animado, avisa pela bandeja
            bandeja.notificar(f"Atualizado para {detalhe}.")
            time.sleep(2)
        esperar_ditado(reservar=True)
        try:
            reiniciar()
        except Exception as e:  # noqa: BLE001 - não abriu a versão nova: este processo volta a aceitar ditados
            reiniciando = False
            log(f"atualização: não reiniciou ({type(e).__name__})")
    elif manual:
        bandeja.notificar({"em_dia": "Você já está na versão mais recente.",
                           "dev": "Versão de desenvolvimento: sem atualização automática.",
                           "sem_acesso": detalhe}.get(situacao,
                           "Não consegui procurar atualização agora. Veja o log."))


def ciclo_atualizacao() -> None:
    time.sleep(60)  # deixa o sistema terminar de iniciar
    while True:
        atualizar()
        time.sleep(INTERVALO_ATUALIZACAO)


if __name__ == "__main__":
    if not plat.instancia_unica():
        raise SystemExit  # já está rodando
    with contextlib.suppress(OSError), open(ARQ_PID, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    atualizador.limpar_antigos()
    versao = atualizador.versao_texto()
    log(f"iniciado v{versao} ({sys.platform})")
    threading.Thread(target=nao_ouvidos.limpar, daemon=True).start()  # os 30 dias valem mesmo sem outro "não ouvi"
    bandeja = plat.Bandeja(ao_sair=sair, ao_atualizar=atualizar, versao=versao,
                           ao_colar=lambda: colar_ultimo(0.35),
                           ao_reanalisar=lambda: reanalisar(0.35))  # pelo menu: espera o foco voltar
    LUZ.ao_copiar = lambda: threading.Thread(target=copiar_oferecido, daemon=True).start()  # não prende a leitura da barra
    LUZ.ao_reanalisar = reanalisar  # o botão da barra não tira o foco do campo: não precisa esperar
    ajustes.preparar_instalacao_nova()  # antes da janela: a chave salva nela faria parecer instalação antiga
    if not ler_chave():
        bandeja.abrir_configuracoes("key")
    elif "--janela" in sys.argv:  # reiniciado por uma atualização com a janela aberta: reabre em Sobre
        bandeja.abrir_configuracoes("sob")
    with contextlib.suppress(Exception):  # abre o microfone já: o primeiro ditado não espera abrir
        garantir_fluxo()
        if ajustes.ler()["microfone_pronto"]:
            fluxo.start()  # sempre ligado: o atalho só começa a guardar o áudio
    if "--atualizado" in sys.argv:  # pronto: o popup de atualização pode sumir
        atualizador.sinalizar_pronto()
    threading.Thread(target=ciclo_atualizacao, daemon=True).start()
    threading.Thread(target=acompanhar_pedido, daemon=True).start()
    threading.Thread(target=ajustes.escrever_dispositivos, daemon=True).start()
    threading.Thread(target=historico.ciclo_retencao, daemon=True).start()  # apaga > 30 dias ao iniciar e 1x por dia
    threading.Thread(target=conferir_modelos, args=(MODELO, escrita.MODELO, escrita.MODELO_RAPIDO),
                     daemon=True).start()
    threading.Thread(target=garantir_atalho_menu, daemon=True).start()  # Windows: app achável na busca do Iniciar
    threading.Thread(target=som.garantir_vad, daemon=True).start()  # 644 KB na 1ª vez; até lá, detecta voz pelo pico
    threading.Thread(target=offline_cli.garantir, daemon=True).start()  # ~55 MB na 1ª vez: a reserva sem Groq
    if WINDOWS:  # microfone do celular: segue o ajuste "microfone_pc" gravado pela janela
        import celular

        celular.ligar_tela(LUZ, bandeja)
        threading.Thread(target=microfone.acompanhar, args=(ajustes.ler,), daemon=True).start()
    plat.rodar(comecar, soltar, marcar_outra_tecla, lambda: gravando, colar_ultimo, esquecer,
               lambda: travado)
