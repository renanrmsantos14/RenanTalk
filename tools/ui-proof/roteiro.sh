#!/usr/bin/env bash
# Prova de UI no emulador: instala o APK debug, percorre a tela do app, o teclado com a bolha e a ilha,
# confere o que aparece e grava os prints em $OUT. Roda dentro do android-emulator-runner (adb já conectado).
# Mudou a tela? Os textos esperados estão nas tabelas abaixo; os passos, nas funções de cada estado.
# Vale para o Android 14 e o 15 (no 15 a janela ocupa a tela toda e o app é que desvia das barras e do teclado).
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

# ---------- textos esperados ----------
RECEM=("Faltam 3 passos." "Permitir o microfone" "Permitir" "Ligar a aba" "Ligar" "Cadastrar a chave" "Colar a chave")
SEM_CHAVE=("Falta a chave." "Microfone: ok" "Aba: ok" "Chave: falta" "Colar a chave")
COLAR_CHAVE=("Cole a chave (gsk_…)" "Validar e salvar")
PRONTO=("Pronto." "Microfone: ok" "Aba: ok" "Chave: ok" "Fale aqui…" "Ditar"
        "…${CHAVE_FALSA: -4}" "Ligada")
# linhas que abrem ali mesmo: o primeiro texto é o nome da linha (o roteiro toca nele), o resto aparece com ela aberta
ACESSIBILIDADE=("Acessibilidade" "Desligar agora")
CHAVE=("Chave Groq" "Cole a chave (gsk_…)" "Validar e salvar")
VOCAB_PADRAO=("Vocabulário" "Remover Betinhos" "Adicionar")
VOCAB_VAZIO=("Vocabulário" "Nenhum termo" "Nenhum termo ainda." "Adicionar")
TERMOS=(Galeao Congonhas)
VOCAB_CHEIO=("Vocabulário" "2 termos" "Remover ${TERMOS[0]}" "Remover ${TERMOS[1]}")
MIC_SEM_PC=("Microfone do PC" "Não pareado" "Ler QR do PC" "Colar código")
MIC_DIALOGO=("Parear com este PC?" "Parear" "Cancelar")
MIC_PAREADO=("Microfone do PC" "Pareado, desligado" "Ler QR do PC")
ATUALIZACAO=("Atualização" "Versão instalada: v9999.0.0 · dev" "Procurar atualização")
ESCONDIDOS_VAZIO=("Apps sem a aba" "Nenhum app escondido.")
ESCONDIDOS_UM=("Apps sem a aba" "1 app")
OFFLINE_SEM=("Modelo offline" "Não baixado" "Baixar (34 MB)")
OFFLINE_COM=("Modelo offline" "Pronto" "Apagar (39 MB)")
PILULA="Ditar" # a pílula do campo de teste: abre o teclado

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

topo() { local i; for i in 1 2 3 4 5; do adb shell input swipe 1060 700 1060 2000 100; done; sleep 1.5; }
fim()  { local i; for i in 1 2 3; do adb shell input swipe 1060 1700 1060 500 100; done; sleep 1.5; }

teclado_aberto() { [[ $(adb shell dumpsys input_method) == *"mInputShown=true"* ]]; }
fechar_teclado() { if teclado_aberto; then adb shell input keyevent KEYCODE_BACK; sleep 1.5; fi; }
# linha print "Nome da linha" "Texto"...: toca na linha (ela abre e fecha a que estava aberta), fotografa e confere
linha() {
  local nome=$1; shift
  toque "$1" 1.5 || return 1
  if teclado_aberto; then falha "o teclado abriu só de abrir a linha \"$1\""; fechar_teclado; fi
  print "$nome"; confere "$@"
}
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
  print "02-falta-a-chave"
  confere "${SEM_CHAVE[@]}"
  # o passo que falta abre a linha da chave já com o teclado
  toque "Colar a chave" 3
  if teclado_aberto; then nota "ok: \"Colar a chave\" abriu o teclado"
  else falha "\"Colar a chave\" não abriu o teclado"; fi
  print "03-colar-a-chave" 0.5
  confere "${COLAR_CHAVE[@]}"
  fechar_teclado
}

