---
name: verificar-ditado
description: "Verifica o app da bandeja do RenanTalk desktop (Python): atalhos, colar último ditado, gravação no histórico, ajustes.json, barra do ditado. Use após mudar app/*.py, app/ditado.pyw, barra/** ou tests/**, ou quando pedirem para testar o ditado."
---
# Verificar ditado (app da bandeja)

## Cobre
- Código: `app/ditado.pyw`, `app/ajustes.py`, `app/historico.py`, `app/comum.py`, `app/foco.py` (campo de texto com o foco, Windows), `app/luz.py` e `barra/` (barra do Windows), `app/bandeira.py`, `app/bandeja.py` (Windows), `app/plataforma_linux.py`, `app/plataforma_windows.py`, `app/substituicoes.py`, `app/sugestoes.py`, `app/escrita.py`.

## Preparar ambiente
- Testes: `python3 -m unittest discover -s tests` → `OK` (39+ testes; isolam `XDG_CONFIG_HOME`/`APPDATA`).
- **Nunca na tela real**: Xvfb `:99` (veja `verificar-janela`). `export DISPLAY=:99 XDG_CONFIG_HOME=<scratchpad>/vm` com o histórico semeado como em `verificar-janela`.
- Subir: `(timeout 40 python3 app/ditado.pyw >$S/dit.log 2>&1 &); sleep 5` → `$XDG_CONFIG_HOME/RenanTalk/ditado.log` tem "iniciado v…". Os erros de ALSA no stdout são normais (Xvfb sem áudio).
- Editor de teste (não há tkinter nem gedit): janela GTK
  ```python
  import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk
  w=Gtk.Window(title="Editor"); w.set_default_size(600,160); w.move(50,300)
  t=Gtk.TextView(); w.add(t); w.connect("destroy",Gtk.main_quit); w.show_all(); Gtk.main()
  ```

