# Spec · Modelo offline no Android

- Projeto: feature avulsa
- Objetivo: o ditado do celular continua funcionando sem internet ou sem cota da Groq
- Fora do escopo: trocar a Groq como principal, outros idiomas, texto ao vivo, mudar o motor do PC

## Cenários de aceite
| ID | Cenário (ação → resultado) | Estado | Prova |
|---|---|---|---|
| C1 | Tocar em "Baixar" → mostra o andamento e termina em "Pronto" | em andamento | emulador Android 14: baixou e ficou "Pronto" (print 11e); falta o print do andamento |
| C2 | Ditar sem internet → o texto sai do modelo do celular | provado | emulador Android 14 em modo avião: o texto entrou no campo (print 11g) |
| C3 | Groq sem cota (429) ou fora do ar → o texto sai do modelo do celular | provado | teste `reservaCobreRedeECotaMasNaoChave` (erro simulado, sem Groq real) |
| C4 | Chave recusada → continua avisando o erro da chave | provado | teste `reservaCobreRedeECotaMasNaoChave` |
| C5 | O modelo não ouviu nada → o áudio fica guardado para reenviar | em andamento | só por leitura do código, sem teste |
| C6 | Termos do vocabulário saem mais certos no modelo offline | provado | 150 frases FLEURS: nomes próprios certos de 85 para 104 em 118; palavras erradas de 5,8% para 5,1% |
| C7 | Download cortado, trocado ou cancelado → não fica modelo estragado | em andamento | testes de `OfflineTest` (arquivo cortado ou trocado é recusado); cancelar sem teste |
| C8 | Ditar em modo avião no POCO X5 Pro → texto em poucos segundos | pendente | — |

## Dados e schema
Modelo em `noBackupFilesDir/offline` (39 MB); nada muda no que já existe.

## Quem depende do que muda
Envio à Groq (`BolhaService.enviar`, `Regras.comTentativas`): sem modelo baixado, tudo fica como antes.

## Irreversível
Nada.