# grava no app pelo receptor do APK debug ($@ = extras) e recria a tela
prova() {
  adb shell am broadcast -n "$PKG/com.renantalk.ProvaChave" "$@" >/dev/null
  sleep 1
  abrir
}

tela_inteira() {
  print "04-pronto"
  confere "${PRONTO[@]}"
  linha "05-acessibilidade" "${ACESSIBILIDADE[@]}"
  linha "06-chave" "${CHAVE[@]}"
  linha "07-vocabulario-padrao" "${VOCAB_PADRAO[@]}"
  prova --ez sem_vocabulario true
  linha "08-vocabulario-vazio" "${VOCAB_VAZIO[@]}"
  vocabulario
  print "09-vocabulario-2-termos"
  confere "${VOCAB_CHEIO[@]}"
  linha "10-microfone-nao-pareado" "${MIC_SEM_PC[@]}"
  fim # a última linha fica abaixo da dobra
  linha "11-atualizacao" "${ATUALIZACAO[@]}"
  linha "11a-apps-sem-aba-vazio" "${ESCONDIDOS_VAZIO[@]}"
  prova --es esconder com.android.settings
  linha "11b-apps-sem-aba-um" "${ESCONDIDOS_UM[@]}"
}

# baixa o modelo de verdade e transcreve, no Android do emulador e sem rede, um áudio em português
offline() {
  local i ouvido
  linha "11c-offline-nao-baixado" "${OFFLINE_SEM[@]}"
  toque "Baixar (34 MB)" 0
  print "11d-offline-baixando" 0.4
  for i in $(seq 30); do alvo "Apagar (39 MB)" >/dev/null && break; sleep 2; done
  confere "${OFFLINE_COM[@]}"
  print "11e-offline-pronto"
  adb push android/motor/testes/amazonas.wav /data/local/tmp/ >/dev/null
  adb shell "cat /data/local/tmp/amazonas.wav | run-as $PKG sh -c 'mkdir -p files; cat > files/amazonas.wav'"
  adb shell cmd connectivity airplane-mode enable
  adb logcat -c
  adb shell am broadcast -n "$PKG/com.renantalk.ProvaChave" --es transcrever amazonas.wav >/dev/null
  for i in $(seq 30); do
    ouvido=$(adb logcat -d -s RenanTalk | grep -o "prova offline: .*")
    [ "$(grep -c . <<< "$ouvido")" -ge 2 ] && break; sleep 1
  done
  if grep -qi "rio mais largo da terra" <<< "$ouvido"; then nota "ok: transcreveu sem rede: $ouvido"
  else diagnostico; falha "não transcreveu sem rede: ${ouvido:-nada no log}"; fi
  # o mesmo áudio pelo caminho do ditado: a Groq falha, o modelo entra e o texto cai no campo de teste
  teclado_e_bolha "11f-offline-teclado"
  adb shell am broadcast -n "$PKG/com.renantalk.ProvaChave" --es ditar amazonas.wav >/dev/null
  for i in $(seq 20); do adb logcat -d -s RenanTalk | grep -q "formato=offline" && break; sleep 1; done
  print "11g-offline-ditado-no-campo" 1.5
  if arvore && grep -qi "rio mais largo da terra" "$OUT/ui.xml"; then nota "ok: o ditado sem rede entrou no campo"
  else diagnostico; falha "o ditado sem rede não entrou no campo"; fi
  adb shell cmd connectivity airplane-mode disable
  abrir
}