## Roteiro
1. Testes unitários → `OK`.
2. Colar último: abrir o editor, `xdotool mousemove 300 380 click 1; xdotool key alt+super+v` → o editor recebe "Ligar para o motorista do aeroporto" com acentos intactos e o log mostra "colar último: colado em 0.NNs" (até o Ctrl+V; no Linux conta depois de soltar tudo, no Windows depois que a tecla comum sobe). No Windows, conferir também com o Alt segurado: o texto entra assim que a tecla comum sobe, nenhum menu abre e não aparece "v" a mais; no Linux a colagem ainda espera soltar tudo.
3. Área de transferência depois de colar (`plat.colar`, com `Gtk.main` numa thread): vazia antes → vazia depois (`wait_for_text()` = None, o ditado não fica); com "meu texto" antes → "meu texto" depois. No Windows: texto e imagem (Print Screen) copiados antes voltam iguais, e o ditado não aparece no Win+V.
4. Trocar `atalho_ditar` no `ajustes.json` com o app aberto → o listener passa a usar o novo atalho sem reiniciar (cache por mtime).
5. `ajustes.json` corrompido (`{`, `"volume": NaN`, atalho `["alt","win"]`) → o app segue com os padrões e registra no log.
6. Abaixar os outros sons (Linux): `abaixar_outros: true, volume_outros: 30` no `ajustes.json`; um fluxo de teste em laço (`while true; do paplay --client-name=TesteRenanTalk silencio.wav; done &`, wav de silêncio gerado com `sox -n -r 16000 silencio.wav trim 0 2` ou numpy+wave); `xdotool keydown ctrl super`, 2 s, `pactl -f json list sink-inputs` → os outros fluxos a 30% (65536 → 19661) e o `PipeWire ALSA [python3.x]` do próprio app intacto; `xdotool keyup super ctrl`, 2 s → todos de volta ao valor de antes e estáveis 3 s depois. Com o ajuste desligado nada muda. App que fecha no meio: com um wav de 1 s no laço (o fluxo troca durante o ditado), segurar 3,5 s → ao soltar, o fluxo novo do `TesteRenanTalk` vem a 65536, não a 30% (o PipeWire guarda o volume por app). Anote o volume do Spotify antes e confira depois (ele reage à mudança externa). Rampa: amostrando `pactl -f json list sink-inputs` a cada ~30 ms, o volume desce em degraus pequenos por ~0,25 s (100 → 99 → 95 → … → 30%) e sobe por ~0,5 s, sem salto; o volume final é o exato de antes.
7. Luz no ditado em inglês (Linux): com `Gtk.main` numa thread, `L = plat.Luz(); L.definir("rec", True); L.audio(0.6)` e `import -window root -crop 1024x60+0+708` → bandeira dos EUA pequena (23x12 px, 7 listras para não virar rosa) no centro, logo acima do núcleo; `definir("rec")` sem o segundo argumento → só a linha. Com `posicao: topo` a bandeira fica em pé, abaixo da linha. No Windows, `luz.Luz().definir("rec", True)` e print da tela → a bandeira abre a barra, antes do nome do microfone.
8. Sem voz: escolher em Ajustes › Som › Microfone uma entrada muda (no Windows, CABLE Output sem o celular conectado) e ditar 3 s → a barra diz "Não ouço sua voz" durante a gravação e, ao soltar, "Não ouvi sua voz" com **Reanalisar** (no Linux, luz vermelha); nada colado, o bipe de soltou e, em seguida, o grave, e notificação com o nome do microfone; o log tem "sem voz: nada para colar". Repetir em menos de 5 min → barra com Reanalisar e bipe de novo, sem notificação. Clicar em Reanalisar → o campo de texto continua com o foco; com outro ditado em andamento → aviso "Ainda não dá para reanalisar". Gravar menos de 1 s → sem aviso. Sem microfone: `tests/test_nao_perder.py`. O áudio e o JSON aparecem em `nao-ouvidos` na pasta de dados; "Reanalisar último áudio" no menu do ícone manda a gravação inteira direto para a transcrição e anota `reanalise` no JSON.
9. Ditado longo (Windows, áudio real): segurar o atalho falando sem pausa por ~20 s e por ~60 s ou mais e soltar → o bipe de soltou e a barra em "processando" vêm na hora, iguais aos de um ditado de 3 s. A espera do corte em andamento e da detecção de fala aparece em `voz=` na linha `tempos:` do `ditado.log`; `parar_fluxo=` é o único trecho antes do bipe. Sem microfone: `test_apito_de_solto_nao_espera_a_deteccao_de_fala` em `tests/test_ajustes.py`.
10. Sem campo de texto (Windows): clicar fora de qualquer campo (página, área de trabalho) e ditar ou usar Colar último → nada é colado, a barra diz "Nenhum campo de texto" com **Copiar**; clicar → "Copiado", a barra fecha e o texto está na área de transferência. Com o cursor num campo → cola e diz "Colado". Terminal, Word e app sem acessibilidade → cola (a leitura devolve None). Regras e repetição: `tests/test_sem_campo.py`. Só a leitura: `py -3 -c "import sys;sys.path.insert(0,'app');import foco,time;foco.preparar();time.sleep(4);print(foco.campo_de_texto())"` com o foco no app a conferir. Página de teste no Edge: sempre com `--guest` e perfil temporário; sem isso o Edge entra sozinho na conta do Windows e o aviso de sincronização rouba o foco do campo.

## Barra do Windows
- Compila e testa no CI (`release.yml`, job Windows; artefato `janela-windows`). Nunca `workflow_dispatch` na branch: publica release.
- Rodar: `renantalk-barra.exe` lê uma linha por pedido no stdin, campos separados por TAB (formato em `barra/src/pedido.rs`), e devolve `reanalisar` no stdout; fechar o stdin encerra. Os estados: `rec`, `proc`, `colado`, `copiar`, `nada`, `erro`; o clique no botão do `copiar` devolve `copiar`.
- Tema: o bloco segue o modo de aplicativo do Windows (`AppsUseLightTheme`), lido a cada aviso novo; provar nos dois e devolver o valor original do registro. As cores do bloco, da janela e da prévia em Ajustes têm de ser as mesmas (`tests/test_barra.py` trava).
- Sem o programa o ditado segue, só sem barra, e o log diz "barra: não abriu".
- Conversa do Python com ela: `tests/test_barra.py`. Aviso de só ruído: `tests/test_nao_perder.py`.

