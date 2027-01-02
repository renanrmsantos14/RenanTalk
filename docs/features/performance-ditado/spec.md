# Ditado mais rápido e offline — spec

Objetivo: o texto chega mais cedo depois de soltar o atalho (desktop e Android) e o desktop ainda transcreve sem rede.

## O que muda
1. **Tempo por etapa no log.** Cada ditado grava uma linha `tempos: gravar=… envio+whisper=… ia=… colar=… total=… bytes=… formato=… pedacos=…` (Android no Logcat). No desktop (`ditado.log`): `tempos: gravar=… parar_fluxo=… voz=… whisper=… ia=… colar=… total=… devolver=… formato=… bytes=…`, com `total` de soltar até o Ctrl+V e `devolver` (área de transferência) fora dele. É a régua do antes e depois.
2. **Conexão reaproveitada.** Desktop: `app/rede.py` guarda uma `HTTPSConnection` com a Groq, aberta (TLS pronto) quando a gravação começa e reutilizada; caiu, reabre uma vez. Android: abre a conexão em segundo plano ao começar a gravar (o `HttpURLConnection` já reaproveita).
3. **Silero VAD (desktop).** `app/audio.py` usa o VAD do sherpa-onnx para dizer se houve fala, cortar o silêncio do começo e do fim e achar pausas. Sem sherpa-onnx ou sem o modelo de 644 KB: volta ao teste de pico atual.
4. **FLAC.** Desktop envia FLAC pelo `soundfile` (wheel com libsndfile); sem ele, WAV como hoje. Android codifica FLAC com `MediaCodec`; sem codificador, WAV.
5. **Pedaços (desktop).** Ditado acima de 20 s: durante a gravação, a cada pausa achada pelo VAD depois de ≥10 s, o trecho já vai para a Groq em paralelo. Ao soltar, só o resto sobe. Os textos juntam na ordem, e o fim de um pedaço vai no `prompt` do seguinte. Abaixo de 20 s, nada muda.
6. **Offline (desktop).** Botão "Baixar modelo offline (488 MB)" na janela de configurações baixa o Parakeet TDT 0.6B v3 int8 para a pasta de dados. Só é usado quando a chamada à Groq falha por falta de rede (DNS, conexão recusada, timeout) ou, depois de uma nova tentativa, por erro 5xx da Groq; erro de chave ou de cota continua aparecendo como hoje.

## Fora do escopo
IA no texto, turbo, mãos livres, "aperta enter", comando sobre seleção (outra sessão). Android: VAD, pedaços e offline (exigem o AAR do sherpa-onnx, cuja distribuição não consegui conferir daqui; ficam como pendência).

## Riscos
- Instalação: `sherpa-onnx` e `soundfile` entram no `requirements.txt`; import preguiçoso com fallback, então falha de instalação não quebra o ditado.
- Conflito com a outra sessão em `ditado.pyw`: código novo em módulos novos; em `ditado.pyw` só os pontos de chamada.
- A medição real (chave Groq, microfone) só roda na máquina do Renan: fica um pedido de sessão local no fim.
