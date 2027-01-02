# Design do RenanTalk

Direção "Console": instrumento de áudio. Quase preto, leituras grandes, rótulos em mono e um só azul-luz.
Mesma família do RenanSkip e do RenanRemote. Vale para a janela do PC (`app/ui/`) e para o app Android.
Referência visual: `docs/features/ui-console/prints/prototipo.png` (e `prototipo.html` na mesma pasta).

## Cor
| Papel | Escuro (padrão) | Claro |
|---|---|---|
| Fundo | `#0A0B0D` | `#F4F5F7` |
| Superfície (campo, bloco de leitura) | `#15161A` | `#FFFFFF` |
| Superfície 2 (tecla, botão) | `#1F2126` | `#ECEEF1` |
| Linha / contorno de tecla | `#25272D` / `#30333A` | `#DCDFE4` / `#C9CDD4` |
| Texto / apagado | `#F2F3F5` / `#8D929B` | `#111317` / `#5C626C` |
| Azul-luz / texto sobre ele | `#5AA2FF` / `#05101F` | `#1D64D8` / `#FFFFFF` |
| Certo / aviso / erro | `#4ADE80` / `#F5B94A` / `#FF5A66` | `#137A39` / `#8A5C00` / `#B42318` |

- Azul-luz só no que está ligado ou ativo (seção atual, modificador marcado, interruptor, "hoje", selo SALVO, linha de luz)
  e na ação principal da tela, no máximo uma. Botão comum é tecla, não azul.
- Aviso e erro nunca usam azul. As cores da barra do ditado (da luz, no Linux) são escolha do usuário e só
  aparecem na prévia dela.
- Cor só por variável; nada fixo fora da tabela.
- Contraste: todo texto dá 4,5:1 ou mais sobre fundo, superfície e superfície 2, nos dois temas. Marca que é a
  única pista de um controle (anel do rádio desmarcado) usa o apagado, não o contorno, para dar 3:1.

## Tipo
Geist no texto; Geist Mono nos rótulos em maiúsculas espaçadas (10,5 px, +0,1 em), nas leituras numéricas, nas teclas
e na marca `renan›talk`. Leitura de estado 60/600 (−0,05 em); título de seção 28/600; nome de linha 14,5/550; corpo
14–15; apoio 12,5. Fontes embutidas (`app/ui/fontes`, `android/.../res/font`), licença OFL.

## Forma e espaço
- Janela 800×580 (mínimo 640×480): trilho de 176 px e conteúdo com margem de 36 px.
- Ajuste é linha com filete de 1 px e altura mínima de 68 px; não há cartão em volta de cada ajuste. Cartão (canto 14,
  contorno de 1 px, sem sombra) só em bloco de leitura ou em edição aberta.
- Atalho desligado: interruptor apagado e teclas a 45%, ainda legíveis, porque voltam iguais ao religar.
- Tecla: canto 10, altura 36, contorno interno e base de 2 px. Pílula só em selo e na ilha.
- Android: margem 22 dp, linha de 56 dp, campo com canto 20, ilha em pílula de 44 dp. Claro ou escuro conforme o tema do celular, sem botão no app: a tela, a pílula, a ilha e os avisos trocam juntos (`values/` e `values-night/`).

## Movimento
Curva de saída `cubic-bezier(.23,1,.32,1)`, 120–200 ms, só `transform` e `opacity`. Botão aperta (`scale(.97)`).
Trocar de seção não anima (ação frequente). `prefers-reduced-motion` zera tudo. A linha de luz no pé da janela é a
assinatura: fixa, sem pulsar. Exceção: a barra de progresso do popup de atualização anima a largura (o script dele
não foi tocado).

## Texto
- No máximo uma linha de apoio por ajuste, e só quando muda o que a pessoa faz.
- "Salva sozinho" não se escreve: o selo SALVO aparece ao gravar.
- Rótulo mono nomeia o dado (`ESTADO`, `HOJE`, `ÚLTIMO · 14:32 · OUTLOOK`); sem subtítulo que repete o título.
- Erro e ação sem volta mantêm o texto completo.

## Barra do ditado (Windows)
Programa próprio (`barra/`); cores, medidas e prazos em `barra/src/contas.rs` e `janela.rs`. No Linux continua a linha de luz.
- Pílula de 46 px, por cima de qualquer app, sem tirar o foco. Tamanho 0,85 / 1 / 1,25. Segue o modo de aplicativo do Windows:
  `#0E1013` com fio `#2B2E35` no escuro, `#FFFFFF` com fio `#C9CDD4` no claro; texto, apagado, certo, aviso e erro são os da tabela.
