# Corrigir falando

- Nível: 1 (um comportamento novo no desktop; sem schema, flow ou dado real)
- Etapa: 5 de 5 Entregar (PR em rascunho)
- Próximo passo: QA do Renan no Windows (notebook PC-DO-ESCRITORIO) · com você
- Branch e PR: t3/corrigir-ditado-por-voz · PR #20 (rascunho)
- Protótipo: sem protótipo (a única tela tocada é um cartão de atalho igual aos que já existem)
- Go: não se aplica (nível 1); ideia escolhida pelo Renan, trabalho autônomo de madrugada
- PROD: ainda não (sem release; PR em rascunho)
- Atualizado: 30/11/2026 05:10

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 30/11/2026 | Ideia "corrigir falando": só o último trecho colado, janela de 10 s | Previsível | Renan |
| 30/11/2026 | Atalho próprio `atalho_corrigir`, padrão Alt + Win + C, configurável em Ditado e som | Reusar o de ditar nos 10 s tornaria ambíguo continuar a frase; Ctrl/Shift + Win já estão em uso e Alt + Win conflita com Alt + Win + V | Claude (autônomo) |
| 30/11/2026 | A IA é a mesma do `escrita.py` (Groq `openai/gpt-oss-120b`, limite de 4 s); o "escrita.rs" do pedido é `app/escrita.py` | Reaproveitar | Claude |
| 30/11/2026 | Trava antes de tocar no campo: até 10 s depois do colar, mesmo app, nenhuma tecla digitada depois do colar, fora de terminal, trecho até 1000 caracteres, sem emoji composto nem acento solto, IA mudou o texto. Fora disso: luz vermelha + bipe grave, campo intacto | O Shift+← às cegas apagaria texto do usuário se o cursor tivesse andado | Claude |
| 30/11/2026 | Atalho apertado sem trecho para corrigir: recusa na hora (luz vermelha + bipe), sem gravar | Resposta imediata e sem gastar Whisper | Claude |
| 30/11/2026 | Seleção: Shift+← uma vez por caractere do trecho colado (com o espaço do fim; `\r\n` conta 1), depois cola o novo texto | Esboço do Renan | Renan |
| 30/11/2026 | A correção vira o novo "último" (dá para corrigir de novo) e atualiza o mesmo item do histórico (`historico.editar`, marca "Editado" e preserva o original) | Colar último e histórico seguem o texto que ficou no campo | Claude |
| 30/11/2026 | Clique do mouse depois do colar não é detectado (só teclado) | O listener só vê teclas; fica como limitação, Ctrl+Z desfaz | Claude |
| 30/11/2026 | Todo atalho dispara uma vez por aperto (trava única no `Casador`); a repetição da tecla segurada não dispara de novo | Sem isso, um atalho recusado bipava ~10 vezes com a tecla segurada | Claude |
| 30/11/2026 | A luz acende no vermelho também a partir do repouso (recusa sem ter gravado), nas duas plataformas | Antes a janela da luz só aparecia no "rec" e a recusa ficava invisível | Claude |
| 30/11/2026 | Antes do Shift+← espera soltar Ctrl/Alt/Shift/Win (até 2 s) e reconfere que nada foi digitado nem trocado de janela | Win+Shift+← move a janela; tecla digitada nesse meio-tempo mudaria o tamanho a selecionar | Claude |
| 30/11/2026 | Colar que falhou (área de transferência ocupada) não fica corrigível | Senão o Shift+← apagaria texto do usuário que nunca foi ditado | Claude |
| 30/11/2026 | Quebra de linha e espaço das pontas do trecho ("nova linha") ficam como estavam | A IA recebe o texto sem as pontas | Claude |
| 30/11/2026 | Versão: nenhuma mudança manual; o `release.yml` gera v0.0.N no merge e `app/VERSION` segue "0.0.0 · dev" | Regra do repo | Claude |

## Tarefas e provas
| # | Tarefa | Depende de | Cenário (ação → resultado) | Prova | Nível | Resultado |
|---|---|---|---|---|---|---|
| 1 | Travas e contagem (`app/corrigir.py`) | — | trecho velho, outro app, terminal, longo, emoji composto → recusa; `\r\n` conta 1 | `tests/test_corrigir.py` (Travas) | unitário | ok |
| 2 | IA de correção (`escrita.corrigir`) | 1 | resposta com marcas/aspas → limpa; erro/timeout → None e log sem conteúdo | `tests/test_corrigir.py` (IA, urlopen simulado) | unitário | ok |
| 3 | Atalho no `Casador` | — | Alt+Win+C segura/solta; repetição não dispara; "digitou" só fora de atalho; key-up perdido não trava | `tests/test_corrigir.py` (Atalho), `tests/test_ajustes.py` | unitário | ok |
| 4 | Fluxo no `ditado.pyw` | 1–3 | troca, corrige de novo, IA fora/igual, instrução vazia, Whisper fora, digitou antes/durante, fora da janela, atalho apertado, colar/troca que falhou, quebra de linha, colar último | `tests/test_corrigir.py` (Fluxo) — 113 testes ok | integração (mock) | ok |
| 5 | E2E no Linux (Xvfb, XTest real, editor GTK, IA e Whisper simulados) | 4 | ditar → "terça"; Alt+Win+C → "quarta" no mesmo lugar; IA igual, depois de digitar, 11 s depois → campo intacto | `prints/1-ditou.png`, `prints/2-corrigiu.png`, log do E2E no PR | E2E local | ok |
| 6 | Luz vermelha na recusa sem gravar (Linux) | 4 | Alt+Win+C sem trecho → janela da luz aparece vermelha | `prints/3-luz-vermelha-recusa.png` (pixel R75 G47 B47) | E2E local | ok |
| 7 | Cartão do atalho na janela de configurações | — | Ditado e som → "Atalho de corrigir falando", Alt + Win + C | `prints/4-janela-atalho-corrigir.png`; `cargo test` 10 ok | E2E local | ok |
| 8 | Windows (keybd_event, GetAsyncKeyState, máscara do Win, Win+Alt+C × Copilot) | 4 | mesmo roteiro do 5 no notebook | — | — | não provado |

## Pendências e fora de escopo
- Android: fora de escopo (lá não há atalho de teclado).
- Não provado: Windows inteiro (item 8), áudio e IA reais, Shift+← em Word/Outlook/navegador/WhatsApp.
- Risco conhecido: campo de uma linha descarta a quebra de "nova linha" e o Shift+← andaria 1 a mais.
- Risco conhecido: as teclas que o próprio app injeta chegarem ao listener depois de `teclando=False` (no Linux não aconteceu; no pior caso só esquece o trecho).
- Fora de escopo, achado no caminho: a porta 47819 (trava de "uma janela por vez") também é usada pelo RenanDrop; com ele aberto, a janela de configurações do RenanTalk não abre e sai calada.

## Retro
-
