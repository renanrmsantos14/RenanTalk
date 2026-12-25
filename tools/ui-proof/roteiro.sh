#!/usr/bin/env bash
# Prova de UI no emulador: instala o APK debug, percorre a tela do app, o teclado com a bolha e a ilha,
# confere o que aparece e grava os prints em $OUT. Roda dentro do android-emulator-runner (adb já conectado).
# Mudou a tela? Os textos esperados estão nas tabelas abaixo; os passos, nas funções de cada estado.
set -uo pipefail

OUT="${OUT:-$PWD/proof}"
PKG=com.renantalk.dev
APK=android/app/build/outputs/apk/debug/app-debug.apk
AQUI="$(cd "$(dirname "$0")" && pwd)"
CHAVE_FALSA=gsk_teste000000000000000000PROVA
# PC que não existe (chave do vetor de teste): só para a tela mostrar "pareado"
PAREAR="renantalk://mic?h=192.168.0.10&p=47800&k=AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
mkdir -p "$OUT"
: > "$OUT/roteiro.txt"
falhas=0

# ---------- textos esperados (o primeiro de cada seção é o título: a tela rola até ele) ----------
RECEM=("Primeiros passos" "Microfone permitido" "Permitir" "Aba ligada" "Ligar" "Chave Groq cadastrada")
LIBERADO=("Primeiros passos" "Microfone permitido" "Aba ligada" "Acessibilidade: ligada" "Desligar agora")
PASSOS=("Primeiros passos" "Microfone permitido" "Aba ligada" "Chave Groq cadastrada")
ACESSIBILIDADE=("Acessibilidade" "Acessibilidade: ligada" "Desligar agora")
CHAVE=("Chave Groq" "Chave salva, termina em …${CHAVE_FALSA: -4}" "Validar e salvar")
VOCAB_PADRAO=("Vocabulário" "Remover Betinhos" "Adicionar")
VOCAB_VAZIO=("Vocabulário" "Nenhum termo ainda." "Adicionar")
TERMOS=(Galeao Congonhas)
VOCAB_CHEIO=("Vocabulário" "Remover ${TERMOS[0]}" "Remover ${TERMOS[1]}")
TESTAR=("Testar" "Fale aqui…")
MIC_SEM_PC=("Microfone do PC" "Não pareado" "Ler QR do PC" "Colar código")
MIC_DIALOGO=("Parear com este PC?" "Parear" "Cancelar")
MIC_PAREADO=("Microfone do PC" "Pareado, desligado" "Ligar")
ATUALIZACAO=("Atualização" "Versão instalada: v9999.0.0 · dev" "Procurar atualização")

# ---------- ferramentas ----------
nota()  { echo "$*" | tee -a "$OUT/roteiro.txt"; }
falha() { falhas=$((falhas + 1)); nota "FALHOU: $*"; echo "::error::$*"; }
print() { sleep "${2:-1}"; adb exec-out screencap -p > "$OUT/$1.png" && echo "print: $1"; }

# Árvore da tela em $OUT/ui.xml. Atenção: enquanto o uiautomator lê, o Android suspende os serviços de
# acessibilidade (a bolha some e volta depois). Com a bolha na tela, use `janelas`, nunca a árvore.
arvore() {
  local i
  for i in 1 2 3; do
    adb shell "rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml" 2>&1 | grep "dumped to" >/dev/null \
      && adb exec-out cat /sdcard/ui.xml > "$OUT/ui.xml" && return 0
    sleep 1
  done
  return 1
}
onde()  { python3 "$AQUI/alvo.py" "$OUT/ui.xml" "$@"; }
alvo()  { arvore && onde "$@"; }
toque() {
  local p; p=$(alvo "$1") || { falha "não achei \"$1\" na tela"; return 1; }
  adb shell input tap $p; sleep "${2:-1}"
}
# confere "Texto"...: todos na mesma tela
confere() {
  local t
  arvore || { falha "não li a tela (esperava \"$1\")"; return 1; }
  for t in "$@"; do
    if onde "$t" >/dev/null; then nota "ok: \"$t\""; else falha "esperava \"$t\" na tela"; fi
  done
}

