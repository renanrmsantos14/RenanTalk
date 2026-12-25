---
name: verificar-janela
description: "Verifica a janela de configurações do RenanTalk desktop (Tauri + app/ui/index.html): histórico, ditado e som, aparência, atalhos, microfone do celular. Use após mudar app/ui/**, config/** ou app/configuracoes.py, ou quando pedirem para testar a janela."
---
# Verificar janela de configurações

## Cobre
- Código: `config/src/main.rs` (comandos Rust, SQLite, ajustes.json), `app/ui/index.html` (UI embutida no binário).
- Abas: Início, Histórico, Vocabulário, Substituições, Ditado e som, Aparência, Celular (só Windows), Chave Groq, Sobre.
- Microfone do celular: aba `cel` em `index.html`, `mic_estado`/`mic_nova_chave` em `main.rs`, `app/microfone.py`.

## Preparar ambiente
- **Nunca na tela real.** Use o Xvfb em `:99` (`pgrep -a Xvfb`; se não houver: `Xvfb :99 -screen 0 1024x768x24 &`).
- A UI é embutida no build: depois de mudar `app/ui/index.html` ou o Rust, `cd config && cargo build --release -q`.
- Testes do Rust: `cd config && cargo test -q` (18 testes; pede `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev`).
- Dados isolados: `S=<scratchpad>/vm; export DISPLAY=:99 XDG_CONFIG_HOME=$S` (o app usa `$XDG_CONFIG_HOME/RenanTalk/`). Semear o histórico:
  ```bash
  python3 -c "import sys; sys.path.insert(0,'app'); import historico
  historico.gravar('Reunião com a diretoria às dez', app='outlook')
  historico.gravar('Mandar o orçamento da van executiva', app='code')
  historico.gravar('Ligar para o motorista do aeroporto', app='whatsapp')"
  ```
- Abrir: `pkill -x renantalk-confi; (timeout 60 config/target/release/renantalk-config $$ hist python3 app &); sleep 6` (3º argumento = aba inicial: `inicio` (padrão), `hist`, `sub`, `som`, `apar`…). Para gerar sugestões, semeie um nome 5+ vezes (ex.: `for i in range(6): historico.gravar(f'Buscar o cliente no Santos Dumont às {i+8}h', app='whatsapp', duracao_s=4)`). Tire o mouse de cima antes do print (`xdotool mousemove 1000 10`): o tooltip das barras sai como retângulo preto no Xvfb.
- Sem gerenciador de janelas o teclado segue o ponteiro: antes de `xdotool key/type`, deixe o mouse sobre a janela. Depois que a janela fecha, não chame `import -window` (fica esperando um clique).
- Janela: `w=$(xdotool search --name '^RenanTalk$' | tail -1); eval $(xdotool getwindowgeometry --shell $w)`; clique relativo: `c(){ xdotool mousemove $((X+$1)) $((Y+$2)) click 1; sleep .8; }`; print: `import -window $w <arquivo>.png`. Janela 800x580.
- A janela sai calada (sem erro) se a porta 127.0.0.1:47843 já estiver ocupada (trava de "uma janela por vez"). Conferir com `ss -ltnp | rg 47843`; para testar sem fechar o outro app: `timeout 60 unshare -rn sh -c "ip link set lo up; exec config/target/release/renantalk-config 1 som python3 app"` (rede isolada; a janela leva ~10 s para desenhar).

## Roteiro
1. Abrir em `hist` → lista "HOJE" com os 3 ditados, o mais novo selecionado, detalhe com "App: whatsapp", "Modo: Literal", "6 palavras".
2. `c 684 518` (Excluir) → botão vira "Confirmar exclusão" vermelho.
3. Com a confirmação armada, `c 378 133` (busca) e `xdotool type "van"` → só "Mandar o orçamento…" na lista e o botão volta a "Excluir" (a confirmação não passa para outro item).
4. Editar o texto no detalhe e clicar "Salvar correção" → `sqlite3 $S/RenanTalk/historico.db "select editado, original from ditado"` mostra `editado=1` e o original preservado.
5. Excluir em 2 cliques → a linha some do banco.
6. Aba Ditado e som: gravar atalho ctrl+alt → `ajustes.json` muda; atalho proibido (Ctrl+C) ou contido no outro → aviso e o cartão volta ao atalho gravado, o volume do mesmo lote é gravado. Marcar "Abaixar os outros sons enquanto fala" libera o controle "Ficam em" (desabilitado com a caixa desmarcada); mover para 20% → `abaixar_outros: true, volume_outros: 20` no `ajustes.json`.
7. Aba Aparência: Escuro / Verde / Topo / Grossa → gravados em `ajustes.json` (`luz`, `tema`).