## Substituições e sugestões (sem microfone)
- Fluxo inteiro com a transcrição simulada: carregar `app/ditado.pyw` com `importlib.machinery.SourceFileLoader`, trocar `d.transcrever` por uma função que devolve `"Mande para meu email vírgula ok ponto final nova linha obrigado"`, `d.plat.colar` por uma lista e `d.plat.app_ativo` por `lambda: "teste"`; chamar `d.transcrever_e_colar(b"x", 2.0)`.
- Com `substituicoes.txt` = `meu email => contato@exemplo.com` e `comandos.virgula: false` no `ajustes.json` → colado `"Mande para contato@exemplo.com vírgula ok.\nObrigado "`; `historico.listar(limite=1)[0]` tem `texto` = colado e `original` = o texto cru.
- Sugestões: gravar o mesmo nome 5 vezes (`historico.gravar("Buscar no Santos Dumont …")`) → tabela `sugestao` com `('Santos Dumont', 'frequencia', 5, 'nova')`; 4 vezes não sugere; nome composto vira um termo só; o que já está no vocabulário não entra.
- Defeito numa regra não perde o ditado: o texto cru é colado e o log diz "substituições falharam".

## IA no texto (sem chave nem rede)
- `tests/test_escrita.py` cobre modo por app, fallback e o atalho de traduzir. Fluxo: no mesmo esquema acima, `mock.patch.object(d.escrita.rede, "post", return_value=<bytes com {"choices":[{"message":{"content":"..."}}]}>)` e `d.plat.app_ativo` → `"OUTLOOK.EXE"` → colado o texto da IA e `historico.gravar(..., modo="formal")`; `d.transcrever_e_colar(b"", 1.0, True)` → modo `ingles` em qualquer app; `rede.post` com `side_effect=OSError` → colado o texto cru, modo `literal` e o log diz "IA (…) falhou" sem o conteúdo.
- Atalho de traduzir (padrão `shift+win`): `xdotool keydown shift super`, falar, `keyup` → mesmo ciclo do ditar com `em_ingles=True`.

## Corrigir falando (sem microfone nem IA real)
- Unitários: `tests/test_corrigir.py` (travas, atalho, IA simulada, fluxo `ditado.pyw` com `plat.substituir` simulado).
- E2E com o listener real (Xvfb próprio, ex. `:117`, nunca a tela real): carregar `app/ditado.pyw` com `SourceFileLoader`, trocar `d.transcrever` por um iterador de falas, `d.iniciar_fluxo` por um fluxo falso que põe 1 s de áudio alto em `d.quadros`, `d.escrita.rede.post` por uma IA falsa, e chamar `d.plat.rodar(...)` como o `__main__`. Editor GTK que grava o buffer num arquivo a cada mudança. Com `xdotool keydown/keyup`:
  1. Ctrl+Win 1 s → "Reunião na terça às 10 "; Alt+Win+C 1 s (fala "troca terça por quarta") → "Reunião na quarta às 10 " no lugar, log "corrigir: trocado".
  2. De novo com a IA devolvendo o mesmo texto → campo igual, log "a IA devolveu o mesmo texto".
  3. Ditar, `xdotool key x`, Alt+Win+C → campo igual, **um** "nada colado para corrigir" por aperto (a repetição da tecla não repete o bipe) e a luz vermelha na base (`import -window root` 0,15 s depois do keydown).
  4. Ditar, esperar 11 s, Alt+Win+C → "passou de 10 s do colar".
- Cuidado: `pkill -f` com um padrão que também está na linha de comando do próprio shell mata o roteiro; use `pgrep -f "python3 .*e2e/…"`.

## Não perder ditado (sem microfone nem Groq real)
- `tests/test_nao_perder.py`: o `Casador` real com o Ctrl+V do próprio app passando por ele, Groq simulada pela conexão falsa de `test_performance.py` (503, 401, tempo esgotado, sem rede), notificações e reenvio pelo "Colar último ditado".
- E2E (Xvfb próprio): como em "Corrigir falando", com `d.transcrever` demorando 1,5 s. Ditar, segurar o atalho de novo antes de o primeiro colar e soltar 2 s depois → os dois textos no editor, na ordem, e nenhum "outra tecla" no log.

