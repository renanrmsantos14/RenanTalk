# Índice das skills de verificação
- verificar-janela | app/ui/**, config/**, app/configuracoes.py | janela de configurações (Tauri): abas Início, Histórico, Vocabulário, Substituições, Escrita com IA, Ditado e som, Aparência, Celular (microfone do celular, só Windows), Chave Groq
- verificar-ditado | app/*.py, app/*.pyw, app/VERSION, tests/**, .github/** | app da bandeja: atalhos (ditar, colar, traduzir), colar último, histórico gravado, ajustes, IA no texto, luz, microfone do celular (`app/microfone.py`), testes
- verificar-ambiente-cloud | scripts/cloud-setup.sh, .claude/hooks/**, .claude/settings.json, requirements.txt, .gitignore (.claude/, .venv/), CLAUDE.md (seção Ambiente cloud) | preparo da VM das sessões cloud: hook SessionStart, apt GTK/PortAudio, .venv, sintaxe, imports, suíte
- verificar-android | android/** | app Android no aparelho via adb: bolha, ilha, contorno, gravador, microfone do celular (pareamento e serviço); travadas por gfxinfo framestats
- verificar-icones | assets/**, app/icones/**, config/icons/** | ícone do app: SVG fonte, gerador, PNG/ICO/BGRA do PC e as cópias do desenho na janela e no Android