# com a linha Vocabulário aberta: digita com o teclado na tela (o campo e o botão têm de ficar acima dele)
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
  # o pareamento abre a linha do microfone; se não abriu, o roteiro abre
  alvo "${MIC_PAREADO[2]}" >/dev/null || toque "${MIC_PAREADO[0]}" 1.5
  print "13-microfone-pareado"
  confere "${MIC_PAREADO[@]}"
}

# a pílula "Ditar" do campo de teste abre o teclado; a bolha aparece em cima dele
teclado_e_bolha() {
  local i p nome="${1:-14-teclado-e-bolha}"
  fechar_teclado
  topo
  p=$(alvo "$PILULA") || { falha "não achei a pílula \"$PILULA\""; return 1; }
  for i in 1 2 3; do
    sleep 4 # o serviço volta depois da leitura da tela
    adb shell input tap $p; sleep 3
    if teclado_aberto && bolha >/dev/null; then nota "ok: teclado aberto e bolha na tela"; break; fi
    if [ "$i" = 3 ]; then diagnostico; falha "a bolha não apareceu em cima do teclado"; else fechar_teclado; fi
  done
  print "$nome" 0.5
}

# o que ajuda a entender uma bolha ausente
diagnostico() {
  adb shell dumpsys input_method | grep -o "mInputShown=[a-z]*"
  adb shell dumpsys accessibility | grep -E "Bound services|Enabled services|Crashed services|Binding services"
  adb shell dumpsys window windows | grep -E "Window #|ty=|fl=|mHasSurface| frame=" | grep -A5 -E "renantalk|InputMethod"
  adb logcat -d -s RenanTalk:V AndroidRuntime:E | tail -n 30
}

# janelas tocáveis pequenas: a bolha e, com aviso na tela, a legenda
pequenas() { janelas | awk '$5 == "toca" && $4 - $2 < 600'; }

# o "Não ouvi sua voz" recebe toque (Reanalisar): é a segunda janela pequena; espera até ~5 s por ela
aviso_na_tela() {
  local i
  for i in $(seq 1 10); do
    if [ "$(pequenas | wc -l)" -ge 2 ]; then return 0; fi
    sleep 0.3
  done
  return 1
}

# toque no aviso "Não ouvi sua voz. Toque para reanalisar.": o mesmo áudio vai direto para a transcrição. A chave é
# falsa, então a Groq recusa: o que se prova é o envio (o log "tempos:" só sai depois dele, com o tamanho do áudio).
reanalisar() {
  local x1 y1 x2 y2 i envio=""
  # sem o aviso, a única janela pequena é a bolha: o toque começaria outra gravação
  if [ "$(pequenas | wc -l)" -lt 2 ]; then falha "sem aviso para tocar em Reanalisar"; return 1; fi
  # a legenda é a janela tocável de cima; a de baixo é a bolha
  read -r x1 y1 x2 y2 _ < <(pequenas | sort -n -k2 | head -n 1)
  adb shell input tap $(((x1 + x2) / 2)) $(((y1 + y2) / 2))
  print "$1b-reanalisando" 0
  for i in $(seq 1 30); do
    envio=$(adb logcat -d -s RenanTalk | grep -o "tempos: .*") && break
    sleep 0.5
  done
  if [ -n "$envio" ]; then nota "ok: Reanalisar mandou o áudio ($envio)"; else falha "tocar em Reanalisar não mandou o áudio"; fi
}

# toque na folga transparente em volta da pílula (a janela é maior que ela): não pode abrir a ilha
folga() {
  local caixa x1 y1 x2 y2 larga
  caixa=$(bolha) || { falha "sem bolha para tocar na folga"; return 1; }
  read -r x1 y1 x2 y2 <<< "$caixa"
  adb shell input tap $((x1 + 8)) $(((y1 + y2) / 2)); sleep 2.5
  larga=$(janelas | awk '$5 == "toca" { print $3 - $1; exit }')
  if [ "${larga:-0}" = $((x2 - x1)) ]; then nota "ok: toque na folga da bolha não abriu a ilha"
  else falha "toque na folga abriu a ilha (${larga:-0} px; bolha $((x2 - x1)) px)"; fi
}

