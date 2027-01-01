# RenanTalk

Ditado por voz com Groq: app de bandeja em Python (`app/`), janela de configurações em Rust/Tauri (`config/`, tela em `app/ui/index.html`), barra do ditado do Windows em Rust com GDI+ (`barra/`) e app Android (`android/`, Gradle Kotlin DSL). Release automático pelo `.github/workflows/release.yml` a cada merge na `main` que mexe em `app/`, `config/`, `barra/`, `android/` ou `requirements.txt`.

## Testes
- Python: `python3 -m unittest discover -s tests` (stdlib + mocks; os testes isolam `XDG_CONFIG_HOME`/`APPDATA`).
- Verificação por área: `.claude/skills/verificar-index.md`.

## Ambiente cloud
- Ambiente "Padrão" de claude.ai/code, sem variável nem segredo. O hook SessionStart (`.claude/hooks/session-start.sh`) roda `scripts/cloud-setup.sh` só com `CLAUDE_CODE_REMOTE=true`; log em `/tmp/cloud-setup.log`, `/tmp/cloud-setup.done` quando termina bem. Falha não trava a sessão: o resumo `[cloud-setup] FALHOU …` aparece no contexto.
- O setup instala pelo apt, se faltar, `python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 libportaudio2` e `python3-venv` se faltar `ensurepip` (GTK e PortAudio não vêm do pip; os testes que carregam `app/ditado.pyw` precisam deles), cria `.venv` com `--system-site-packages`, instala o `requirements.txt` e roda sintaxe, imports, JS das telas e a suíte.
- Roda na VM: nada provado numa VM cloud ainda (só depois do merge). Provado num Linux descartável (Python 3.12, HOME limpo): setup idempotente, `py_compile`, imports sem janela, `node --check` das telas e `python -m unittest discover -s tests` sem display (129 testes OK em 10/12/2026).
- Não verificável na VM: microfone, atalho global, bandeja, luz, colar no app em foco, janela Tauri (cargo + WebKitGTK), APK no aparelho, `instalar.sh`/`instalar.ps1`, Groq real.
- Android: o setup não instala SDK nem JDK; Gradle (`testDebugUnitTest`, `assembleDebug`) e o APK ficam no CI. Se o SDK cabe e baixa na VM: não verificado.
- Proibido na nuvem: criar tag ou release (`gh release`, push de tag `v*`), publicar, assinar APK ou tocar em keystore, rodar `instalar.sh`/`instalar.ps1`, e gravar chave Groq ou qualquer segredo. Verificação do preparo: skill `verificar-ambiente-cloud`.