8. Aba Início (abre por padrão): cartões Palavras hoje / na semana / Tempo poupado, gráfico de 7 dias com "hoje" em destaque, Último ditado com Copiar. Rolar (`xdotool click 5` sobre o painel) → "Termos que você repete" com "Santos Dumont · Apareceu 6 vezes". Aceitar → o termo vai ao fim do `vocabulario.txt` e `sugestao.estado = 'aceita'`; Ignorar → `ignorada` e some da lista. Sem ditados → mensagem de vazio.
9. Aba Substituições: desmarcar "Vírgula" → `ajustes.json` `comandos.virgula: false`. Em "Suas regras", digitar "meu email" e "contato@exemplo.com" e Adicionar → linha `meu email => contato@exemplo.com` em `substituicoes.txt`; regra com `\n` aparece como `\n` literal na lista. O arquivo é lido ao abrir a janela.
10. Histórico: editar um ditado trocando uma palavra (ex.: "van" → "Sprinter") e Salvar correção → caixa "Troca: “van” → “Sprinter”" visível sem rolar, botões dentro da caixa; "Adicionar ao vocabulário" grava o termo. Apagar tudo também zera a tabela `sugestao`.
11. Aba Escrita com IA (`esc`): trocar o Modo padrão para Revisado → `ajustes.json` `modo: revisado` e aviso "Salvo"; digitar "Slack" em Aplicativo e Enter → `modos_apps.slack` (minúsculas); ✕ numa linha a remove do arquivo. Padrões: code, olk, outlook, whatsapp.
12. Aba Ditado e som rola até o card "Atalho de traduzir" (padrão Shift + Win); Ctrl + Alt + Shift + Win → aviso "se confunde com o de ditar"; Alt + Shift e Win + L → "Atalho inválido … atalhos do sistema" (Alt + Shift troca o idioma do teclado no Windows). Logo abaixo, o card "Atalho de corrigir falando" (padrão Alt + Win + C) e o card de explicação (10 s, só o último trecho); gravar um atalho igual ao de ditar ou traduzir → aviso de conflito.
13. Atualização com a janela aberta: abrir a janela com um `<python>` falso (script que imprime `{"situacao":"atualizado","detalhe":"v9.9.9"}`) e clicar "Procurar agora" (688,221) → "Reabrindo a janela…" e, ~1,5 s depois, 0 janelas e 0 processos `renantalk-confi`. Com `{"situacao":"em_dia"}` a janela continua aberta. `python3 app/ditado.pyw --janela` (com chave) abre direto em Sobre; sem `--janela`, não abre. `comum.fechar_janela()` fecha a janela aberta pelo ditado (True) e devolve False se já fechou (`tests/test_janela.py`).

14. Aba Celular (só Windows): ver a seção "Microfone do celular" abaixo.

15. Não perder nada: Esc na busca do Histórico limpa e mantém a janela; sem campo em foco, fecha. Com correção não salva ou texto digitado e não adicionado, não fecha e avisa. Esc logo após mudar um ajuste grava antes de fechar.
16. `ajustes.json` com vírgula sobrando → faixa de aviso no topo, `.bak` criado, original intacto mesmo clicando nas opções. Criar a pasta `vocabulario.txt.tmp` simula falha de gravação: aviso de erro, sem "✓ Salvo". Linhas `#` do vocabulário continuam depois de adicionar.
17. "Apagar tudo": duplo clique não apaga; o 2º clique só vale após 0,6 s. O "✓ Salvo" é um só, fixo no canto inferior direito.

## Microfone do celular (Windows)
- Testes: `py -3 -m unittest tests.test_microfone tests.test_ui` num venv fora do repo com `cryptography` e `segno` (sem eles os testes de pacote são pulados).
- Janela real: marcar a caixa → `ajustes.json` `microfone_pc: true` e, em até ~1 s, `microfone_estado.json` vai a `aguardando` (ou `sem_vbcable`); o QR aparece. Desmarcar → `desligado`, sem QR, porta 47800/UDP fechada (`Get-NetUDPEndpoint -LocalPort 47800`).
- "Novo código" pede o 2º clique; depois `microfone_chave.txt` muda e o QR troca sozinho.
- Ditado fechado → "RenanTalk não está rodando". Sem VB-CABLE → "Falta o VB-CABLE" e botão que abre vb-audio.com/Cable.
- Sem compilar (só o desenho): copie `index.html` para o scratchpad, defina `window.__TAURI__.core.invoke` antes do `<script>` (respostas de `estado` com `aba: 'cel'`, `ajustes`, `mic_estado` `{suportado, ativo, estado, detalhe, qr}`; QR real com `microfone.qr_svg(...)`), sirva em 127.0.0.1 e tire o print em 800x580. No Linux a aba não aparece (`suportado: false`).

## Casos de borda
- Busca não ignora acento ("agua" não acha "água") — conhecido, pendente.
- Rascunho da correção sobrevive à busca e à troca de aba.

## Evidências
- Prints em `.verificacao/<data>-<branch>/`; prints de PR em `docs/features/<slug>/prints/`.
