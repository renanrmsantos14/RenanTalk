---
name: verificar-android
description: "Verifica o app Android do RenanTalk no aparelho (bolha do ditado, ilha, contorno, gravador): lógica das animações e travadas medidas por quadro. Use após mudar android/**, ou quando pedirem para testar a bolha, a suavidade ou o microfone do celular no aparelho."
---
# Verificar Android (bolha do ditado)

## Cobre
- `android/app/src/main/java/com/renantalk/`: `BolhaService.kt`, `IlhaView.kt`, `Barras.kt` (contas das barras, repetidas de `barra/src/contas.rs`), `ContornoView.kt`, `Gravador.kt`, `Regras.kt`.
- Pedido de microfone: `Pedidos.kt` (orquestra), `MesaCelular.kt` (estados), `Controle.kt` (pacotes), `Canal.kt` e `EscutaPc.kt` (rede), `PerguntaPc.kt`, `CartaoPedido.kt` e `PedidoActivity.kt` (tela).
- Microfone do celular: `MicService.kt`, `MicProtocolo.kt`, `ConfigActivity.kt` (pareamento e interruptor), `AtalhoActivity.kt` (atalhos de segurar o ícone), `Cofre.kt`, `AndroidManifest.xml`.
- Tela do app: `ConfigActivity.kt` e `Pecas.kt` (peças do visual Console), `res/values/cores.xml` e `tema.xml`, `res/font/`.
- Prova sem aparelho: `android/app/src/testDebug/` (prints pela JVM), `tools/ui-proof/` e `.github/workflows/ui-proof.yml` (emulador).

## Preparar
- Build e testes de unidade no CI (`testDebugUnitTest`, `assembleDebug`); nas máquinas do Renan não há Gradle local. O APK chega pelo release depois do merge; o Renan instala.
- adb pelo Tailscale: `adb connect <ip-tailscale>:5555` (veja a memória do projeto). Confira a versão: `adb shell dumpsys package com.renantalk | grep versionName`.
- Campo de texto: abra uma nota nova no Mi Notas. **Nunca** teste em conversa do WhatsApp.

## Sem aparelho (desenho e tela do app)
Prova o desenho e os textos; fluidez, som e ditado de verdade só no aparelho (roteiro abaixo).
1. Prints pela JVM (Robolectric + Roborazzi, só no `testDebug`): `./gradlew testDebugUnitTest --tests '*PrintTest' --rerun` grava em `android/app/build/prints/` a ilha em cada estado (`ilha-*`), o contorno (`contorno-*`) e a tela do app (`tela-*`), sobre fundo escuro e claro. Olhe os PNG: o teste grava, não compara. `ConfigChaveTest` trava a máscara do campo da chave.
   Movimento: `IlhaPrintTest.movimento` grava o ditado inteiro em quadros de 32 ms em `movimento/` e `movimento-claro/` (no CI, artefato `prints-android` do release.yml). Vídeo: `ffmpeg -framerate 31.25 -i movimento/%04d.png -pix_fmt yuv420p ilha.mp4`. Ordem certa: pílula → barras correndo → a gravação se acende → ✓ e "Colado" → pílula.
2. Emulador no GitHub: todo push em branch `claude/**`, `feat/**` ou `fix/**` que mexe em `android/**` roda a "Prova de UI" no Android 14 e no 15 (`tools/ui-proof/roteiro.sh`): tela recém-instalada, "Colar a chave" abrindo o teclado, cada linha aberta, vocabulário digitado com o teclado na tela, pareamento, bolha em cima do teclado, ilha gravando e o aviso ao soltar. Os prints vão para o branch `ui-proof-prints` e para um comentário no PR. Mudou texto da tela: as tabelas ficam no topo do roteiro.
3. Cuidados do roteiro: com a bolha na tela ele lê as janelas por `dumpsys window` (o `uiautomator dump` suspende o serviço de acessibilidade); a ilha aberta precisa ter mais que o dobro da largura da pílula; o "Não ouvi sua voz" é a segunda janela pequena que recebe toque (Reanalisar), além da bolha; o roteiro toca nele e espera o log `tempos: … bytes=N`, que prova o envio (a chave é falsa, então vem `erro=Erro`); sem áudio no emulador, a ilha aberta mostra "Não ouço sua voz" a partir de 2,5 s; o log `microfone abriu em N ms` prova a gravação.