# segura a bolha parada: ilha gravando; solta sem falar (emulador sem som): aviso com contorno
# $1 = prefixo dos prints (a passada do tema claro usa outro)
ilha() {
  local caixa x1 y1 x2 y2 x y larga gesto abriu="" p="${1:-}"
  caixa=$(bolha) || { falha "sem bolha para segurar"; return 1; }
  read -r x1 y1 x2 y2 <<< "$caixa"
  x=$(((x1 + x2) / 2)); y=$(((y1 + y2) / 2))
  adb logcat -c
  adb shell input swipe "$x" "$y" "$x" "$y" 6000 & gesto=$!
  sleep 3.5 # sem GPU o emulador leva segundos para terminar a animação de abrir
  larga=$(janelas | awk '$5 == "toca" { print $3 - $1; exit }')
  print "${p:-15-}ilha-segurando" 0
  wait "$gesto"
  if aviso_na_tela; then nota "ok: aviso de reanalisar na tela ao soltar"; else falha "nenhum aviso de reanalisar na tela ao soltar"; fi
  print "${p:-16-}aviso-ao-soltar" 1.3 # o aviso fica 10 s
  reanalisar "${p:-16-}"
  abriu=$(adb logcat -d -s RenanTalk | grep -o "microfone abriu em [0-9]* ms")
  if [ -n "$abriu" ]; then nota "ok: gravou ($abriu)"; else falha "o microfone não abriu ao segurar a bolha"; fi
  if [ "${larga:-0}" -gt $(((x2 - x1) * 2)) ]; then nota "ok: a ilha abriu (${larga} px; bolha $((x2 - x1)) px)"
  else falha "a ilha não abriu (${larga:-0} px; bolha $((x2 - x1)) px)"; fi
  sleep 11 # a chave falsa é recusada e oferece reenviar por 10 s
  print "${p:-17-}bolha-depois-do-aviso"
}

# o celular troca para o tema claro com o app aberto e a bolha na tela: a tela e a bolha acompanham
claro() {
  adb shell cmd uimode night no; sleep 4
  fechar_teclado
  abrir
  topo
  if [[ $(adb shell cmd uimode night) == *"no"* ]]; then nota "ok: celular no tema claro"
  else falha "o celular não trocou para o tema claro"; fi
  confere "${PRONTO[@]}"
  print "18-claro-pronto"
  linha "19-claro-vocabulario" "${VOCAB_CHEIO[@]}"
  teclado_e_bolha "20-claro-teclado-e-bolha"
  ilha "claro-"
}

adb install -r "$APK" >/dev/null || { echo "::error::não instalou o APK"; exit 1; }
adb shell settings put system screen_off_timeout 1800000
adb shell settings put secure show_ime_with_hard_keyboard 1
adb shell settings put global hide_error_dialogs 1
# No Android 15 o launcher do emulador às vezes trava no boot e o aviso "Quickstep isn't responding" fica por
# cima de tudo (o ajuste acima não fecha um aviso que já abriu): fecha antes de abrir o app.
for _ in 1 2 3; do
  p=$(alvo "Close app") || break
  nota "aviso do sistema na tela: fechando"
  adb shell input tap $p; sleep 3
done

adb shell cmd uimode night yes # a passada principal é no escuro; o claro vem no fim, trocando com o app aberto
recem_instalado
liberado
prova --es chave "$CHAVE_FALSA"
tela_inteira
offline
parear
teclado_e_bolha
folga
ilha
claro

rm -f "$OUT/ui.xml" "$OUT/janelas.txt"
n=$(find "$OUT" -name '*.png' | wc -l)
nota "$n prints, $falhas falhas"
[ "$n" -gt 0 ] && [ "$falhas" -eq 0 ]
