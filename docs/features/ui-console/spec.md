# Spec · UI Console (janela do PC e app Android)

- Projeto: feature avulsa
- Objetivo: UI do RenanTalk refeita (visual e organização) no PC e no Android, com as mesmas funções.
- Fora do escopo: comportamento do ditado, lógica dos atalhos, Groq, release, função nova; ícone do app, menu da
  bandeja (nativo) e a luz do ditado no PC (`app/luz.py`).

Visual e regras: `DESIGN.md`. Referência: `prints/prototipo.png` e `prototipo.html`.

## Cenários de aceite
Uma linha por cenário. O ID nunca muda nem é reaproveitado; cenário que sai vira `retirado`.

| ID | Cenário (ação → resultado) | Estado | Prova |
|---|---|---|---|
| C1 | Abrir a janela → trilho com Início, Histórico, Palavras, Escrita, Atalhos e Ajustes, visual Console escuro, linha de luz no pé | passou (local) | bancada: `prints/depois-inicio-escuro.png`, `depois-ata-escuro.png`; trilho marca uma seção por vez |
| C2 | Início → estado real (Pronto ou Sem chave), atalho de ditar em teclas, Hoje, Semana e Poupado, medidor de 7 dias com hoje em azul, último ditado com Copiar; sem ditados, mensagem de vazio | passou (local) | bancada: `prints/depois-inicio*.png` (cheio, vazio, erro, sem chave, 640×480); carga lenta mostra a seção de chegada e não puxa quem já mexeu |
| C3 | Início com termos repetidos → Aceitar leva o termo ao vocabulário, Ignorar tira da lista | passou (local) | bancada: `sugestao_resolver` com `aceitar` e `ignorar`, item some da lista |
| C4 | Atalhos → ditar, colar, traduzir e corrigir editáveis (modificadores + tecla extra); atalho proibido ou em conflito mostra o aviso e volta ao gravado; mãos livres explicado | passou (local) | bancada: `salvar_ajustes {atalho_ditar}` igual ao de antes; recusado volta ao gravado (`depois-ata-recusado-escuro.png`) |
| C5 | Histórico → busca, lista por dia, detalhe (app, modo, palavras), salvar correção, troca detectada vira termo do vocabulário, excluir em 2 cliques (desarma ao buscar, em 4 s e ao sair), apagar tudo (duplo clique não confirma) | passou (local) | bancada: `historico_listar` 1 vez após 200 ms, `historico_editar`, `historico_excluir` e `historico_apagar_tudo` em 2 cliques; `prints/depois-hist*.png` |
| C6 | Palavras → vocabulário (adicionar, remover, contador e limite, riscados fora do limite), comandos falados liga/desliga, suas regras (adicionar, remover, `\n` literal) | passou (local) | bancada: `salvar_vocab` 300 ms depois com a lista inteira, `salvar_ajustes {comandos}`, `substituicoes_salvar`; `prints/depois-pal*.png` |
| C7 | Escrita → modo padrão, modo por aplicativo (adiciona em minúsculas, remove), "Ei Renan" explicado em uma linha | passou (local) | bancada: `salvar_ajustes {modo}` e `{modos_apps}` (app entra em minúsculas); `prints/depois-esc*.png` |
| C8 | Ajustes › Som → volume dos bipes com Ouvir, abaixar os outros sons com "ficam em" (travado se desmarcado), microfone, idioma, ditado sem internet (baixar modelo com progresso) | passou (local) | bancada: uma `salvar_ajustes {volume}` 250 ms depois de parar; "Ficam em" travado; `offline_baixar` com a barra andando; `prints/depois-aju-som*.png` |
| C9 | Ajustes › Aparência, Celular, Chave e Sobre → tema muda na hora; notificações; luz (liga, cor, espessura, posição, prévia); celular só no Windows (liga, estado, QR, novo código em 2 cliques, ouvir neste PC com saída); chave mascarada, validar e salvar, criar chave; versão, memória, ditados hoje, atualização, ver log, repositório | passou (local) | bancada: `{tema}`, `{notificacoes}`, `{luz}`, `{microfone_pc}`, `mic_nova_chave` em 2 cliques, `salvar_chave`, `atualizar` nas 4 situações; `prints/depois-aju-{apar,cel,key,sob}*.png` |
| C10 | Abrir a janela por um nome de aba antigo (`inicio`, `hist`, `voc`, `sub`, `esc`, `som`, `apar`, `cel`, `key`, `sob`) → cai na seção ou no grupo novo certo | passou (local) | bancada: os 10 nomes antigos caem na seção ou no grupo certo |
| C11 | Cada gravação → chama o mesmo comando com o mesmo corpo de antes (19 comandos) e mostra o selo SALVO | passou (local) | `node .claude/skills/verificar-janela/bancada.cjs roteiro`: os 19 comandos com o corpo conferido por `assert` |
| C12 | Tema claro → todas as seções legíveis (contraste AA), mesmo desenho | passou (local) | bancada: 16 pares de cor por tema, todos com 4,5:1 ou mais (azul e certo do claro corrigidos); `prints/depois-*.png` |
| C13 | Modo antigo (sem Tauri, `app/configuracoes.py`) → só Vocabulário, Chave e Sobre aparecem, funcionando | passou (local) | `bancada.cjs roteiro` (HTTP simulado): só Palavras e Ajustes, por `api/…`; na revisão, os handlers reais do `configuracoes.py` (configuração isolada) responderam 200 a `estado`, `chave`, `atualizar`, `vocab` e `ping`; `prints/depois-aju-antigo-escuro.png` |
| C14 | Teclado → Tab percorre com foco visível, Esc fecha a janela (dentro de campo só sai do campo); com `prefers-reduced-motion` nada anima | passou (local) | bancada: Tab nas 6 seções com anel visível; Esc fora de campo chama `fechar` (depois de gravar o que estava pendente) e dentro de campo não; `reducedMotion` zera as durações |
| C15 | Atualização com a janela aberta → popup "Atualizando" no visual Console | passou (local) | Chromium com o arquivo direto, dois temas e as fases; `prints/depois-atualizando*.png` |
| C16 | Abrir o app Android → tela Console: estado (Pronto, ou os passos que faltam com a ação de cada um), Testar, Microfone do PC, Vocabulário, Chave, Acessibilidade e Atualização, com as mesmas ações de hoje | passou (local) | emulador do CI no Android 14 e no 15 ([execução](https://github.com/renanrmsantos14/RenanTalk/actions/runs/51809531091): 17 prints por versão, 0 falhas; cada linha aberta, "Colar a chave" abrindo o teclado, vocabulário digitado com o teclado na tela, pareamento); `prints/depois-emulador*.png`; `testDebugUnitTest` com 50 testes; revisão de código conferiu ação por ação com a tela antiga. No aparelho: com o Renan |
| C17 | Ditar no Android → ilha (Ditar, gravando, aviso), bolha e contorno no visual Console | passou (local) | prints pela JVM de 8 estados da ilha e 6 do contorno, sobre fundo escuro e claro (`prints/depois-android-ilha-*.png`, `depois-android-contorno-*.png`); no emulador: bolha em cima do teclado, ilha gravando (log "microfone abriu"), aviso ao soltar. "Escrevendo", ✓ e fluidez a 120 Hz: no aparelho, com o Renan |

Estados: `pendente` · `em andamento` · `passou` · `passou (local)` · `falhou` · `não provado` · `retirado`.
`passou` só com prova na superfície que ele usa (link do print, vídeo, PR ou saída). Código pronto sem essa prova é `em andamento`.

## Dados e schema
Nada muda. Os 19 comandos da janela (`const COMANDOS` em `app/ui/index.html`, implementados em
`config/src/main.rs`) ficam com o mesmo nome, corpo e resposta. `ajustes.json`, `vocabulario.txt`,
`substituicoes.txt` e `historico.db` não mudam de formato.

## Quem depende do que muda
- Nome de aba passado para a janela: `app/comum.py` (`inicio`), `app/ditado.pyw` (`key` sem chave, `sob` depois de
  atualizar) e a skill `verificar-janela` (`hist`, `som`, `apar`) → C10.
- `tests/test_ui.py` lê o `index.html` por expressão regular (`.pane`) → reescrito na tarefa 4.
- `.github/workflows/release.yml` e `scripts/cloud-setup.sh` tiram o `<script>` de `app/ui/*.html` para o
  `node --check` → o `index.html` continua um arquivo só, com o script dentro.
- `app/configuracoes.py` (modo antigo) serve só o `index.html` → C13; nesse modo as fontes caem para a do sistema.
- Skill `verificar-janela` (roteiro com coordenadas de clique) → atualizada na tarefa 4.
- `config/src/main.rs`: comandos e tamanho da janela (800×580) não mudam.
- Android: `ConfigActivity`, `IlhaView`, `BolhaService`, `ContornoView`, `cores.xml`, `tema.xml`; atalhos do ícone e
  o tile da acessibilidade não mudam (fora do escopo); skill `verificar-android` atualizada na tarefa 7.

## Irreversível
Nada. Merge na `main` publica release automático para as máquinas e o celular; a volta é reverter o commit, que gera
outro release.
