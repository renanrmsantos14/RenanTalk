---
name: verificar-ambiente-cloud
description: "Verifica o preparo da VM das sessões cloud do Claude Code no RenanTalk: hook SessionStart (.claude/hooks/session-start.sh + .claude/settings.json) que roda scripts/cloud-setup.sh (apt GTK/PortAudio, .venv, sintaxe, imports, suíte). Use após mudar esses arquivos, requirements.txt de forma que afete instalação, o .gitignore de .claude/ ou a seção 'Ambiente cloud' do CLAUDE.md."
---
# Verificar ambiente cloud

## Cobre
- Código: `scripts/cloud-setup.sh`, `.claude/hooks/session-start.sh`, `.claude/settings.json` (SessionStart, matcher `startup|resume`, timeout 900 s), `.gitignore` (`.venv/`, `.claude/*` com exceções `skills/`, `hooks/`, `settings.json`), `requirements.txt`.
- Como funciona: o setup script do ambiente "Padrão" em claude.ai/code fica vazio; o hook só age com `CLAUDE_CODE_REMOTE=true`, grava em `/tmp/cloud-setup.log` (ou `$CLOUD_SETUP_LOG`), cria `/tmp/cloud-setup.done` (ou `$CLOUD_SETUP_DONE`) quando o setup termina bem e nunca trava a sessão (sai 0 mesmo com falha, com resumo `FALHOU`).
- O setup: apt best effort de `python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 libportaudio2` e `python3-venv` se faltar `ensurepip` (só faltantes, só como root); `.venv` do `/usr/bin/python3` com `--system-site-packages` (o `python3-gi` do apt só existe para o Python do sistema; um `.venv` sem essa opção é recriado); `pip install -r requirements.txt`; PATH do `.venv` no `$CLAUDE_ENV_FILE` (uma linha, marcada `# cloud-setup: venv`); `py_compile`; import dos módulos sem janela; `node --check` do JS de `app/ui/*.html`; suíte `unittest` sem display, resultado no resumo final (não derruba o setup).

## Roteiro A — Linux descartável (antes do PR)
Pasta com sufixo do projeto; nunca `rm -rf` com variável. Arquivo novo ainda não commitado: `git add -N` antes do `tar`.
```bash
T=/tmp/cloud-renantalk-<algo>; mkdir -p $T/home $T/repo
git ls-files -z | tar --null -T - -cf $T/repo.tar && tar -xf $T/repo.tar -C $T/repo && (cd $T/repo && git init -q)
cd $T/repo && export HOME=$T/home
CLAUDE_ENV_FILE=$T/env bash scripts/cloud-setup.sh > $T/r1.log 2>&1; echo "exit=$?"; tail -1 $T/r1.log
CLAUDE_ENV_FILE=$T/env bash scripts/cloud-setup.sh > $T/r2.log 2>&1; echo "exit=$?"; cat $T/env   # 1 linha só
CLOUD_SETUP_LOG=$T/h.log CLOUD_SETUP_DONE=$T/done CLAUDE_CODE_REMOTE=true CLAUDE_PROJECT_DIR=$PWD CLAUDE_ENV_FILE=$T/env bash .claude/hooks/session-start.sh; echo "exit=$?"; ls $T/done
CLOUD_SETUP_LOG=$T/h2.log CLOUD_SETUP_DONE=$T/done2 CLAUDE_PROJECT_DIR=$PWD env -u CLAUDE_CODE_REMOTE bash .claude/hooks/session-start.sh; echo "exit=$?"; ls $T/h2.log   # não existe
echo pacote-inexistente-renantalk==9.9 >> requirements.txt
CLOUD_SETUP_LOG=$T/h3.log CLOUD_SETUP_DONE=$T/done3 CLAUDE_CODE_REMOTE=true CLAUDE_PROJECT_DIR=$PWD bash .claude/hooks/session-start.sh | head -1; echo "exit=${PIPESTATUS[0]}"
```
Esperado: `exit=0` e `[cloud-setup] Pronto. Suíte: OK (N testes)…` nas duas execuções; env com uma linha; hook remoto `exit=0` com `done`; sem `CLAUDE_CODE_REMOTE` nenhum log; falha forçada `[cloud-setup] FALHOU (exit 1)…`, `exit=0`, sem `done3`.
- Pip lento nesta rede (DNS instável): 1ª execução levou ~6 min com 7 s de CPU. Não é o script.
- Sem root, o apt é pulado com `AVISO: faltam …`; na máquina do Renan os pacotes já existem.

## Roteiro B — sessão cloud nova (depois do merge na `main`)
Só a `main` vale para sessões novas (`t3_cloud_session_start` com `baseBranch: "origin/main"`, ambiente "Padrão"). Somente leitura, sem rodar o setup à mão:
- `ls /tmp/cloud-setup.done` existe; `tail -1 /tmp/cloud-setup.log` → `[cloud-setup] Pronto. Suíte: OK (…)`; `grep -c 'AVISO\|ERRO\|FALHOU' /tmp/cloud-setup.log` → 0 (um `AVISO: apt` diz qual pacote a rede bloqueou).
- `which python` → `<repo>/.venv/bin/python`; `python -c 'import gi, cairo, sounddevice'` sem erro.
- Registre na seção "Ambiente cloud" do `CLAUDE.md` a duração do hook e o que falhou.

## Não verificável na VM
Microfone, atalho global, bandeja, janela Tauri (cargo/WebKitGTK), luz na tela, colar no app em foco, APK no aparelho, `instalar.sh`/`instalar.ps1`, Groq real (chave fica só na máquina do usuário).
