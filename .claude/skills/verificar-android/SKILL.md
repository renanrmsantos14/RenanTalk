---
name: verificar-android
description: "Verifica o app Android do RenanTalk no aparelho (bolha do ditado, ilha, contorno, gravador): lógica das animações e travadas medidas por quadro. Use após mudar android/**, ou quando pedirem para testar a bolha ou a suavidade no celular."
---
# Verificar Android (bolha do ditado)

## Cobre
- `android/app/src/main/java/com/renantalk/`: `BolhaService.kt`, `IlhaView.kt`, `ContornoView.kt`, `Gravador.kt`, `Regras.kt`.

## Preparar
- Build e testes de unidade só no CI (`testDebugUnitTest`, `assembleDebug`); não há Gradle local. O APK chega pelo release depois do merge; o Renan instala.
- adb pelo Tailscale: `adb connect <ip-tailscale>:5555` (veja a memória do projeto). Confira a versão: `adb shell dumpsys package com.renantalk | grep versionName`.
- Campo de texto: abra uma nota nova no Mi Notas. **Nunca** teste em conversa do WhatsApp.

## Roteiro
1. Ache a bolha: `adb exec-out screencap -p > s.png` (fica sobre a barra do teclado).
2. Zere as métricas: `adb shell dumpsys gfxinfo com.renantalk reset`.
3. Segure em silêncio: `adb shell input swipe X Y X Y 2500`. Esperado: bolha → ilha (✕, ondas, relógio contando, ↑) → ao soltar, contorno vermelho + "Não ouvi voz. Fale mais perto." → volta à bolha de vidro.
4. Logo depois: `adb shell dumpsys gfxinfo com.renantalk framestats` (guarda só os últimos 120 quadros por janela). Por janela, o intervalo entre `IntendedVsync` seguidos deve ficar em ~8,3 ms (120 Hz); travada = intervalo > 50 ms no abrir ou no soltar.
5. `adb logcat -d -s RenanTalk` mostra `microfone abriu em N ms`.
6. Vídeo, se precisar ver o movimento: `adb shell screenrecord --size 720x1600 --time-limit 10 /sdcard/b.mp4` (sem `--bit-rate`: o encoder do POCO falha com err=-38).

## Esperado (v0.0.39+)
- Nenhuma travada > 50 ms ao abrir ou soltar (antes: ~400 ms e ~140 ms, microfone abrindo/liberando na thread principal).
- Cápsula larga sempre escura: o vidro só aparece quando ela já é quase um círculo.
- Escrevendo e ✓ exigem fala real: peça ao Renan um ditado de verdade.
