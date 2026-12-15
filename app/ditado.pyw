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
import sys
import threading
import time
import urllib.request
import uuid
import wave

import numpy as np
import sounddevice as sd

import ajustes
import atualizador
import corrigir
import escrita
import historico
import substituicoes
from comum import ARQ_PID, WINDOWS, cabecalhos_groq, conferir_modelos, esperar, fechar_janela, garantir_atalho_menu, ler_chave, log, prompt_vocabulario

if WINDOWS:
    import plataforma_windows as plat
else:
    import plataforma_linux as plat

LUZ = plat.Luz()
INTERVALO_ATUALIZACAO = 6 * 3600  # s
URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MODELO = "whisper-large-v3"
TAXA = 16000
MINIMO_S = 0.4  # gravações mais curtas são ignoradas (toque acidental)
SILENCIO = 800  # pico abaixo disso (de 32767) é tratado como silêncio
# Mãos livres: dois toques rápidos no atalho de ditar (ou traduzir) travam a gravação; o próximo toque encerra
TOQUE_S = 0.3  # apertou e soltou em menos que isso: é um toque, não um ditado
DOIS_TOQUES_S = 0.7  # o segundo toque começou até esse tempo depois do primeiro
LIMITE_TRAVADO_S = 600  # esqueceu travado: encerra sozinho em 10 min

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
# Uma thread só para abaixar e restaurar o volume dos outros apps: mantém a ordem, não segura o hook do teclado
# e, no Windows, as sessões de áudio (COM) são usadas na mesma thread em que foram lidas.
fila_volume = concurrent.futures.ThreadPoolExecutor(max_workers=1)
abaixados: list = []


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
        fila_volume.submit(restaurar_volume).result(timeout=3)
    os._exit(0)


def ao_audio(dados, _frames, _tempo, _status) -> None:
    global ultimo_quadro
    ultimo_quadro = time.monotonic()
    if gravando:
        quadros.append(bytes(dados))
        a = np.frombuffer(dados, np.int16).astype(np.float32)
        LUZ.audio(min(1.0, float(np.sqrt(np.mean(a * a))) / 2500))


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


def falhar(mensagem: str) -> None:
    log(mensagem)  # nunca o conteúdo
    LUZ.definir("erro")
    plat.bipe(300, 250)


def recusar(motivo: str) -> None:
    falhar(f"corrigir: não trocou ({motivo})")


def comecar(tipo_novo: str = "iniciar") -> None:
    global gravando, inicio, outra_tecla, tipo
    # o app é conferido depois, fora da thread do teclado (a conexão X do Linux não é thread-safe)
    if tipo_novo == "corrigir" and (motivo := corrigir.bloqueio(ultimo, ultimo and ultimo.app, time.time())):
        recusar(motivo)  # na hora, sem gravar: nada para corrigir
        return
    with trava:
        if gravando:
            return
        quadros.clear()
        outra_tecla, tipo = False, tipo_novo
        inicio = time.time()
        try:
            iniciar_fluxo()  # com microfone_pronto ligado já está ouvindo e volta na hora
        except Exception as e:  # noqa: BLE001 - sem microfone nenhum: avisa em vez de falhar calado
            falhar(f"erro: nenhum microfone abriu ({e!r})")
            return
        gravando = True
        fila_volume.submit(abaixar_volume)  # dentro da trava: o parar() não enfileira a restauração antes
    plat.bipe(880, 60)  # só depois do microfone ouvindo: falar logo após o bipe não perde nada
    LUZ.definir("rec", tipo_novo == "traduzir")  # inglês: bandeira dos EUA sobre a luz
    log(f"microfone pronto em {(time.time() - inicio) * 1000:.0f} ms")


def marcar_outra_tecla(qual: str) -> None:
    global outra_tecla
    if not outra_tecla:
        log(f"outra tecla: {qual}")
    outra_tecla = True  # Ctrl+Win+outra tecla = atalho do sistema, não ditado
    esquecer()  # a tecla pode ter chegado ao campo


def esquecer() -> None:
    """Tecla comum apertada: o cursor ou o texto podem ter mudado, o último trecho não é mais corrigível."""
    global ultimo
    if not teclando:
        ultimo = None


def colar(texto: str, app: str) -> corrigir.Trecho:
    """Cola e guarda o trecho para corrigir falando."""
    global ultimo
    colou = teclar(lambda: plat.colar(texto))
    trecho = corrigir.Trecho(texto, app, time.time(), colou=bool(colou))
    ultimo = trecho if colou else None  # não colou: Shift+← apagaria texto do usuário
    return trecho


def teclar(acao):
    """Roda uma ação que manda teclas (Ctrl+C, Enter) sem que o esquecer() as tome por digitação do usuário."""
    global teclando
    teclando = True
    try:
        return acao()
    finally:
        teclando = False