# arrasta a tela $1 px para cima, pela margem direita (não pega botão nem campo) e devagar (sem embalo)
arrastar() { local d=$(($1 > 1300 ? 1300 : $1)); adb shell input swipe 1060 1900 1060 $((1900 - d)) 1000; sleep 1; }
topo() { local i; for i in 1 2 3 4 5; do adb shell input swipe 1060 700 1060 2000 100; done; sleep 1.5; }
# rola até o texto ficar no alto (ou até a tela não andar mais)
rolar_para() {
  local i caixa y antes=-1
  for i in $(seq 1 15); do
    if caixa=$(alvo "$1" --caixa); then
      read -r _ y _ _ <<< "$caixa"
      if [ "$y" -le 450 ] || [ "$y" = "$antes" ]; then return 0; fi
      antes=$y; arrastar $((y - 300))
    else arrastar 1100; fi
  done
  falha "rolei a tela e não achei \"$1\""
  return 1
}
# secao print "Título" "Texto"...
secao() { local nome=$1; shift; rolar_para "$1"; print "$nome"; confere "$@"; }

teclado_aberto() { [[ $(adb shell dumpsys input_method) == *"mInputShown=true"* ]]; }
fechar_teclado() { if teclado_aberto; then adb shell input keyevent KEYCODE_BACK; sleep 1.5; fi; }
# tela recriada (onCreate) sem force-stop, que desligaria a acessibilidade
abrir() { adb shell am start -W -f 0x10008000 -n "$PKG/com.renantalk.ConfigActivity" >/dev/null; sleep "${1:-3}"; }

janelas() {
  adb shell dumpsys window windows | tr -d '\r' > "$OUT/janelas.txt"
  python3 "$AQUI/alvo.py" --janelas "$OUT/janelas.txt" "$PKG"
}
# a bolha parada: a janela que recebe toque, "x1 y1 x2 y2"
bolha() { janelas | awk '$5 == "toca" { print $1, $2, $3, $4; exit }' | grep .; }

# ---------- estados ----------
recem_instalado() {
  adb shell pm clear "$PKG" >/dev/null
  abrir
  print "01-recem-instalado"
  confere "${RECEM[@]}"
}

liberado() {
  adb shell pm grant "$PKG" android.permission.RECORD_AUDIO
  adb shell pm grant "$PKG" android.permission.POST_NOTIFICATIONS
  adb shell settings put secure enabled_accessibility_services "$PKG/com.renantalk.BolhaService"
  adb shell settings put secure accessibility_enabled 1
  abrir
  print "02-microfone-e-acessibilidade"
  confere "${LIBERADO[@]}"
}

# grava no app pelo receptor do APK debug ($@ = extras) e recria a tela
prova() {
  adb shell am broadcast -n "$PKG/com.renantalk.ProvaChave" "$@" >/dev/null
  sleep 1
  abrir
}

tela_inteira() {
  secao "03-primeiros-passos-prontos" "${PASSOS[@]}"
  secao "04-acessibilidade" "${ACESSIBILIDADE[@]}"
  secao "05-chave" "${CHAVE[@]}"
  secao "06-vocabulario-padrao" "${VOCAB_PADRAO[@]}"
  prova --ez sem_vocabulario true
  secao "07-vocabulario-vazio" "${VOCAB_VAZIO[@]}"
  vocabulario
  secao "08-vocabulario-2-termos" "${VOCAB_CHEIO[@]}"
  secao "09-testar" "${TESTAR[@]}"
  secao "10-microfone-nao-pareado" "${MIC_SEM_PC[@]}"
  secao "11-atualizacao" "${ATUALIZACAO[@]}"
}

vocabulario() {
  local t
  toque "Novo termo" 2
  for t in "${TERMOS[@]}"; do
    adb shell input text "$t"; sleep 0.5
    toque "Adicionar"
  done
  fechar_teclado
}

parear() {
  adb shell "am start -W -a android.intent.action.VIEW -d '$PAREAR' -n $PKG/com.renantalk.ConfigActivity" >/dev/null
  sleep 2
  print "12-microfone-dialogo-parear"
  confere "${MIC_DIALOGO[@]}"
  toque "Parear" 4 # espera o aviso "PC pareado." sair
  secao "13-microfone-pareado" "${MIC_PAREADO[@]}"
}

