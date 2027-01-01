# Ditado mais rápido e offline

- Objetivo: ditado mais rápido (desktop e Android) e com modo offline.
- Pronto quando: o log mostra o tempo de cada etapa antes e depois, testes verdes no CI e PR aberto.
- Fora do escopo: IA no texto, turbo, mãos livres, "aperta enter", comando sobre seleção (outra sessão).
- Nível: 2 (várias áreas, dependência nova, desktop e Android)
- Etapa: 6 de 7 Verificar
- Próximo passo: CI verde no PR; depois medição na máquina do Renan · sozinho
- Branch e PR: claude/187fff02-bbjvos · ainda não
- Protótipo: sem protótipo (sem dúvida de UI além de um botão)
- Go: 15/12/2026 12:20 por Renan (repassado pela sessão T3)
- PROD: ainda não
- Atualizado: 15/12/2026 12:43

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 15/12/2026 | Offline só no desktop, só sem rede, modelo baixado por botão | 488 MB não cabem no instalador; Groq segue mais precisa em pt-BR | Renan |
| 15/12/2026 | Pedaços só acima de 20 s, ≥10 s cada, cortados em pausa do VAD | Groq cobra 10 s mínimos por chamada | Renan |
| 01/01/2027 | TinyASR pt no lugar do Parakeet, baixado na abertura, também sem cota | [barra-ditado](../barra-ditado/estado.md) | Renan |
| 15/12/2026 | sherpa-onnx para VAD e Parakeet | Uma lib para os dois, Python e Android | Renan |
| 15/12/2026 | FLAC no desktop via `soundfile`, Android via `MediaCodec` | sherpa-onnx não codifica FLAC | Claude (no Go) |
| 15/12/2026 | Android fica com 1, 2 e 4; VAD, pedaços e offline viram pendência | AAR do sherpa-onnx não verificável da VM (403 no repo) | Claude (no Go) |

## Tarefas e provas
| # | Tarefa | Depende de | Cenário (ação → resultado) | Prova | Nível | Resultado |
|---|---|---|---|---|---|---|
| 1 | Tempos por etapa no log (desktop) | — | ditar → linha `tempos:` no log | teste unitário com Groq simulada | Sonnet | ok: `test_linha_tempos` (+ prompt com contexto) |
| 2 | `app/rede.py` conexão reaproveitada + pré-aquecimento | 1 | 2 ditados → 1 conexão TLS | teste com servidor HTTPS local | Sonnet | ok: 9 testes em `Rede` (conexão falsa; sem servidor HTTPS local) |
| 3 | `app/audio.py` VAD Silero + fallback de pico | — | silêncio → descarta; fala → corta bordas | teste com áudio sintético e modelo baixado | Sonnet | ok: testes sem VAD + VAD real no scratchpad (65–96 ms p/ 23–33 s) |
| 4 | FLAC via soundfile + fallback WAV | — | envio → `audio.flac` menor que WAV | teste de ida e volta | Sonnet | ok: FLAC sem perda, 28–43% menor que WAV |
| 5 | Pedaços >20 s em paralelo | 2, 3, 4 | 30 s com pausa → 2 chamadas, texto na ordem | teste com Groq simulada | Sonnet | ok: 5 testes em `Fatiador` |
| 6 | Offline Parakeet + botão na janela | 3 | sem rede → texto do Parakeet; botão baixa | teste com rede falhando; print da janela | Sonnet | ok: `offline_cli.py` + comandos Tauri; 6 testes; print dos 4 estados (Chromium, Tauri simulado); cargo só no CI |
| 7 | Android: tempos, pré-aquecimento, FLAC | — | Logcat `tempos:`; envio FLAC | `testDebugUnitTest` no CI | Sonnet | ok: Flac.kt, aquecer, tempos no BolhaService, WAV de volta em 400/415; Gradle só no CI |
| 8 | Revisão, qualidade, verificação, PR | 1–7 | — | CI verde | Opus | revisão: 6 importantes + 4 nits corrigidos (exceto sherpa-onnx opcional); 172 testes, só o do microfone falha |
| 9 | Medição antes/depois na máquina do Renan | 8 | 5 ditados main vs branch | linhas `tempos:` | sessão local | |
| — | Pronto: log com tempos antes/depois, CI verde | | | | | |

## Pendências e fora de escopo
- Android: VAD, pedaços e offline (AAR sherpa-onnx).
- `sherpa-onnx` obrigatório no `requirements.txt`: Python sem wheel quebraria a instalação; avaliar tornar opcional.
- Second brain indisponível na VM: registrar depois.
- `test_microfone_inexistente_abre_padrao_e_loga` falha em VM sem placa de som (já falhava na main).
- `scripts/cloud-setup.sh` cria a `.venv` com o python3 padrão (3.13), mas o GTK do apt é do 3.12: corrigir.

## Retro
-
