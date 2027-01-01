# Spec · Barra do ditado e detecção de voz

- Projeto: feature avulsa
- Objetivo: a barra sempre diz o que está acontecendo e nenhuma fala se perde por "não ouvi".
- Fora do escopo: barra nova no Linux; trocar o serviço de transcrição.

## Cenários de aceite

| ID | Cenário (ação → resultado) | Estado | Prova |
|---|---|---|---|
| C1 | Ditar baixo no PC → o texto é colado | passou | voz sintética com pico de 0,3% do máximo, VAD e Groq reais: frase certa (antes: recusada) |
| C2 | Ditar baixo no celular → o texto é inserido | em andamento | regra nova com teste unitário no CI; falta ditar num celular real |
| C3 | "Não ouvi" no PC → Reanalisar manda o mesmo áudio direto para a transcrição | passou | app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11: 3 silêncios seguidos com o botão; clique real colou no campo sem tirar o foco (`prints/barra-pc.png`) |
| C4 | "Não ouvi" no celular → Reanalisar manda o mesmo áudio direto para a transcrição | em andamento | o aviso tocável aparece no emulador (Android 14 e 15, claro e escuro); falta tocar com fala real |
| C5 | "Não ouvi" no PC → áudio, microfone, volume e motivo ficam numa pasta local, com limite de 50 e 30 dias | passou | `test_nao_perder.py` (dados, 50, 30 dias) e prova com FLAC e JSON na pasta |
| C6 | "Não ouvi" no celular → o mesmo, com botão para compartilhar e para apagar | em andamento | guardar, limites e apagar com teste no CI; falta compartilhar num celular real |
| C7 | Gravar no PC → as barras correm com a voz, com microfone em uso e tempo; só ruído mostra "Não ouço sua voz" | em andamento | falta provar o desenho novo; no anterior (v0.0.60) passou: app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11: barras, microfone e tempo; silêncio e ruído mostram "Não ouço sua voz" (`prints/barra-pc.png`) |
| C8 | Gravar no celular → as barras correm com a voz e o tempo usa o número novo; só ruído avisa | pendente | — |
| C9 | Enviar → a gravação fica na barra, se acende da esquerda para a direita e as próprias barras viram o ✓ de "Colado" | em andamento | falta provar o desenho novo no PC e o celular; no anterior (v0.0.60) passou no PC: app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11: o brilho percorre a gravação e as barras viram o ✓ (`prints/barra-pc.gif`) |
| C10 | Cor, posição, liga/desliga e bandeira do inglês continuam valendo no PC | em andamento | falta provar o desenho novo; no anterior (v0.0.60) passou: app real com voz sintética, transcrição simulada e o executável do CI, no Windows 11: cor, posição, espessura, desligada, bandeira e mãos livres (`prints/barra-pc.png`) |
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