## Roteiro
1. Ache a bolha: `adb exec-out screencap -p > s.png` (fica sobre a barra do teclado).
2. Zere as métricas: `adb shell dumpsys gfxinfo com.renantalk reset`.
3. Segure em silêncio: `adb shell input swipe X Y X Y 2500`. Esperado: pílula "Ditar" (microfone azul) → ilha (✕, barras azuis, relógio contando, ↑, contorno e halo azuis; depois de 2,5 s sem fala, "Não ouço sua voz" no lugar das barras) → ao soltar, contorno da tela vermelho + aviso vermelho "Não ouvi sua voz. Toque para reanalisar." → volta à pílula "Ditar". Tocar no aviso manda o mesmo áudio direto à transcrição; RenanTalk › Áudios não ouvidos passa a contar 1, com Compartilhar (zip) e Apagar todos.
4. Logo depois: `adb shell dumpsys gfxinfo com.renantalk framestats` (guarda só os últimos 120 quadros por janela). Por janela, o intervalo entre `IntendedVsync` seguidos deve ficar em ~8,3 ms (120 Hz); travada = intervalo > 50 ms no abrir ou no soltar.
5. `adb logcat -d -s RenanTalk` mostra `microfone abriu em N ms`.
6. Vídeo, se precisar ver o movimento: `adb shell screenrecord --size 720x1600 --time-limit 10 /sdcard/b.mp4` (sem `--bit-rate`: o encoder do POCO falha com err=-38).

## Esperado (v0.0.39+)
- Nenhuma travada > 50 ms ao abrir ou soltar (antes: ~400 ms e ~140 ms, microfone abrindo/liberando na thread principal).
- Visual Console (`DESIGN.md`): cápsula opaca, parada sem azul no contorno; escura ou clara conforme o tema do celular (troca sozinha, com a bolha na tela, quando o celular troca; no meio de um ditado, só depois dele). Avisos em legenda em pílula: texto na cor do texto (recado, como "Cancelado.") ou vermelho (erro), nunca azul.
- Voz normal deixa as barras perto de 70% da altura, sem bater no teto; pausa depois de já ter falado não mostra "Não ouço sua voz".
- Escrevendo (a gravação se acende) e ✓ "Colado" exigem fala real: peça ao Renan um ditado de verdade.
- Toque na folga transparente em volta da pílula (a janela dela tem 14 dp a mais de cada lado, para a sombra) não grava nem arrasta: só o toque na pílula conta (`IlhaToqueTest`; no emulador, passo `folga` do roteiro).
- Tema: prints pela JVM saem nos dois temas (`<nome>.png` escuro, `<nome>-claro.png` claro); no emulador o roteiro roda no escuro e, no fim, troca para o claro com `adb shell cmd uimode night no` (prints `18-claro-…` em diante).

## Ditado não se perde (aparelho)
Lógica no CI (`RegrasTest.kt`): silêncio por tempo de voz (200 ms) e nova tentativa de envio.
1. Campo de senha em foco, tocar na bolha → "Campo de senha…", sem vibrar REC nem gravar.
2. Logcat: a vibração de início e a luz vêm depois de `microfone abriu em N ms`.
3. Modo avião, ditar → "Toque para reenviar"; religar a rede e tocar no aviso → o texto entra. Sem tocar, o aviso some em 10 s. Fechar e abrir o teclado antes disso traz o aviso de volta; depois de 5 min, não traz mais.
   No WhatsApp (conversa consigo mesmo, sem enviar a ninguém), com o aviso na tela, tocar no campo e no botão de enviar: o aviso não pode engolir o toque nem reenviar sem querer.
4. Toque na bolha durante o ✓ começa outro ditado; durante "Escrevendo…", depois de 0,6 s, cancela (sem oferta de reenvio).
5. Dizer "sim" e "ok" baixo → o texto entra (o corte é de 200 ms de voz; "Não ouvi sua voz" aqui é falha).
6. Deixar gravando 5 min → envia sozinho. Perda do microfone no meio não se provoca com facilidade: só conferir se acontecer.

## Procurar atualização (aparelho)
`Atualizador.kt` lê a versão do endereço para onde `releases/latest` redireciona, sem a API do GitHub (60 consultas por hora para a rede inteira). Lógica no CI: `RegrasTest.versaoDoRelease`.
1. Tela do app → Atualização → "Procurar atualização": "Você já está na mais recente" ou "Nova versão disponível: vX".
2. Com a cota da rede esgotada (`curl -s https://api.github.com/rate_limit` mostra `core` com `remaining` 0), o passo 1 tem que dar o mesmo resultado.

