# Spec · Modelo offline no Android

- Projeto: feature avulsa
- Objetivo: o ditado do celular continua funcionando sem internet ou sem cota da Groq
- Fora do escopo: trocar a Groq como principal, outros idiomas, texto ao vivo, mudar o motor do PC

## Cenários de aceite
| ID | Cenário (ação → resultado) | Estado | Prova |
|---|---|---|---|
| C1 | Tocar em "Baixar" → mostra o andamento e termina em "Pronto" | em andamento | — |
| C2 | Ditar sem internet → o texto sai do modelo do celular | em andamento | — |
| C3 | Groq sem cota (429) ou fora do ar → o texto sai do modelo do celular | em andamento | — |
| C4 | Chave recusada → continua avisando o erro da chave | em andamento | — |
| C5 | O modelo não ouviu nada → o áudio fica guardado para reenviar | em andamento | — |
| C6 | Termos do vocabulário saem mais certos no modelo offline | em andamento | — |
| C7 | Download cortado, trocado ou cancelado → não fica modelo estragado | em andamento | — |
| C8 | Ditar em modo avião no POCO X5 Pro → texto em poucos segundos | pendente | — |

## Dados e schema
Modelo em `noBackupFilesDir/offline` (39 MB); nada muda no que já existe.

## Quem depende do que muda
Envio à Groq (`BolhaService.enviar`, `Regras.comTentativas`): sem modelo baixado, tudo fica como antes.

## Irreversível
Nada.