- Cor sempre chapada, nunca degradê.
- Manrope 500 e 600, só nela e na ilha do Android: 13 px no microfone e no botão, 14 nas mensagens, 15 no tempo.
- Voz e botão Reanalisar numa cor só, escolhida nos ajustes (escuro / claro): azul `#5AA2FF` / `#1D64D8`, verde `#4ADE80` / `#137A39`,
  roxo `#A78BFA` / `#6D43D9`, âmbar `#F5B94A` / `#A86800`. Contorno colorido só no erro.
- Faixa de áudio com poucas barras grossas: 5 px de largura, 8 px de passo, ponta redonda; no silêncio viram bolinhas. Anda uma barra por vez. Voz normal fica perto de 70% da altura: a folga acima é o que mostra as sílabas.
- Assinatura: no envio a gravação inteira fica na barra e se acende da esquerda para a direita; as mesmas barras correm para o meio, viram um ponto e dele nasce o selo verde (22 px, ✓ na cor do bloco), que abre espaço para "Colado". Tudo em ~0,6 s.
- Sem campo de texto com o foco: "Nenhum campo de texto" com o botão "Copiar", por 8 s; o clique vira o selo com "Copiado" e a barra fecha.
- Microfone do celular: a pergunta leva o ícone de microfone e dois botões, "Recusar" neutro (superfície 2) e "Permitir" na cor da voz; a espera leva só "Cancelar", neutro. Clicado um, o outro apaga a 40% até a resposta. Recado é só texto, 4 s. Texto que não cabe ganha reticências.
- Aceito, a barra encolhe até o ícone da bandeja em 420 ms: o texto apaga, a pílula fecha em círculo e vira a bolinha verde de 11 px, a mesma de "ao vivo". Um aviso novo no meio do caminho a traz de volta.
- Aviso sempre em texto ("Não ouço sua voz", "Não ouvi sua voz"), com "Reanalisar" quando há áudio guardado. Nunca só a cor.
- Animações desligadas no Windows: os estados trocam sem movimento.

## Android
- Tela do app: marca, `ESTADO` com a leitura ("Pronto." ou o que falta), três selos, os passos que faltam (só o
  primeiro em azul), o campo de teste com a pílula "Ditar" e oito linhas que abrem ali mesmo, uma por vez
  (Microfone do PC, Vocabulário, Chave Groq, Modelo offline, Acessibilidade, Apps sem a aba, Áudios não ouvidos, Atualização). O valor de cada ajuste fica na própria linha.
- Ilha: parada é a pílula "Ditar" (microfone azul); gravando cresce com ✕, as barras da voz, o tempo e ↑ azul, com
  contorno e halo azuis. Opaca, no tema do celular.
- Barras, acender no envio e selo do ✓ de "Colado": os mesmos da barra do Windows, em azul (`Barras.kt` repete `barra/src/contas.rs`; mudou uma, muda a outra).
  Cápsula de 268 dp gravando, 230 escrevendo e 136 no ✓. Manrope 500 e 600 no tempo (14), em "Colado" (14) e em "Não ouço sua voz" (13).
- Aviso da ilha: pílula escura; só o erro ganha cor (vermelho, com o contorno da tela). Recado ("Cancelado.") é neutro.
- Esconder num app: ao arrastar a pílula para o lado aparece, 40 dp acima dela, o alvo "Esconder aqui" (pílula de
  44 dp, `superficie` com contorno; entra em 180 ms). Com o dedo nele o alvo inverte (fundo `texto`, texto `fundo`, contorno mantido),
  a pílula "Ditar" cai a 45% e o celular vibra; sem azul nem vermelho, porque esconder não é erro nem ação principal.
  Ao soltar, recado neutro "Escondido neste app · Desfazer", tocável por 10 s.

- Pedido de microfone (PC ↔ celular): um cartão no alto da tela, abaixo da barra de status (canto 22, `superficie` com contorno, 8 dp da
  borda, até 420 dp de largura), em Manrope: título 16/600, apoio 13,5/500 apagado, botões de 48 dp lado a lado (Recusar neutro, Permitir azul).
  O mesmo cartão é a pergunta, a espera ("Aguardando o PC", com Cancelar) e o desfecho, que some em 3 s. Entra em 200 ms; recusado,
  sai em 140; aceito, encolhe em 420 ms na direção do microfone da barra de status: o pedido vira o sinal de "em uso".
  Bloqueado ou no meio de um ditado, a pergunta é notificação com os mesmos textos, sem som. Toque nos primeiros 0,5 s não conta.
  Apagar a tela com o cartão aberto também o troca pela notificação. Notificação negada com PC pareado: vira um passo na tela do app, sem tirar o "Pronto.".
- Microfone em uso: notificação fixa com Parar, ícone na barra de status e bolinha no ícone do app; verde (`certo`) só aqui.

## Organização da janela
Início · Histórico · Palavras (vocabulário, suas regras, comandos falados) · Escrita · Atalhos ·
Ajustes (Som, Aparência, Celular, Chave, Sobre).