def executar_comando(instrucao: str) -> str | None:
    """"Ei Renan, <instrução>": copia a seleção do app em foco e devolve o texto da IA (None se a IA falhou)."""
    esperar(lambda: not plat.modificador_apertado(), 2)  # Ctrl+Win ainda apertados viram outro atalho com o Ctrl+C
    selecao = teclar(plat.copiar_selecao)
    log(f"comando: {len(selecao)} caracteres selecionados")
    return escrita.comandar(instrucao, selecao)


def parar_travado(sessao: float) -> None:
    """Limite do mãos livres: encerra o ditado travado que começou em `sessao`, se ainda for ele."""
    if travado and inicio == sessao:
        log("mãos livres: limite de tempo")
        parar()


def parar() -> None:
    global gravando, travado, ultimo_toque, limite_travado
    with trava:
        if not gravando:
            return
        travou = False
        if travado:
            travado = False  # o toque que encerra o mãos livres: segue o ditado normal
            if limite_travado:
                limite_travado.cancel()
        elif tipo in ("iniciar", "traduzir") and not outra_tecla and time.time() - inicio < TOQUE_S:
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
            if not ajustes.ler()["microfone_pronto"]:
                fluxo.stop()  # sempre ligado: o fluxo segue rodando, só para de guardar (gravando = False)
            fila_volume.submit(restaurar_volume)
    if travou:  # segue gravando; o próximo toque no atalho encerra
        log("mãos livres: travado")
        plat.bipe(1100, 60)
        limite_travado = threading.Timer(LIMITE_TRAVADO_S, parar_travado, (sessao,))
        limite_travado.daemon = True
        limite_travado.start()
        return
    duracao = time.time() - comecou
    log(f"gravou {duracao:.1f}s, outra_tecla={outra_tecla}")
    if outra_tecla or duracao < MINIMO_S:
        LUZ.definir("done")
        return
    audio = b"".join(quadros)
    if not audio or np.abs(np.frombuffer(audio, np.int16).astype(np.int32)).max() < SILENCIO:
        log("ignorado: sem voz")  # o Whisper inventa texto quando recebe silêncio
        LUZ.definir("done")
        return
    LUZ.definir("proc")
    plat.bipe(660, 60)
    if tipo_atual == "corrigir":
        alvo, args = corrigir_falando, (audio, comecou)
    else:
        alvo, args = transcrever_e_colar, (audio, duracao, tipo_atual == "traduzir")
    threading.Thread(target=alvo, args=args, daemon=True).start()


