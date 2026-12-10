#!/bin/bash
# SessionStart: roda scripts/cloud-setup.sh nas sessões cloud do Claude Code; fora da nuvem não faz nada.
set -uo pipefail
[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || exit 0

cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}"
# Log e marca de pronto podem ser trocados para testar fora da VM sem colidir com outro projeto.
LOG="${CLOUD_SETUP_LOG:-/tmp/cloud-setup.log}"
DONE="${CLOUD_SETUP_DONE:-/tmp/cloud-setup.done}"
rm -f "$DONE"
if bash scripts/cloud-setup.sh >> "$LOG" 2>&1; then
  touch "$DONE"
  grep '^\[cloud-setup\]' "$LOG" | tail -1
else
  # Não bloqueia a sessão: o resumo entra no contexto para a sessão relatar e corrigir.
  echo "[cloud-setup] FALHOU (exit $?). Últimas linhas de $LOG:"
  tail -15 "$LOG"
fi
exit 0
