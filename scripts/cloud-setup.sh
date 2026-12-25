#!/usr/bin/env bash
# Prepara a VM das sessões cloud do Claude Code (chamado por .claude/hooks/session-start.sh). Idempotente.
# O que entra e o que fica no CI: seção "Ambiente cloud" do CLAUDE.md.
set -euo pipefail
log() { printf '\n[cloud-setup] %s\n' "$*"; }

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT"

# ---------- Pacotes do sistema ----------
# GTK/cairo (python3-gi) não vêm do pip, e o sounddevice do PyPI não traz a PortAudio no Linux.
# Os testes que carregam app/ditado.pyw precisam dos dois e de um X: o xvfb (rodam sem tela e sem microfone).
# Best effort: sem root/apt ou sem rede, o setup segue e a suíte acusa no resumo final.
APT_PKGS="python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 libportaudio2 xvfb xauth"
instalar() {
  [ $# -gt 0 ] || return 0
  if [ "$(id -u)" = 0 ] && command -v apt-get >/dev/null; then
    # dpkg --configure -a: um apt morto pelo timeout numa execução anterior deixa o dpkg travado.
    { timeout 60 dpkg --configure -a; timeout 90 apt-get update -qq && DEBIAN_FRONTEND=noninteractive timeout 180 apt-get install -y -qq --no-install-recommends "$@"; } >/dev/null 2>&1 \
      || log "AVISO: apt não instalou: $*"
  else
    log "AVISO: faltam $* e não há root/apt para instalar"
  fi
}
FALTA=""
for p in $APT_PKGS; do dpkg -s "$p" >/dev/null 2>&1 || FALTA="$FALTA $p"; done
# shellcheck disable=SC2086
instalar $FALTA

# ---------- Python ----------
# O apt compila o python3-gi para o Python da distro, e /usr/bin/python3 pode apontar para outro
# mais novo (3.13 sobre 3.12): usa o primeiro que importa gi e cairo. O venv enxerga esses pacotes.
PY=/usr/bin/python3
for c in /usr/bin/python3 /usr/bin/python3.[0-9] /usr/bin/python3.[0-9][0-9]; do
  if [ -x "$c" ] && "$c" -c "import gi, cairo" >/dev/null 2>&1; then PY="$c"; break; fi
done
# O nome do pacote do venv acompanha o do Python (python3.12-venv); o que importa é o ensurepip.
"$PY" -c "import ensurepip" >/dev/null 2>&1 || instalar "$(basename "$PY")-venv"
# Um .venv sem pip (venv interrompido por falta de ensurepip) também é recriado, senão o pip falha para sempre.
# Idem um .venv de outra versão do Python, que não enxergaria o gi.
VER='import sys; print(sys.version_info[:2])'
{ grep -qs '^include-system-site-packages = true' .venv/pyvenv.cfg && .venv/bin/python -m pip --version >/dev/null 2>&1 \
  && [ "$(.venv/bin/python -c "$VER")" = "$("$PY" -c "$VER")" ]; } || rm -rf .venv
[ -x .venv/bin/python ] || "$PY" -m venv --system-site-packages .venv
# shellcheck disable=SC1091
. .venv/bin/activate
# No Linux só entram numpy, sounddevice e python-xlib (keyboard e pycaw são só Windows).
# Timeouts (apt 330 s, pip 300 s, suíte 120 s) cabem nos 900 s do hook: rede lenta vira FALHOU no
# resumo, não um hook morto sem aviso.
timeout 300 python -m pip install -q --disable-pip-version-check -r requirements.txt
log "Python $(python --version 2>&1 | cut -d' ' -f2) em .venv"
if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  grep -qs '# cloud-setup: venv$' "$CLAUDE_ENV_FILE" \
    || echo "export PATH=\"$ROOT/.venv/bin:\$PATH\"  # cloud-setup: venv" >> "$CLAUDE_ENV_FILE"
fi

# ---------- Checagem rápida ----------
python -m py_compile app/*.py app/*.pyw
# Barreira fatal (a suíte abaixo não é): módulos que não abrem janela, bandeja nem microfone.
(cd app && python -c 'import comum, ajustes, historico, escrita, corrigir, substituicoes, sugestoes, atualizador, bandeira')
# Mesma checagem do passo "Checar sintaxe do JavaScript das telas" do release.yml.
if command -v node >/dev/null; then
  JS="$(mktemp --suffix=.js)"; trap 'rm -f "$JS"' EXIT
  for f in app/ui/*.html; do
    python -c "import re,sys; print('\n;\n'.join(re.findall(r'<script>(.*?)</script>', open(sys.argv[1], encoding='utf-8').read(), re.S)))" "$f" > "$JS"
    node --check "$JS"
  done
fi

# Suíte (stdlib + mocks, ~15 s, X virtual). Não derruba o setup: o resultado vai no resumo.
XVFB=""; command -v xvfb-run >/dev/null && XVFB="xvfb-run -a"
# shellcheck disable=SC2086
if SUITE="$(env -u DISPLAY -u WAYLAND_DISPLAY timeout 120 $XVFB python -m unittest discover -s tests 2>&1)"; then
  SUITE_RES="OK ($(printf '%s\n' "$SUITE" | sed -n 's/^Ran \([0-9]*\) tests\{0,1\} .*/\1/p') testes)"
else
  printf '%s\n' "$SUITE" | grep -E '^(ERROR|FAIL):|Error:' | head -20 || true   # sem linha casada (timeout, crash) não derruba o setup
  SUITE_RES="FALHOU (detalhes acima no log)"
fi

log "Pronto. Suíte: $SUITE_RES. Rodar: xvfb-run -a python -m unittest discover -s tests. Janela (cargo), Android (Gradle) e release só no CI."
