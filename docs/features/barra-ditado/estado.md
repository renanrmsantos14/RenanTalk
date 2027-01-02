# Barra do ditado e detecção de voz

- Objetivo: a barra do ditado sempre diz o que está acontecendo, no PC e no celular, e nenhuma fala se perde por "não ouvi".
- Pronto quando: um ditado em voz baixa vira texto no PC e no celular, e um "não ouvi" mostra Reanalisar e deixa o áudio guardado no aparelho.
- Fora do escopo: barra nova no Linux (a luz atual continua; a detecção nova vale lá também); trocar o serviço de transcrição.
- Nível: 2 (PC e Android, vários fluxos)
- Etapa: 5 de 7 Construir
- Próximo passo: ok do merge do selo e do Copiar ([#70](https://github.com/renanrmsantos14/RenanTalk/pull/70)); ok do merge da barra no Android (4); depois Ajustes › Som (5), em outra sessão. C2, C4 e C6 ainda sem prova em celular real
- Branch e PR: feat/barra-android, [#66](https://github.com/renanrmsantos14/RenanTalk/pull/66). Mergeados: [#65](https://github.com/renanrmsantos14/RenanTalk/pull/65) ("Obrigado" e reserva local, v0.0.62), [#63](https://github.com/renanrmsantos14/RenanTalk/pull/63) (tarefa 3b, v0.0.61), [#64](https://github.com/renanrmsantos14/RenanTalk/pull/64) (CI), [#60](https://github.com/renanrmsantos14/RenanTalk/pull/60) (tarefas 1 e 2, v0.0.58), [#61](https://github.com/renanrmsantos14/RenanTalk/pull/61) (v0.0.59) e [#62](https://github.com/renanrmsantos14/RenanTalk/pull/62) (tarefa 3, v0.0.60)
- Protótipo: `prototipo-faixas.html`, O. Cheia, com o bloco no tema do Windows (substitui a A. Barras de `prototipo.html`); fonte Manrope
- Conceito: retorno do sistema · a faixa de áudio anda com a voz e, ao enviar, a gravação inteira fica na barra e se acende da esquerda para a direita, até virar o ✓
- Direção: faixa de áudio comum, moderna e simples; cena: por cima de qualquer app, no tema do Windows; cor chapada, nunca degradê; assinatura: poucas barras grossas e redondas que viram o ✓. Inventário que continua: cor, posição, liga/desliga, bandeira do inglês, mãos livres
- Go: 31/12/2026 23:25 por Renan (card)
- PROD: v0.0.62 publicada em 01/01/2027; a barra nova do PC saiu na v0.0.61
- Atualizado: 02/01/2027

## Decisões
| Data | Decisão | Por quê | Quem decidiu |
|---|---|---|---|
| 31/12/2026 | A luz do PC vira uma barra parecida com a do celular | hoje ela se mexe com ruído e não informa nada | Renan |
| 31/12/2026 | Desenho A (Fita) e número da A | escolha no card | Renan |
| 31/12/2026 | Reanalisar no "não ouvi" e gravar esses áudios como log | voz real recusada no PC e no celular | Renan |
| 31/12/2026 | Guardar os últimos 50 áudios, por até 30 dias, só no aparelho, com botão de apagar | limite de espaço e privacidade | assumido |
| 01/01/2027 | Desenho A (Barras que viram o ✓) e fonte Manrope no lugar da Fita | fonte melhor, visual mais moderno e animação mais legal | Renan (card) |
| 01/01/2027 | Barra em Rust com GDI+, em processo próprio (`barra/`) | comparada com 6 alternativas neste PC, abaixo | assumido, pelos números |
| 01/01/2027 | Poucas barras grossas, cor chapada (protótipo O) no lugar das barras em degradê | o degradê azul-roxo parecia genérico; quer moderno e simples | Renan (card) |
| 01/01/2027 | Bloco segue o tema do Windows (modo de aplicativo) | escolha no card | Renan (card) |
| 01/01/2027 | Sem agulha no envio; contorno vermelho só no erro; botão na cor escolhida para a voz | mais simples | assumido |
| 01/01/2027 | "Obrigado", "tchau" e outras frases que o Whisper inventa só valem com voz no trecho (PC) e com confiança no texto (PC e celular) | áudio quase sem fala colava "Obrigado" | Renan (pedido) |
| 01/01/2027 | Sem a cota da Groq, o PC usa um modelo local pequeno: TinyASR pt no lugar do Parakeet | comparação abaixo; pediu modelo pequeno e econômico | Renan (pedido) |
| 01/01/2027 | O modelo local baixa sozinho na abertura (55 MB) e fica 30 min na memória depois do uso | sem internet não dá para baixar; a carga leva de 7 a 25 s | assumido |
| 01/01/2027 | Cota que libera em até 8 s: espera e tenta a Groq de novo | limite por minuto; sai mais certo que o modelo local | assumido |
| 01/01/2027 | Ilha do Android: azul de sempre, Manrope no tempo, "Colado" ao lado do ✓ por 1,3 s (era 0,65) | igual ao PC; o ✓ leva 0,5 s para se formar | assumido |
| 01/01/2027 | Áudio reenviado no celular se acende com barras iguais | as barras na memória podem ser de outra gravação | assumido |
| 02/01/2027 | As barras se juntam num selo verde com ✓ (D), no lugar de formarem o ✓ | escolha entre 4 animações | Renan (card) |
| 02/01/2027 | Sem campo de texto com o foco o PC não cola e oferece Copiar por 8 s; sem certeza, cola como antes | "Colado" aparecia com o cursor fora do campo | Renan (card) |
| 02/01/2027 | Foco lido pela UI Automation (`app/foco.py`); o "não" só vale repetido; com a barra desligada, cola sempre | o Chrome responde errado à primeira leitura | assumido |

### Modelo local (01/01/2027)
100 frases do FLEURS pt (1368 s de áudio), 2 threads, i5-1334U com o PC em uso.

| Modelo | Palavras erradas | s por 10 s de áudio | Disco | Memória no fim | Áudio sem fala |
|---|---|---|---|---|---|
| TinyASR pt | 7,6% | 0,53 | 69 MB | 528 MB | vazio |
| Whisper base | 17,1% | 2,79 | 161 MB | 758 MB | inventa |
| Whisper tiny | 35,1% | 1,97 | 104 MB | 467 MB | inventa |

O TinyASR só entende português e falha em fala muito curta ("Tchau"). A carga demorada é o planejador de memória do ONNX Runtime no encoder; não é disco.

### Comparação de tecnologias (01/01/2027)
Mesma barra gravando; i5-1334U, Iris Xe, tela de 120 Hz; mediana de 3 rodadas por condição. "Ocupado" = 8 processos em laço. Código nos ramos `bench/*`.

| Tecnologia | Quadros/s, ocupado | Intervalo p99, ocupado | CPU (1 núcleo) | GPU 3D | Memória | Abrir |
|---|---|---|---|---|---|---|
| Rust + GDI+ | 120 | 9,8 ms | 8,7% | 0% | 1,9 MB | 29 ms |
| Blood 0.0.30 | 120 | 9,6 ms | 4,6% | 7,8% | 38,7 MB | 113 ms |
| Rust + GPUI 0.3.0 | 120 | 9,6 ms | 8,7% | 6,5% | 38,7 MB | 97 ms |
| Rust + Direct2D | 119 | 9,4 ms | 14,2% | 6,3% | 34,2 MB | 68 ms |
| Python (anterior) | 51 | 24,3 ms | 7,3% | 0% | 23,3 MB | 200 ms |
| C# WPF | 115 | 16,7 ms | 63,2% | 8,9% | 84,7 MB | 468 ms |
| WebView2 (Tauri) | 99 | 10,6 ms | 47,2% | 6,1% | 98,7 MB | 380 ms |

CPU, GPU, memória e abertura: PC livre. Quadros e intervalos são contados por cada programa, não por captura da tela. Memória não inclui a da placa de vídeo.

## Tarefas e provas
| # | Tarefa | Depende de | Cenários (IDs da spec) | Modelo | Feita |
|---|---|---|---|---|---|
| 1 | Detecção, áudios guardados e reanálise no PC (`app/audio.py`, `app/ditado.pyw`) | — | C1, C3, C5 | sessão principal | 31/12/2026 |
| 2 | Detecção, áudios guardados e reanálise no Android (`Regras.kt`, `BolhaService.kt`, `ConfigActivity.kt`) | — | C2, C4, C6 | sessão principal | código 31/12/2026; falta celular real |
| 3 | Barra no PC (`barra/`, `app/luz.py`) (tela: design-ui) | 1 | C3, C7, C9, C10 | sessão principal | 01/01/2027, provada no PC, v0.0.60 |
| 3b | Desenho novo da barra no PC (tela: design-ui) | 3 | C7, C9, C10 | sessão principal | 01/01/2027: 1ª prova nos dois temas achou a voz normal no teto da barra; corrigido e provado de novo, 17 de 17 em cada tema |
| 4 | Barra no Android (`IlhaView.kt`) (tela: design-ui) | 2 | C4, C8, C9 | sessão principal | 01/01/2027: C8 e C9 provados por prints e emulador; C4 com o envio provado, falta fala real ([#66](https://github.com/renanrmsantos14/RenanTalk/pull/66)) |
| 5 | Seletor de microfone com nível e nome do celular (`app/ui/index.html`) (tela: design-ui) | — | C11 | sessão principal | |

## Pendências e fora de escopo
- Por que o microfone Realtek não gera fala reconhecível: sem causa confirmada; os áudios guardados vão mostrar.

## Retro
-
