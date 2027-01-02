# Spec · Barra do ditado e detecção de voz

- Projeto: feature avulsa
- Objetivo: a barra sempre diz o que está acontecendo e nenhuma fala se perde por "não ouvi".
- Fora do escopo: barra nova no Linux; trocar o serviço de transcrição.

## Cenários de aceite

| ID | Cenário (ação → resultado) | Estado | Prova |
|---|---|---|---|
| C1 | Ditar baixo no PC → o texto é colado | passou | voz sintética com pico de 0,3% do máximo, VAD e Groq reais: frase certa (antes: recusada) |
| C2 | Ditar baixo no celular → o texto é inserido | em andamento | regra nova com teste unitário no CI; falta ditar num celular real |
| C3 | "Não ouvi" no PC → Reanalisar manda o mesmo áudio direto para a transcrição | passou | app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11: 3 silêncios seguidos com o botão; clique real colou no campo sem tirar o foco (`prints/barra-nova.png`) |
| C4 | "Não ouvi" no celular → Reanalisar manda o mesmo áudio direto para a transcrição | em andamento | emulador Android 14 e 15, claro e escuro: o toque em Reanalisar mandou o áudio guardado direto para a transcrição (chave falsa: prova o envio, não o texto); falta fala real no celular |
| C5 | "Não ouvi" no PC → áudio, microfone, volume e motivo ficam numa pasta local, com limite de 50 e 30 dias | passou | `test_nao_perder.py` (dados, 50, 30 dias) e prova com FLAC e JSON na pasta |
| C6 | "Não ouvi" no celular → o mesmo, com botão para compartilhar e para apagar | em andamento | guardar, limites e apagar com teste no CI; falta compartilhar num celular real |
| C7 | Gravar no PC → as barras correm com a voz, com microfone em uso e tempo; só ruído mostra "Não ouço sua voz" | passou | app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11, nos temas claro e escuro (17 de 17 em cada): barras, microfone e tempo; silêncio e ruído avisam (`prints/barra-nova.png`) |
| C8 | Gravar no celular → as barras correm com a voz e o tempo usa o número novo; só ruído avisa | passou | prints da barra real nos temas claro e escuro (voz, silêncio, 10 min) e testes da voz e do relógio no CI; no emulador Android 14 e 15 o microfone em silêncio mostrou "Não ouço sua voz" (`prints/barra-celular.png`); fluidez e fala real só no celular |
| C9 | Enviar → a gravação fica na barra, se acende da esquerda para a direita e as próprias barras viram o ✓ de "Colado" (o fim mudou em 02/01/2027: C12) | passou | PC: app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11, nos temas claro e escuro (17 de 17 em cada): a gravação se acende e vira o ✓ (`prints/barra-nova.png`). Celular: prints e quadros do movimento nos dois temas no CI, com animações ligadas e desligadas (`prints/barra-celular.png`, `prints/barra-celular.gif`) |
| C12 | Resultado do ditado → as barras se juntam num ponto que vira o selo verde com ✓ e abre espaço para "Colado" (substitui o fim do C9) | passou | PC: fluxo do app com transcrição simulada e o executável do CI, no Windows 11, nos temas claro e escuro (`prints/selo-pc.png`, `prints/selo-pc.gif`). Celular: prints do CI nos dois temas (`prints/selo-celular.png`) |
| C13 | Ditar ou colar o último no PC sem campo de texto com o foco → nada é colado e a barra oferece Copiar; o clique deixa o texto na área de transferência e a barra fecha | passou | Mesmo roteiro, com clique real no botão, nos dois temas: nada colado, texto na área de transferência, foco na página e barra fechada (`prints/copiar-pc.png`). Leitura do foco no Edge: 7 de 7 páginas certas, 2 vezes. Colar último: só `tests/test_sem_campo.py` |
| C10 | Cor, posição, liga/desliga e bandeira do inglês continuam valendo no PC | passou | app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11, nos temas claro e escuro (17 de 17 em cada): cor, posição, tamanho, desligada, bandeira e mãos livres (`prints/barra-nova.png`) |
| C11 | Ajustes › Som → cada microfone tem nível ao vivo e o CABLE Output aparece como celular | pendente | — |

## Dados e schema
Nenhum banco muda. Pasta local nova de áudios em `%APPDATA%\RenanTalk` e no armazenamento privado do app Android.

## Quem depende do que muda
- `app/plataforma_linux.py` tem a sua própria luz: os estados novos precisam ser aceitos lá, sem mudar o desenho.
- Ajuste "Espessura" da luz: passa a ser o tamanho da barra.
- Texto do Android "nada é gravado no aparelho": muda com C6.
- Fatiador do ditado longo usa os trechos de fala: segue com o detector.

## Irreversível
Nada.