- Gravação esquecida: o limite de 10 min e a falta do modificador físico (`PRESO_S`) encerram sem colar e guardam o áudio.
- Atualização: `tests/test_atualizador.py` (pip antes do código, `VERSION` por último) e, em `test_nao_perder.py`, reinício só depois de colar, pela bandeja e pela janela (`reiniciar.pedido`).

## Não dá para provar aqui
- IA real (modelo `openai/gpt-oss-120b` em `/openai/v1/models` (o llama-3.3-70b foi desligado em 16/08/2026; teste só com mock não pega modelo removido), cada modo, chave inválida → literal): não há chave no Linux; provar no Windows.
- Ditado real (microfone + Groq): Xvfb não tem áudio. Provar numa máquina com microfone e chave.
- Corrigir falando no Windows: `keybd_event` com Shift+← (KEYEVENTF_EXTENDEDKEY), espera dos modificadores por `GetAsyncKeyState`, se Win+Alt+C não colide com atalho do sistema/Copilot, e se o Ctrl+V do próprio app chega ao hook depois de `teclando=False` (apagaria o trecho). Word, Outlook, navegador e WhatsApp: Shift+← por caractere em cada um.
- Atalho preso no Windows: ditar, Win+L segurando o atalho, desbloquear → log "encerrado", nada colado e "Colar último ditado" transcreve.
- Windows (`keyboard` + Casador, `winsound`, bandeja Win32, abaixar outros sons via pycaw): delegar ao notebook `PC-DO-ESCRITORIO`.

## Evidências
- `.verificacao/<data>-<branch>/` (prints e o trecho do `ditado.log`).

## Texto certo (sem microfone nem Groq real)
- `tests/test_lote3.py`: vocabulário em 600 caracteres, segmento com `no_speech_prob` alto descartado, silêncio longo no meio encurtado.
- `tests/test_substituicoes.py`: "aperta enter" só ligado e depois de pontuação; "uma vírgula" e "nova linha de crédito" ficam como ditas; "Oi/Ei Renan" é texto comum (`test_escrita.py`).
- Frase inventada ("Obrigado.", "Tchau."): `test_lote3.py` cobre voz no trecho, confiança, reanálise e sem VAD. Com a Groq simulada devolvendo "Obrigado." para ruído, nada é colado; com fala real de "obrigado", cola.
- Sem cota: `rede.post` simulado com `HTTPError` 429. `retry-after` de até 8 s espera e repete; acima disso cola o texto do TinyASR (modelo em `%APPDATA%\RenanTalk\modelos`; a 1ª carga leva de 7 a 25 s). Só português; "Tchau" sozinho pode sair vazio.
- Com áudio real (só numa máquina com chave): pausa de 5 s no meio não come palavra; ruído sem fala não vira "Obrigado.".

## Pedido de microfone entre PC e celular (Windows)
- Sem celular: `py -3 -m unittest tests.test_controle tests.test_barra` (celular simulado por UDP em 127.0.0.1, vetor comum com o Android, regras, vez na barra).
- Na tela, com o VB-CABLE: ligar no celular → a barra pergunta e o campo em uso não perde o foco; Permitir → a barra encolhe até o ícone, que ganha a bolinha e a dica "Celular ao vivo"; botão direito → "Parar microfone do celular" → o celular desliga.
- Botão direito → "Usar microfone do celular": sem pareamento ou com o app antigo no celular, abre Ajustes › Celular; com o celular fora da rede, "Celular não encontrado" em 5 s.
- Pedido no meio de um ditado: só aparece depois que o ditado sai da barra.
- Barra de tarefas que se oculta sozinha: o ícone fica fora da tela e a barra encolhe para baixo da borda; a bolinha só se vê ao mostrar a barra de tarefas.
- Ícone novo: `py -3 assets/gerar_icone_vivo.py` depois de `gerar_icones.py`.