## Microfone do celular (com o PC na mesma rede)
Precisa do VB-CABLE no PC e da aba Celular ligada (ver `verificar-janela`). Lógica de pacote: `MicProtocoloTest.kt` no CI, com o vetor `docs/features/microfone-pc/vetor.txt` também lido por `tests/test_microfone.py`.
1. Ler o QR com a câmera → o app abre pareado, com a linha "Microfone do PC" aberta e o interruptor à direita dela.
2. Ligar o interruptor, permitir no PC e falar → notificação "Microfone do PC ligado"; a janela do PC diz "Recebendo áudio" e a barra de `CABLE Output` se mexe nas configurações de som.
   Falar baixo a ~30 cm e depois perto: o volume em `CABLE Output` fica parecido nos dois, sem picotar nem som metálico.
   Números sem celular: `python3 -m unittest tests.test_microfone` (`VozTratada` mede volume e ruído; `test_fila_*`, a rede).
3. Apagar a tela por 1 min → o áudio continua.
4. Segurar a bolha com o microfone ligado → "Microfone em uso", sem travar.
5. "Parar" na notificação → o PC volta a "Aguardando o celular".
6. "Novo código" no PC → o celular antigo para de chegar; ler o QR novo volta a funcionar.
7. Desligar e ligar o RenanTalk do PC no meio do envio → o áudio volta sem parear de novo.

## Pedido de microfone entre PC e celular
Lógica no CI: `ControleTest` (vetor `vetor-controle.txt`, o mesmo do PC, e UDP local), `MesaCelularTest` (aceitar, recusar, cancelar, expirar, repetido, os dois juntos, PC antigo, PC que não confirma a voz) e `PedidoTest` (bloqueado, ditando, tela apagada ou janela recusada = notificação; PEDIR repetido não desvia a resposta; notificação negada; sem permissão dada o serviço não abre o microfone). Prints: `pedido-*`, `tela-microfone-em-uso` e `tela-sem-notificacao`.
No aparelho, com o PC na versão que tem pedidos:
1. Interruptor "Microfone do PC" → cartão "Aguardando o PC" e a pergunta no PC em até 2 s. Permitir lá → o cartão encolhe para o alto, à direita, e a voz chega. Repetir com a acessibilidade desligada.
2. Mesmo passo com Recusar no PC, com Cancelar no celular, apertando Início e sem responder por 30 s → nada liga e os dois lados avisam.
3. No PC, "Usar microfone do celular" com outro app aberto e o teclado na tela → cartão por cima, teclado continua. Permitir → liga. Se em 1,5 s nada abrir (MIUI sem "abrir janelas em segundo plano"), a pergunta vira notificação: Permitir nela.
4. Celular bloqueado, recém-apagado e depois de 30 min parado → vibra e mostra a notificação com Recusar e Permitir; Recusar não pede desbloqueio. Parado há muito tempo, o PC pode dizer "Celular não encontrado": anote.
5. Pedido do PC no meio de um ditado → notificação sem som nem vibração, a gravação segue; Permitir nela manda o ditado e passa o microfone.
6. Parar no PC e, depois, na notificação → o outro lado desliga em até 2 s.
7. Trocar de Wi-Fi e pedir pelo PC → chega sem abrir o app. Em uso: bolinha no ícone (se a tela inicial mostra) e microfone na barra de status.
8. Bateria: `adb shell dumpsys batterystats com.renantalk` depois de uma noite com a bolha ligada não pode mostrar wakelock `renantalk:pedido`.
9. Cartão aberto e botão de energia → o cartão some e a notificação aparece no bloqueio.
10. Em uso, fechar o RenanTalk do PC → em 60 s o celular desliga e avisa. Desligar o Wi-Fi por 20 s → a voz volta sozinha.
11. Negar as notificações do app → a tela mostra "Permitir notificações"; o botão abre a permissão e, ao voltar, o passo some.

