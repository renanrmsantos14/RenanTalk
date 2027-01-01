---
name: verificar-instalador
description: "Verifica a instalação e a atualização do RenanTalk no Windows: RenanTalk-Instalador.exe (NSIS), instalar.ps1, popup e o job instalar do CI. Use após mudar instalador/**, instalar.ps1, app/atualizador.py, app/atualizar_cli.py ou o empacotamento em release.yml."
---
# Verificar instalador

## Cobre
- `instalador/instalador.nsi`: casca sem janela que leva o popup e o `instalar.ps1`. Não leva o app: baixa o último release.
- `instalar.ps1`: Python, dependências, fechar o app a pedido, troca dos arquivos, atalhos. Registro em
  `%LOCALAPPDATA%\RenanTalk\instalar.log`. Roda também por `irm … | iex`: no repositório fica **sem BOM**; o CI põe o BOM.
- `app/atualizador.py`: versão pela página de releases, nunca por `api.github.com` (60 consultas por hora por rede).

## Roteiro
1. Leve, local: `python -m unittest tests.test_atualizador`.
2. CI do PR, job **instalar** (`instalador/testar.ps1`, só no GitHub Actions): Windows sem Python, instalação do zero,
   atualização com o app aberto, vocabulário e "iniciar com o Windows" preservados, pacote quebrado.
3. Num PC com RenanTalk: baixe o artefato `instalador` do run e abra o `.exe`. Esperado: popup em poucos segundos, nenhum
   terminal, app reaberto, `instalar.log` com `o RenanTalk fechou a pedido` e `instalado`.

## Armadilhas
- O job não prova o popup nem o SmartScreen: só o passo 3.
- O `.exe` sem `/PACOTE` instala o **último release**, não o código do PR. Para testar o pacote do PR: `/PACOTE=<RenanTalk.zip do artefato>`.
- Sem assinatura paga: o SmartScreen pode avisar no arquivo baixado pelo navegador.
