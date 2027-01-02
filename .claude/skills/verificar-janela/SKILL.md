---
name: verificar-janela
description: "Verifica a janela de configurações do RenanTalk desktop (Tauri + app/ui/index.html): Início, Histórico, Palavras, Escrita, Atalhos, Ajustes (som, aparência, celular, chave, sobre) e o popup de atualização. Use após mudar app/ui/**, config/** ou app/configuracoes.py, ou quando pedirem para testar a janela."
---
# Verificar janela de configurações

## Cobre
- Código: `config/src/main.rs` (comandos Rust, SQLite, ajustes.json), `app/ui/index.html` (UI embutida no binário), `app/ui/atualizando.html` (popup), `app/ui/fontes/` (Geist e Geist Mono).
- Seções (trilho à esquerda): Início, Histórico, Palavras (vocabulário, regras, comandos falados), Escrita, Atalhos, Ajustes (Som, Aparência, Celular só no Windows, Chave, Sobre). Visual: `DESIGN.md`.
- Nomes antigos de aba continuam valendo como 3º argumento da janela: `inicio`, `hist`, `voc`, `sub`, `esc`, `som`, `apar`, `cel`, `key`, `sob` (mapa `ROTAS` no `index.html`).
- Microfone do celular: grupo Celular de Ajustes, `mic_estado`/`mic_nova_chave` em `main.rs`, `app/microfone.py`.

## Camada 1: bancada (sem compilar; roda na VM cloud)
A bancada abre o `index.html` no Chromium com o Tauri simulado e registra cada comando chamado, com o corpo.
1. `python3 -m unittest tests.test_ui` → travas estáticas (seção que não rola, nome antigo de aba sem destino, comando que não existe no Rust, `id` repetido).
2. `node .claude/skills/verificar-janela/bancada.cjs roteiro` → uma ação por tipo de gravação, conferindo comando e corpo; nomes antigos de aba; modo antigo. Sai com código ≠ 0 e diz o passo que falhou.
3. `node .claude/skills/verificar-janela/bancada.cjs prints <pasta> [--prefixo depois] [--tema escuro] [--so inicio,aju]` → um print por seção e por grupo (800×580). Olhe os prints: claro e escuro.
4. Sintaxe do script de cada tela, como o CI faz: ver o passo "Checar sintaxe do JavaScript das telas" em `.github/workflows/release.yml`.
- Estado que a simulação não produz sozinha (vazio, erro, recusado, celular recebendo): `abrir({respostas: {<comando>: <resposta>}})` em um script descartável (`const {abrir} = require('…/bancada.cjs')`).
- A bancada **não prova**: as validações do Rust (atalho proibido, chave inválida), a janela real (WebView2 no Windows, WebKitGTK no Linux), as fontes servidas pelo binário e o "abrir sem piscar". Isso é a camada 2.

## Camada 2: janela real (Linux com Xvfb; precisa compilar)
- **Nunca na tela real.** Use o Xvfb em `:99` (`pgrep -a Xvfb`; se não houver: `Xvfb :99 -screen 0 1024x768x24 &`).
- A UI é embutida no build: depois de mudar `app/ui/**` ou o Rust, `cd config && cargo build --release -q` (pesado: no CI ou na VM cloud, não na máquina compartilhada).
- Testes do Rust: `cd config && cargo test -q` (pede `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev`).
- Sem gerenciador de janelas o teclado segue o ponteiro: antes de `xdotool key/type`, deixe o mouse sobre a janela. Depois que a janela fecha, não chame `import -window` (fica esperando um clique).
- Dados isolados: `S=<scratchpad>/vm; export DISPLAY=:99 XDG_CONFIG_HOME=$S` (o app usa `$XDG_CONFIG_HOME/RenanTalk/`). Semear o histórico:
  ```bash
  python3 -c "import sys; sys.path.insert(0,'app'); import historico
  historico.gravar('Reunião com a diretoria às dez', app='outlook')
  historico.gravar('Mandar o orçamento da van executiva', app='code')
  historico.gravar('Ligar para o motorista do aeroporto', app='whatsapp')"
  ```
