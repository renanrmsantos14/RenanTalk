# Microfone do PC

- Objetivo: ligar "Microfone do PC" no RenanTalk do celular e a voz chegar como microfone no Windows
- Pronto quando: Renan fala no celular e a barra do microfone se mexe nas configurações de som do Windows
- Fora do escopo: webcam, internet, USB, driver próprio, Linux
- Nível: 2 (app Android, PC e rede)
- Etapa: 6 de 7 Revisar e verificar
- Próximo passo: CI do PR 39 e teste no celular real · sozinho / com você
- Branch e PR: feat/microfone-pc · https://github.com/renanrmsantos14/RenanTalk/pull/39
- Protótipo: sem protótipo
- Go: 16/12/2026 17:27 por Renan (clique no card)
- PROD: ainda não
- Atualizado: 16/12/2026 17:26

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 16/12/2026 | Fica dentro do RenanTalk, não vira app novo | já tem Android nativo e app de PC | Renan |
| 16/12/2026 | Wi-Fi com QR code | mais simples que USB | Renan |
| 16/12/2026 | Liga só dentro do app | não misturar com o ditado | Renan |
| 18/12/2026 | Também liga e desliga pelo atalho de segurar o ícone | pedido do Renan: ligar sem abrir a tela; sem PC pareado ou sem permissão, o atalho abre o app | Renan |
| 18/12/2026 | Atalhos do ícone com desenho próprio, nome curto e estado ("Mic PC · on/off", "Acessib. · on/off") | pedido do Renan: ver de relance se está ligado; o atalho é republicado quando o microfone ou a acessibilidade ligam e desligam | Renan |
| 16/12/2026 | VB-CABLE como microfone virtual | driver próprio exige assinatura | Renan (contrato) |

## Tarefas e provas
| # | Tarefa | Depende de | Cenário (ação → resultado) | Prova | Nível | Resultado |
|---|---|---|---|---|---|---|
| 1 | Protocolo e receptor no PC (Opus) | - | 5, 6 | testes unitários e envio local até CABLE Output | 4 | |
| 2 | Seção na janela do PC (tela: ui-regras; Sonnet) | 1 | 1, 6 | print da janela | 4 | |
| 3 | Serviço, pareamento e botão no Android (tela: ui-regras; Sonnet) | 1 | 2, 7 | testes e APK no CI | 4 | |
| 4 | Ponta a ponta no celular real | 2, 3 | 3, 4, 8 | medição de nível no Windows | 5 | |

## Pendências e fora de escopo
- Atalho no painel de notificações; cabo USB.

## Retro
-
