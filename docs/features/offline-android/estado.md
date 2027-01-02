# Modelo offline no Android

- Objetivo: o ditado do celular continua funcionando sem internet ou sem cota da Groq
- Pronto quando: o APK baixa o modelo e transcreve sem rede num Android, com acerto medido em português
- Fora do escopo: trocar a Groq como principal, outros idiomas, texto ao vivo, mudar o motor do PC
- Nível: 2 (motor nativo novo no app)
- Etapa: 5 de 7 Construir
- Próximo passo: CI verde, depois o `ok` do Renan para o merge · sozinho
- Branch e PR: feat/offline-android · [#72](https://github.com/renanrmsantos14/RenanTalk/pull/72)
- Protótipo: sem protótipo (Renan escolheu a versão completa direto)
- Conceito: conceito da tela atual
- Direção: não se aplica
- Go: 02/01/2027 16:53 por Renan (card "Fazer a versão completa direto")
- PROD: ainda não
- Atualizado: 02/01/2027 16:53

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 02/01/2027 | Versão completa num PR só: baixar, usar sem rede ou cota, vocabulário | card | Renan |
| 02/01/2027 | Motor próprio do TinyASR (Rust), não o sherpa-onnx do PC | 32 MB contra 55 MB, menos memória, aceita vocabulário | Claude |
| 02/01/2027 | Download por botão, não sozinho como no PC | dados móveis | assumido |
| 02/01/2027 | Modelo fixado numa versão do Hugging Face e conferido por SHA-256 | arquivo trocado na origem não entra no app | Claude |
| 02/01/2027 | O CI falha acima de 7% de palavras erradas | medido 5,8% sem vocabulário | Claude |

## Pendências e fora de escopo
- Velocidade no POCO X5 Pro: só no aparelho (C8)