# campo "Fale aqui…" com o teclado aberto e a bolha em cima dele
teclado_e_bolha() {
  local i p
  fechar_teclado
  topo
  rolar_para "${TESTAR[0]}"
  p=$(alvo "${TESTAR[1]}") || { falha "não achei o campo \"${TESTAR[1]}\""; return 1; }
  for i in 1 2 3; do
    sleep 4 # o serviço volta depois da leitura da tela
    adb shell input tap $p; sleep 3
    if teclado_aberto && bolha >/dev/null; then nota "ok: teclado aberto e bolha na tela"; break; fi
    if [ "$i" = 3 ]; then diagnostico; falha "a bolha não apareceu em cima do teclado"; else fechar_teclado; fi
  done
  print "14-teclado-e-bolha" 0.5
}

# o que ajuda a entender uma bolha ausente
diagnostico() {
  adb shell dumpsys input_method | grep -o "mInputShown=[a-z]*"
  adb shell dumpsys accessibility | grep -E "Bound services|Enabled services|Crashed services|Binding services"
  adb shell dumpsys window windows | grep -E "Window #|ty=|fl=|mHasSurface| frame=" | grep -A5 -E "renantalk|InputMethod"
  adb logcat -d -s RenanTalk:V AndroidRuntime:E | tail -n 30
}

# o aviso é uma janela pequena que não recebe toque (o contorno ocupa a tela toda); espera até ~5 s por ela
aviso_na_tela() {
  local i
  for i in $(seq 1 10); do
    if janelas | awk '$5 == "passa" && $4 - $2 < 600 { a = 1 } END { exit !a }'; then return 0; fi
    sleep 0.3
  done
  return 1
}

# segura a bolha parada: ilha gravando; solta sem falar (emulador sem som): aviso com contorno
ilha() {
  local caixa x1 y1 x2 y2 x y larga gesto abriu=""
  caixa=$(bolha) || { falha "sem bolha para segurar"; return 1; }
  read -r x1 y1 x2 y2 <<< "$caixa"
  x=$(((x1 + x2) / 2)); y=$(((y1 + y2) / 2))
  adb logcat -c
  adb shell input swipe "$x" "$y" "$x" "$y" 6000 & gesto=$!
  sleep 3.5 # sem GPU o emulador leva segundos para terminar a animação de abrir
  larga=$(janelas | awk '$5 == "toca" { print $3 - $1; exit }')
  print "15-ilha-segurando" 0
  wait "$gesto"
  if aviso_na_tela; then nota "ok: aviso na tela ao soltar"; else falha "nenhum aviso na tela ao soltar"; fi
  print "16-aviso-ao-soltar" 1.3 # o aviso dura 2,5 s
  abriu=$(adb logcat -d -s RenanTalk | grep -o "microfone abriu em [0-9]* ms")
  if [ -n "$abriu" ]; then nota "ok: gravou ($abriu)"; else falha "o microfone não abriu ao segurar a bolha"; fi
  if [ "${larga:-0}" -gt $(((x2 - x1) * 2)) ]; then nota "ok: a ilha abriu (${larga} px; bolha $((x2 - x1)) px)"
  else falha "a ilha não abriu (${larga:-0} px; bolha $((x2 - x1)) px)"; fi
  sleep 6
  print "17-bolha-depois-do-aviso"
}

adb install -r "$APK" >/dev/null || { echo "::error::não instalou o APK"; exit 1; }
adb shell settings put system screen_off_timeout 1800000
adb shell settings put secure show_ime_with_hard_keyboard 1
adb shell settings put global hide_error_dialogs 1

recem_instalado
liberado
prova --es chave "$CHAVE_FALSA"
tela_inteira
parear
teclado_e_bolha
ilha

rm -f "$OUT/ui.xml" "$OUT/janelas.txt"
n=$(find "$OUT" -name '*.png' | wc -l)
nota "$n prints, $falhas falhas"
[ "$n" -gt 0 ] && [ "$falhas" -eq 0 ]