## Esconder a aba num app
Lista em `SharedPreferences("bolha")`, chave `escondidos` (pacotes). Regra em `Regras.bolhaAparece`/`podeEsconder`/`sobreAlvo` (`RegrasTest`).
1. Sem aparelho: prints `ilha-esconder-aqui`, `ilha-esconder-aqui-sobre`, `ilha-aviso-desfazer` e a linha "Apps sem a aba" em `tela-tudo-pronto` (valor "2 apps"); no emulador, prints `11a-apps-sem-aba-vazio` e `11b-apps-sem-aba-um` (o app entra na lista por `ProvaChave --es esconder <pacote>`). O arrasto até o alvo **não** é provado no emulador: só no aparelho.
2. Aparelho, no Mi Notas com o teclado aberto: arraste a pílula para o lado → aparece "Esconder aqui" acima dela, nada grava. Passe o dedo no alvo → ele inverte, a pílula esmaece e o celular vibra. Solte fora do alvo → a pílula fica onde soltou e nada é escondido.
3. Arraste de novo e solte no alvo → a pílula some e aparece "Escondido neste app · Desfazer" em cima do teclado por 10 s. Toque no recado → a pílula volta na hora, na posição de antes do arrasto.
4. Esconda de novo e espere os 10 s. Feche e abra o teclado no Mi Notas → sem pílula. Abra o teclado em outro app → a pílula aparece.
5. RenanTalk → "Apps sem a aba" mostra "1 app" e o chip "Notas  ✕" (nome do app, não o pacote). Toque no chip → some da lista; de volta ao Mi Notas a pílula aparece.
6. No campo de teste do próprio RenanTalk, arrastar a pílula **não** mostra o alvo (o app nunca se esconde de si mesmo).
7. Falha conhecida a observar: app que não mostra o campo em foco à acessibilidade (banco, jogo) usa o pacote da janela ativa (não provado no aparelho); sem nenhum dos dois, o alvo não aparece; se o alvo não inverter com o dedo visivelmente em cima, o erro é de coordenada (`dedoNoAlvo`).

## Modelo offline (TinyASR no celular)
`Offline.kt` (download, hash, memória), `Motor.kt` e `android/motor/` (Rust). Entra quando a Groq falha por rede, 429 ou 5xx; chave recusada continua sendo erro.
1. Sem aparelho: `RegrasTest` (`reserva…`, `semRede…`), `OfflineTest` (hash) e, no emulador, prints `11c` a `11e` e a linha `ok: transcreveu sem rede` do roteiro (baixa o modelo de verdade e transcreve `android/motor/testes/amazonas.wav` em modo avião). Acerto e velocidade: resumo da execução "Motor offline" (`.github/workflows/motor.yml`).
2. Aparelho: RenanTalk → Modelo offline → "Baixar (34 MB)" → o valor da linha vai de "Baixando N%" a "Pronto".
3. Modo avião, ditar uma frase → o texto entra; logcat `tempos: … formato=offline`. O `envio+whisper` é o tempo do celular: anote.
4. Dizer só "tchau" em modo avião → se o modelo não ouvir, "Toque para reenviar" (o áudio não se perde).
5. Trocar o modelo ou a versão do `tinyasr`: endereço e hashes em `Offline.kt` e a versão em `android/motor/Cargo.toml` mudam juntos.

## Atalhos de segurar o ícone
Aparecem depois de abrir o app uma vez na versão nova (são registrados na abertura).
1. Segurar o ícone do RenanTalk → menu com "Mic PC · on/off" e "Acessib. · on/off", cada um com ícone próprio: círculo azul quando ligado, cinza riscado quando desligado. O estado tem que bater com o real (bolha e notificação do microfone).
2. "Mic PC · off" com PC pareado e microfone permitido → cartão "Aguardando o PC"; permitido no PC, notificação "Microfone do PC ligado" e o PC passa a "Recebendo áudio", sem abrir a tela do app.
3. Segurar o ícone de novo → agora "Mic PC · on" em azul. Tocar → aviso "Microfone do PC desligado", a notificação some e o menu volta a "Mic PC · off".
4. Sem PC pareado (ou sem permissão de microfone) → abre o app com a linha "Microfone do PC" aberta e pede o QR (ou o interruptor, que pede a permissão). Intent externo com o extra `ligar_microfone_pc` também só abre a linha, sem ligar.
5. "Acessib. · on" com a bolha ligada → a bolha some, o RenanTalk aparece desligado em Configurações > Acessibilidade e o menu passa a "Acessib. · off"; com ela já desligada → só o aviso "já está desligada".
6. Repetir o passo 2 com o celular recém-desbloqueado e outro app aberto por cima (o microfone tem que ligar mesmo assim).
7. Limite conhecido: se o Android matar o app ou segurar a atualização em segundo plano, o estado do menu pode ficar velho até abrir o app; abrir o app corrige. Estado errado com o app recém-aberto é falha.
