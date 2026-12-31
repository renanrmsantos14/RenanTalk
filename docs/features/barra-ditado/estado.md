# Barra do ditado e detecção de voz

- Objetivo: a barra do ditado sempre diz o que está acontecendo, no PC e no celular, e nenhuma fala se perde por "não ouvi".
- Pronto quando: um ditado em voz baixa vira texto no PC e no celular, e um "não ouvi" mostra Reanalisar e deixa o áudio guardado no aparelho.
- Fora do escopo: barra nova no Linux (a luz atual continua; a detecção nova vale lá também); trocar o serviço de transcrição.
- Nível: 2 (PC e Android, vários fluxos)
- Etapa: 5 de 7 Construir
- Próximo passo: merge do PR 60 (ok do Renan), provar C2, C4 e C6 no celular dele e abrir a tarefa 3, barra no PC (`app/luz.py`), em sessão nova
- Branch e PR: feat/barra-ditado · https://github.com/renanrmsantos14/RenanTalk/pull/60 (tarefas 1 e 2)
- Protótipo: A. Fita, com o número da A (`prototipo.html`; B e C recusadas)
- Conceito: retorno do sistema · o áudio corre como uma fita e, ao enviar, a própria gravação fica na barra enquanto uma luz a percorre até virar texto
- Direção: âncora na ilha atual do Android; cena: por cima de qualquer app, claro ou escuro; barra sempre escura com um azul de ação; assinatura: a gravação que vira carregamento. Inventário que continua: cor, posição, liga/desliga, bandeira do inglês, mãos livres
- Go: 31/12/2026 23:25 por Renan (card)
- PROD: ainda não (o merge na main publica a versão)
- Atualizado: 31/12/2026 23:30

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 31/12/2026 | A luz do PC vira uma barra parecida com a do celular | hoje ela se mexe com ruído e não informa nada | Renan |
| 31/12/2026 | Desenho A (Fita) e número da A | escolha no card | Renan |
| 31/12/2026 | Reanalisar no "não ouvi" e gravar esses áudios como log | voz real recusada no PC e no celular | Renan |
| 31/12/2026 | Guardar os últimos 50 áudios, por até 30 dias, só no aparelho, com botão de apagar | limite de espaço e privacidade | assumido |

## Tarefas e provas
| # | Tarefa | Depende de | Cenários (IDs da spec) | Modelo | Feita |
|---|---|---|---|---|---|
| 1 | Detecção, áudios guardados e reanálise no PC (`app/audio.py`, `app/ditado.pyw`) | — | C1, C3, C5 | sessão principal | 31/12/2026 |
| 2 | Detecção, áudios guardados e reanálise no Android (`Regras.kt`, `BolhaService.kt`, `ConfigActivity.kt`) | — | C2, C4, C6 | sessão principal | código 31/12/2026; falta celular real |
| 3 | Barra no PC (`app/luz.py`) (tela: design-ui) | 1 | C3, C7, C9, C10 | sessão principal | |
| 4 | Barra no Android (`IlhaView.kt`) (tela: design-ui) | 2 | C4, C8, C9 | sessão principal | |
| 5 | Seletor de microfone com nível e nome do celular (`app/ui/index.html`) (tela: design-ui) | — | C11 | sessão principal | |

## Pendências e fora de escopo
- Por que o microfone Realtek não gera fala reconhecível: sem causa confirmada; os áudios guardados vão mostrar.

## Retro
-