def wav(audio: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(audio)
    return buf.getvalue()


def transcrever(audio: bytes) -> str:
    limite = uuid.uuid4().hex
    # Vocabulário vai como contexto (não como ordem) para o Whisper grafar certo; relido a cada ditado.
    campos = {"model": MODELO, "temperature": "0", "response_format": "json"}
    if (idioma := ajustes.ler()["idioma"]) != "auto":  # automático: sem `language`, o Whisper detecta
        campos["language"] = idioma
    if vocab := prompt_vocabulario():
        campos["prompt"] = vocab
    corpo = io.BytesIO()
    for nome, valor in campos.items():
        corpo.write(f'--{limite}\r\nContent-Disposition: form-data; name="{nome}"\r\n\r\n{valor}\r\n'.encode())
    corpo.write(
        f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n".encode()
    )
    corpo.write(wav(audio))
    corpo.write(f"\r\n--{limite}--\r\n".encode())
    req = urllib.request.Request(
        URL,
        data=corpo.getvalue(),
        headers=cabecalhos_groq(f"multipart/form-data; boundary={limite}"),
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["text"].strip()


def transcrever_e_colar(audio: bytes, duracao: float = 0.0, em_ingles: bool = False) -> None:
    try:
        texto = transcrever(audio)
        log(f"transcrito {len(texto)} caracteres")
        colado = None
        if texto:
            a = ajustes.ler()
            app = plat.app_ativo()  # com o foco na janela de destino: escolhe o modo; nunca levanta
            resto, enter = substituicoes.separar_enter(texto)  # "…, aperta enter": cola e manda Enter
            if instrucao := escrita.separar_comando(resto):  # "Ei Renan, deixa formal": sobre a seleção ou no cursor
                pedido = "comando"
                final = executar_comando(instrucao)
                modo = pedido if final is not None else "literal"
                final = final or ""  # a IA falhou: não cola a instrução falada
            else:
                try:
                    final = substituicoes.aplicar(resto, a["comandos"])
                except Exception as e:  # noqa: BLE001 - regra ou comando com defeito não pode perder o ditado: cola como veio
                    log(f"substituições falharam ({type(e).__name__})")
                    final = resto
                pedido = "ingles" if em_ingles else escrita.modo_para(app, a)
                final, modo = escrita.aplicar(final, pedido) if final.strip() else (final, pedido)  # nunca levanta
            if final.strip():
                colado = colar(final if enter else final + " ", app)  # com Enter, sem o espaço no fim da mensagem
            # só "aperta enter": manda o Enter sozinho; colagem falha não manda (enviaria o que já estava no campo)
            if enter and ((colado and colado.colou) or not resto.strip()):
                teclar(plat.enter)
            if modo != pedido and (pedido in escrita.INSTRUCOES or pedido == "comando"):  # a IA falhou: bipe grave
                plat.bipe(300, 150)
        LUZ.definir("done")  # antes de gravar: banco travado ou recálculo das sugestões não atrasam o texto nem a luz
        if colado:
            colado.id = historico.gravar(final, app=app, modo=modo, idioma=a["idioma"], duracao_s=duracao,
                                         original=texto)  # nunca levanta
    except Exception as e:  # noqa: BLE001 - qualquer falha vira log, luz vermelha e bipe grave
        falhar(f"erro: {e!r}")


def trocar_trecho(audio: bytes, quando: float) -> str | None:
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
    if not esperar(lambda: not plat.modificador_apertado(), 2):  # com Win/Shift apertados, Shift+← vira outro atalho
        return "as teclas do atalho continuaram apertadas"
    if ultimo is not trecho or plat.app_ativo() != trecho.app:  # digitou, colou ou trocou de janela nesse meio-tempo
        return "o campo mudou durante a correção"
    texto = antes + novo + depois
    trocou = teclar(lambda: plat.substituir(corrigir.teclas(trecho.texto), texto))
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


def corrigir_falando(audio: bytes, quando: float) -> None:
    try:
        motivo = trocar_trecho(audio, quando)
    except Exception as e:  # noqa: BLE001 - Whisper fora do ar e afins: o campo não foi tocado
        motivo = f"erro {type(e).__name__}"
    if motivo:
        recusar(motivo)
    else:
        log("corrigir: trocado")
        LUZ.definir("done")


def colar_ultimo(atraso: float = 0.0) -> None:
    """Cola o texto do ditado mais recente (já corrigido). Histórico vazio: bipe grave e nada colado.

    `atraso` deixa o menu da bandeja fechar e o foco voltar para a janela anterior antes do Ctrl+V."""
    def fazer() -> None:
        try:
            if gravando:
                return
            if atraso:
                time.sleep(atraso)
            itens = historico.listar(limite=1)
            if not itens:
                log("colar último: histórico vazio")
                plat.bipe(300, 150)
                return
            colar(itens[0]["texto"] + " ", plat.app_ativo()).id = itens[0].get("id")
            log("colar último: colado")
        except Exception as e:  # noqa: BLE001 - nunca derruba o app; o motivo vai ao log
            log(f"colar último: falhou ({type(e).__name__})")
            plat.bipe(300, 150)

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


def esperar_ditado() -> None:
    while gravando:  # não interrompe um ditado em andamento
        time.sleep(1)


def atualizar(manual: bool = False) -> None:
    situacao, detalhe = atualizador.verificar_e_aplicar(popup=True, antes_do_popup=esperar_ditado)
    log(f"atualização: {situacao} {detalhe}")
    if situacao == "atualizado":
        esperar_ditado()
        if not atualizador.ultimo_popup.aberto:  # sem o popup animado, avisa pela bandeja
            bandeja.notificar(f"Atualizado para {detalhe}.")
            time.sleep(2)
        reiniciar()
    elif manual:
        bandeja.notificar({"em_dia": "Você já está na versão mais recente.",
                           "dev": "Versão de desenvolvimento: sem atualização automática."}.get(situacao,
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
    bandeja = plat.Bandeja(ao_sair=sair, ao_atualizar=atualizar, versao=versao,
                           ao_colar=lambda: colar_ultimo(0.35))  # pelo menu: espera o foco voltar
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
    threading.Thread(target=ajustes.escrever_dispositivos, daemon=True).start()
    threading.Thread(target=historico.ciclo_retencao, daemon=True).start()  # apaga > 30 dias ao iniciar e 1x por dia
    threading.Thread(target=conferir_modelos, args=(MODELO, escrita.MODELO, escrita.MODELO_RAPIDO),
                     daemon=True).start()
    threading.Thread(target=garantir_atalho_menu, daemon=True).start()  # Windows: app achável na busca do Iniciar
    plat.rodar(comecar, parar, marcar_outra_tecla, lambda: gravando, lambda: colar_ultimo(0.1), esquecer,
               lambda: travado)