- Abrir: `(timeout 60 config/target/release/renantalk-config $$ hist python3 app & echo $! > $S/janela.pid); sleep 6` (3º argumento = seção ou nome antigo de aba; padrão `inicio`). Feche pelo PID guardado, nunca por nome. Para gerar sugestões, semeie um nome 5+ vezes (ex.: `for i in range(6): historico.gravar(f'Buscar o cliente no Santos Dumont às {i+8}h', app='whatsapp', duracao_s=4)`).
- Janela: `w=$(xdotool search --name '^RenanTalk$' | tail -1); eval $(xdotool getwindowgeometry --shell $w)`; print: `import -window $w <arquivo>.png`. Janela 800x580. As coordenadas de clique da tela antiga não valem mais: ache o alvo num print e clique relativo (`c(){ xdotool mousemove $((X+$1)) $((Y+$2)) click 1; sleep .8; }`), ou ande com Tab e Enter.
- A janela sai calada (sem erro) se a porta 127.0.0.1:47843 já estiver ocupada (trava de "uma janela por vez", `PORTA_JANELA` em `config/src/main.rs`). Conferir com `ss -ltnp | rg 47843`; para testar com outra janela aberta: `timeout 60 unshare -rn sh -c "ip link set lo up; exec config/target/release/renantalk-config 1 som python3 app"` (rede isolada; a janela leva ~10 s para desenhar).

## Roteiro (janela real; o que conferir no arquivo ou no banco)
1. **Abre certo**: sem piscar em branco, com as fontes Geist (título pesado, rótulos em mono maiúsculas) e a seção pedida marcada no trilho. Tema Sistema segue o computador.
2. **Início** (padrão): estado "Pronto." (ou "Sem chave." com o botão que leva à chave), atalho de ditar em teclas, Hoje / Semana / Poupado, medidor de 7 dias com HOJE em azul, Último com Copiar. Rolar → "Termos que você repete" com "Santos Dumont". Aceitar → o termo vai ao fim do `vocabulario.txt` e `sugestao.estado = 'aceita'`; Ignorar → `ignorada` e some da lista. Sem ditados → frase de vazio.
3. **Histórico** (`hist`): grupo HOJE com os 3 ditados, o mais novo aberto à direita com app, modo e palavras. "Excluir" arma (vira "Confirmar" em vermelho cheio, no mesmo lugar) e desarma sozinho em 4 s, ao trocar de item e ao sair da seção; com a confirmação armada, digitar "van" na busca → só "Mandar o orçamento…" e o botão volta a "Excluir". Editar o texto e "Salvar correção" → selo SALVO e `sqlite3 $S/RenanTalk/historico.db "select editado, original from ditado"` mostra `editado=1` com o original preservado. Trocar uma palavra ("van" → "Sprinter") → "Troca: “van” → “Sprinter”" e "Adicionar ao vocabulário" grava o termo. Excluir em 2 cliques → a linha some do banco. "Apagar tudo" (2 cliques, desarma em 4 s) também zera a tabela `sugestao`. Duplo clique não confirma: o 2º clique só vale 0,5 s depois de armar. Com o histórico vazio não há "Apagar tudo".
4. **Palavras** (`voc`; `sub` abre rolada nas regras): adicionar e remover termo → `vocabulario.txt` muda ~300 ms depois, contador acompanha. Desligar "vírgula" em Comandos falados → `ajustes.json` `comandos.virgula: false`. Em "Suas regras", "meu email" e "contato@exemplo.com" + Adicionar → linha `meu email => contato@exemplo.com` em `substituicoes.txt`; regra com `\n` aparece como `\n` literal.
5. **Escrita** (`esc`): Modo padrão Revisado → `ajustes.json` `modo: revisado` e selo SALVO; "Slack" em Por aplicativo + Enter → `modos_apps.slack` (minúsculas); Remover tira do arquivo. Adicionar um que já está na lista ("Outlook") não grava: avisa e leva o foco ao modo daquela linha. Padrões: code, olk, outlook, whatsapp.
6. **Atalhos**: "Alterar" em Ditar, Ctrl + Alt → `ajustes.json` muda e as teclas do Início acompanham. Atalho proibido (Ctrl + C) ou contido no outro → aviso na linha e as teclas voltam ao gravado. Traduzir (padrão Shift + Win): Ctrl + Alt + Shift + Win → "se confunde com o de ditar"; Alt + Shift e Win + L → "Atalho inválido … atalhos do sistema". Corrigir falando (padrão Alt + Win + C): igual ao de ditar ou traduzir → aviso de conflito.
   - **Desligar**: o interruptor (colar, traduzir, corrigir; ditar não tem) → a chave entra em `atalhos_desligados`, as teclas esmaecem e a combinação continua no arquivo. Reabrir a janela e reiniciar o ditado → segue desligado. Com corrigir desligado, colar aceita as teclas dele. Religar volta com as mesmas teclas; se outro as tomou, recusa e continua desligado. Escolher teclas em "Alterar" de um desligado também liga.
   - **Conflito**: o aviso traz "Desligar o de … e usar", que desliga o outro e grava num clique (dois no caminho, como Alt + Win em Traduzir: o botão cita os dois); contra o de ditar, "Usar <teclas livres>" ou, sem nenhuma, "Escolha outras teclas em Alterar". Desligado por conflito (arquivo editado, versão antiga) aparece desligado, não bloqueia e não religa sozinho.
   - **Instalação nova** (pasta de dados sem `ajustes.json`, `chave.txt` e `historico.db`): traduzir e corrigir nascem desligados.
