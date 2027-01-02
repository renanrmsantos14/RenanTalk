# Pedido de microfone entre PC e celular

- Objetivo: ligar o microfone do celular pelo PC ou pelo celular, com o outro lado confirmando e os dois mostrando que está em uso
- Pronto quando: no PC e no celular do Renan, o pedido aparece nos dois sentidos, a voz chega e os dois ícones mostram o uso
- Fora do escopo: internet, USB, Linux, trocar o desenho do ícone do Android
- Nível: 2 (app Android, PC e protocolo)
- Etapa: 6 de 7 Revisar e verificar
- Próximo passo: CI e ok do Renan no PR do Android (#73); depois prova nos aparelhos reais · com o Renan
- Branch e PR: PC, #74 (na main) · Android, t3/renantalk-android-pedido-de-microfone, #73 (aberto)
- Protótipo: docs/features/microfone-pedido/prototipo.html (aprovado)
- Conceito: Transforma, não troca · o pedido nasce no outro aparelho e, aceito, encolhe até virar a bolinha do ícone
- Direção: âncoras, a barra do ditado e a ilha do próprio app; cena, trabalhando em outro programa; cor contida, verde só para "ao vivo"; uma pergunta e dois botões; assinatura, a barra que vira bolinha
- Go: 02/01/2027 15:01 por Renan (clique no card)
- PROD: ainda não
- Atualizado: 02/01/2027 15:01

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 02/01/2027 | Contrato confirmado | card | Renan |
| 02/01/2027 | Perguntar sempre, sem "sempre permitir" | microfone nunca abre sem clique no outro aparelho | Renan |

## Tarefas e provas
| # | Tarefa | Depende de | Cenários (IDs da spec) | Modelo | Feita |
|---|---|---|---|---|---|
| 1 | Protocolo de controle e liberação da sessão no PC, com vetor fixo | - | C6, C7, C11, C12, C13 | Opus | sim |
| 2 | Barra: pergunta, espera e saída até o ícone (tela: design-ui) | - | C1, C2, C6 | Opus | sim |
| 3 | Bandeja: menu, dica e bolinha; liga 1 e 2 no ditado (tela: design-ui) | 1, 2 | C2, C3, C8, C10 | Opus | sim |
| 4 | Android: escuta, cartão, notificação, pedido e parar (tela: design-ui) | 1 | C1, C3, C4, C5, C6, C7, C9, C14, C15 | Opus | sim |
| 5 | Ponta a ponta no PC e no celular reais | 3, 4 | todos | sessão principal | |

PRs: um do PC (1 a 3), que já funciona com o app atual do celular pelo C12; outro do Android (4).

## Pendências e fora de escopo
-

## Retro
-
