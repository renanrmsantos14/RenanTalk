# UI Console (janela do PC e app Android)

- Objetivo: UI do RenanTalk refeita (visual e organização) no PC e no Android, com as mesmas funções.
- Pronto quando: todas as telas da janela do PC e do app Android no visual Console, com antes e depois no PR.
- Fora do escopo: comportamento do ditado, lógica dos atalhos, Groq, release, função nova; ícone do app, menu da
  bandeja e a luz do ditado no PC.
- Nível: 2 (várias telas, duas plataformas, não cabe numa sessão)
- Etapa: 7 de 7 Entregar (PR 1, janela do PC); PR 2 (Android) começa depois do merge
- Próximo passo: merge do PR 1 e conferência na janela real · com o Renan
- Branch e PR: `claude/jolly-heisenberg-b1h5fs` · [#53](https://github.com/renanrmsantos14/RenanTalk/pull/53) (janela do PC)
- Protótipo: A · Console (B · Papel e C · Luz descartadas); `prints/prototipo.png` e `prototipo.html`
- Go: 25/12/2026 00:48 por Renan (clique no card)
- PROD: não se aplica (merge na `main` publica release; só com o ok do Renan)
- Atualizado: 25/12/2026 02:34

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 25/12/2026 | Refazer tudo: janela do PC e app Android | pedido dele | Renan |
| 25/12/2026 | Incômodos de hoje: visual genérico, organização, texto demais | resposta do card | Renan |
| 25/12/2026 | Direção A · Console | escolha no protótipo de 3 direções | Renan |
| 25/12/2026 | 10 abas viram 6 seções; os atalhos saem de "Ditado e som" e ganham seção própria | organização era incômodo | Claude |
| 25/12/2026 | Azul e ícone atuais ficam | o Console herda o azul; trocar ícone é outro tema | Claude |
| 25/12/2026 | `index.html` continua arquivo único, agora com linhas curtas | o CI e o modo antigo leem só esse arquivo | Claude |
| 25/12/2026 | Janela continua 800×580 | não muda o Rust nem o hábito | Claude |
| 25/12/2026 | Início mostra só "Pronto." ou "Sem chave.", sem "Parado." | `estado.memoria` vem `null` também com o ditado rodando (janela aberta pelo menu); mostrar "Parado" seria mentir | Claude |
| 25/12/2026 | A versão sai do topo do trilho e fica em Ajustes › Sobre | menos texto na casca | Claude |
| 25/12/2026 | "Aperta enter" fica em Escrita › Ao falar; Traduzir, Corrigir falando e Mãos livres saem de Escrita | não é um dos 6 comandos falados e a pessoa não descobriria sozinha; os outros três já estão em Atalhos | Claude |
| 25/12/2026 | Vocabulário recusado pelo backend mostra o erro | a tela antiga dizia "salvo" mesmo com `ok:false` | Claude |
| 25/12/2026 | Auditoria de uso (12 fluxos): 11 correções antes do PR | a tela nova perdia dado sem querer em 4 pontos (app sobrescrito, Esc em campo fechava o app, duplo clique apagava tudo, "Excluir" armado para sempre) | Claude |
| 25/12/2026 | "Excluir" do Histórico desarma em 4 s e ao sair da seção | a tela antiga deixava armado para sempre; um clique solto apagava | Claude |
| 25/12/2026 | Palavras: regras acima dos comandos; prévia da luz vira miniatura na linha; passos do celular em 3 linhas e firewall em "Não conectou?" | o que se edita mais fica à vista; menos texto | Claude |
| 25/12/2026 | Ficou para depois (fora deste PR): editar regra, gravar atalho só ao fechar a edição, "Corrigir" no último ditado do Início, régua de Ajustes com grupo ativo, setas na lista do Histórico | são função nova, fora do contrato | Claude |
| 25/12/2026 | Segurança: revisado, 0 achados (texto→HTML sem `innerHTML`, chave só mascarada, modo antigo igual, fontes locais com licença) | passo de segurança do processo, junto do code-review | Claude |
| 25/12/2026 | Code-review: 2 achados baixos + 4 que já existiam na tela antiga, todos corrigidos (carga lenta, valor não gravado, fechar com gravação pendente, "Troca" e "Copiado." que diziam sucesso na falha) | chegam direto ao uso no merge | Claude |
| 25/12/2026 | Pendências conhecidas, iguais à tela antiga: digitar no texto enquanto "Salvar correção" responde perde o digitado; aviso de "pelo menos 2 teclas" some quando a gravação anterior termina; fechar pelo X com gravação na espera de 200–300 ms | raros; fora do contrato | Claude |
| 25/12/2026 | Qualidade: 3 passadas de simplificação (a 2ª e a 3ª só miudeza), sem skill de framework para HTML/JS puro | roteiro `qualidade-antes-do-pr` para diff grande | Claude |
| 25/12/2026 | Tema claro: azul `#1D64D8` e certo `#137A39` | os anteriores davam menos de 4,5:1 sobre fundo e superfície 2 | Claude |
| 25/12/2026 | Dois PRs em sequência: PC primeiro, Android depois do merge | o Android só se prova em emulador ou aparelho e não deve segurar o PC | Claude |

## Tarefas e provas
PR 1 (janela do PC): tarefas 0 a 4. PR 2 (Android): tarefas 5 a 7, depois do merge do PR 1.

| # | Tarefa | Depende de | Cenários (IDs da spec) | Modelo | Feita |
|---|---|---|---|---|---|
| 0 | Bancada de prova (`.claude/skills/verificar-janela/bancada.cjs`: Tauri simulado no Chromium, prints por seção e registro das chamadas) e prints do antes das 10 abas | — | apoio | Sonnet | sim (`prints/antes-*.png`) |
| 1 | Fundação (tela: `emil-design-eng`): fontes, variáveis escuro e claro, casca com trilho e 6 seções, nomes de aba antigos, peças base (linha, tecla, botão, campo, seletor, interruptor, controle deslizante, selo, vazio); Início e Atalhos. Prova: prints da bancada ao lado do protótipo e chamadas conferidas | 0 | C1 C2 C3 C4 C10 | Sonnet |sim (`prints/depois-inicio*.png`, `depois-ata*.png`) |
| 2 | Histórico e Palavras (tela: `emil-design-eng`). Prova: roteiro da bancada (buscar, editar, excluir em 2 cliques, adicionar termo e regra) com as chamadas e prints | 1 | C5 C6 | Sonnet |sim (`prints/depois-hist*.png`, `depois-pal*.png`) |
| 3 | Escrita e Ajustes (Som, Aparência, Celular, Chave, Sobre) e popup Atualizando (tela: `emil-design-eng`). Prova: roteiro da bancada por grupo, com chamadas e prints | 1 | C7 C8 C9 C15 | Sonnet |sim (`prints/depois-esc*.png`, `depois-aju-*.png`, `depois-atualizando*.png`) |
| 4 | Acabamento: tema claro, vazio e erro, modo antigo, teclado e foco, movimento; `tests/test_ui.py`; skill `verificar-janela`. Prova: prints claro e escuro de todas as seções, `python3 -m unittest`, `node --check`, CI do PR | 2, 3 | C11 C12 C13 C14 | Sonnet |sim (`bancada.cjs roteiro`, `tests/test_ui.py`) |
| 5 | Prova de UI do Android no CI (emulador, no molde do RenanSkip) e prints do antes | — | apoio | Sonnet | |
| 6 | Android (tela: `emil-design-eng`): cores, Geist e Geist Mono, peças; tela do app nova. Prova: prints do emulador no PR e `testDebugUnitTest assembleDebug` | 5 | C16 | Sonnet | |
| 7 | Android (tela: `emil-design-eng`): ilha, bolha e contorno; skill `verificar-android`. Prova: prints do emulador; no aparelho, com o Renan | 6 | C17 | Sonnet | |

## Pendências e fora de escopo
- Janela Tauri de verdade (Windows e Linux) não abre na VM: a bancada prova o desenho e as chamadas; o CI compila; a
  janela real fica para o QA do Renan depois do merge.
- Ícone novo, menu da bandeja e luz do ditado no PC: fora do escopo.
- Busca do histórico não ignora acento (já conhecido, `verificar-janela`): fora do escopo.

## Retro
-