7. **Ajustes › Som** (`som`): "Começar a gravar na hora" → `microfone_pronto` no `ajustes.json`; volume → `volume` no `ajustes.json`; ligar "Abaixar os outros sons" libera "Ficam em" (travado com ele desligado); mover para 20% → `abaixar_outros: true, volume_outros: 20`. "Ditado sem internet": "Baixar modelo" mostra a barra e termina em pronto.
8. **Ajustes › Aparência** (`apar`): Escuro / Verde / Topo / Grande → gravados em `ajustes.json` (`tema`, `luz`); o tema muda na hora e a miniatura da prévia, na linha "Barra do ditado", acompanha (desligada → miniatura vazia). No Linux, decidido pelo `navigator.userAgent`: "Luz do ditado", "Espessura" Fina/Média/Grossa e a prévia em linha. Aberta em `apar`, o grupo inteiro cabe sem rolar.
9. **Ajustes › Chave** (`key`): chave mascarada; colar uma inválida → erro, o campo não apaga; a inteira nunca aparece na tela depois de salva.
10. **Ajustes › Sobre** (`sob`): versão, memória, ditados hoje. Atualização com a janela aberta: abrir com um `<python>` falso (script que imprime `{"situacao":"atualizado","detalhe":"v9.9.9"}`) e clicar "Procurar atualização" → "Reabrindo a janela…" e, ~1,5 s depois, 0 janelas. Com `{"situacao":"em_dia"}` a janela continua aberta. `python3 app/ditado.pyw --janela` (com chave) abre direto em Sobre; sem `--janela`, não abre. `comum.fechar_janela()` fecha a janela aberta pelo ditado (True) e devolve False se já fechou (`tests/test_janela.py`).
11. **Teclado**: Tab percorre com foco visível. Esc fecha a janela só com o foco fora de campo: na busca com texto, limpa a busca; em campo de texto ou seletor, tira o foco e o que foi digitado continua lá.
12. **Celular** (só Windows): seção abaixo.
13. **Não perder nada**: com correção não salva, texto digitado e não adicionado ou gravação recusada, o Esc não fecha e avisa. Esc logo após mudar um ajuste grava antes de fechar.
14. **Arquivo ilegível**: `ajustes.json` com vírgula sobrando → faixa de aviso no topo, `.bak` criado, original intacto mesmo clicando nas opções. Criar a pasta `vocabulario.txt.tmp` simula falha de gravação: erro em Palavras, sem selo SALVO. Linhas `#` do vocabulário continuam depois de adicionar.

## Microfone do celular (Windows)
- Testes: `py -3 -m unittest tests.test_microfone tests.test_ui` num venv fora do repo com `cryptography` e `segno` (sem eles os testes de pacote são pulados).
- Janela real, Ajustes › Celular: ligar "Microfone do celular" → `ajustes.json` `microfone_pc: true` e, em até ~1 s, `microfone_estado.json` vai a `aguardando` (ou `sem_vbcable`); o QR aparece. Desligar → `desligado`, sem QR, porta 47800/UDP fechada (`Get-NetUDPEndpoint -LocalPort 47800`).
- O cartão "Aguardando" mostra o QR e 3 passos; a frase do firewall e o "Novo código" ficam em "Não conectou?" (fechado ao abrir; não fecha sozinho a cada leitura do estado).
- "Novo código" pede o 2º clique; depois `microfone_chave.txt` muda e o QR troca sozinho.
- Ditado fechado → "RenanTalk não está rodando". Sem VB-CABLE → aviso e o botão "Baixar VB-Cable", que abre vb-audio.com/Cable.
- Com o celular enviando áudio: tempo e nível andando no cartão e um ponto azul no botão Ajustes do trilho, em qualquer seção.
- Só o desenho, sem Windows: bancada com `respostas: {mic_estado: {suportado: true, ativo: true, estado: 'recebendo', …}}`. No Linux o grupo não aparece (`suportado: false`).

## Casos de borda
- Busca não ignora acento ("agua" não acha "água") — conhecido, pendente.
- Rascunho da correção sobrevive à busca, à troca de seção, ao Esc e a uma exclusão recusada.
- Comando que falha ou rejeita (backend caiu): o botão volta a ficar clicável e a seção mostra a mensagem; em Ajustes, Chave e Sobre continuam de pé mesmo se som, aparência ou celular falharem.
- Modo antigo (sem Tauri, `app/configuracoes.py`): só Palavras (vocabulário) e Ajustes (Chave e Sobre); as fontes não são servidas e a tela usa a pilha de reserva.

## Evidências
- Prints em `.verificacao/<data>-<branch>/`; prints de PR em `docs/features/<slug>/prints/`.
