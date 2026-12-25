---
name: verificar-icones
description: "Verifica o ícone do RenanTalk: SVG fonte, gerador, PNG/ICO/BGRA do PC e as cópias do desenho na janela e no Android. Use após mudar assets/**, app/icones/**, config/icons/** ou o desenho do ícone em app/ui e android, ou quando pedirem para trocar o ícone."
---
# Verificar ícones

## Cobre
- Fonte: `assets/icone.svg` (caixa de 64, canto 15). Gerador: `assets/gerar_icones.py`.
- Gerados: `app/icones/renantalk.ico` (16 a 256), `renantalk.png` (256), `renantalk-64.png` (bandeja do Linux),
  `marca-{16,20,24,32}.bgra` (cabeçalho do menu da bandeja), `config/icons/icon.ico` e `icon.png` (janela Tauri).
- Cópias à mão do mesmo desenho: `app/ui/index.html` (favicon em data URI e a marca de 34 px da barra lateral),
  `app/ui/atualizando.html` (popup de atualização) e `android/app/src/main/res/drawable/icone_frente.xml` +
  `icone_fundo.xml` (o desenho de 64 deslocado 22 dp; a frente serve também de ícone temático).
- Atalhos criados na instalação (`instalar.ps1`, `instalar.sh`) e pelo app (`app/comum.py`) apontam para
  `app/icones` da cópia instalada, nunca para uma cópia do ícone na pasta de configuração.

## Preparar ambiente
- O gerador precisa de Node 22+ e de um Edge/Chromium. Na VM cloud o Chromium da imagem só abre com `--no-sandbox`:
  ```bash
  B=$(mktemp -d); printf '#!/bin/sh\nexec %s --no-sandbox "$@"\n' "$(ls -d /opt/pw-browsers/chromium-*/chrome-linux/chrome | head -1)" > $B/chromium; chmod +x $B/chromium
  PATH="$B:$PATH" python3 assets/gerar_icones.py
  ```
  Esperado: última linha `ícones gerados em …/app/icones` (os erros de dbus e GPU do Chromium são ruído).

## Roteiro
1. Depois de gerar, desfaça os ícones do menu se o desenho deles não mudou:
   `git checkout -- $(git ls-files 'app/icones/menu-*.bgra')`. O gerador regrava todos, e outro navegador
   arredonda diferente do Edge: os bytes mudam sem o desenho mudar.
2. `git status --short` → só `marca-*.bgra`, `renantalk-64.png`, `renantalk.ico`, `renantalk.png`,
   `config/icons/icon.ico` e `icon.png` entre os gerados.
3. `cmp app/icones/renantalk.ico config/icons/icon.ico && cmp app/icones/renantalk.png config/icons/icon.png` → sem saída.
4. Cópias do `index.html` iguais à fonte:
   ```bash
   python3 - <<'PY'
   import re, urllib.parse
   s = re.sub(r'>\s+<', '> <', re.sub(r'<!--.*?-->', '', open('assets/icone.svg', encoding='utf-8').read(), flags=re.S)).strip()
   h = open('app/ui/index.html', encoding='utf-8').read()
   assert urllib.parse.quote(s) in h, 'favicon diferente do icone.svg'
   assert s.replace('<svg ', '<svg width="34" height="34" ', 1) in h, 'marca diferente do icone.svg'
   print('cópias do index.html iguais ao icone.svg')
   PY
   ```
5. Olhe os quadros do `.ico` em tamanho real (a bandeja usa 16 a 32 px):
   ```bash
   python3 - <<'PY'
   import os, struct, tempfile
   d = open('app/icones/renantalk.ico', 'rb').read(); out = tempfile.mkdtemp()
   for i in range(struct.unpack('<HHH', d[:6])[2]):
       w, _, _, _, _, _, tam, off = struct.unpack('<BBBBHHII', d[6 + 16 * i:22 + 16 * i])
       open(f'{out}/ico-{w or 256}.png', 'wb').write(d[off:off + tam])
   print(out, sorted(os.listdir(out), key=lambda n: int(n[4:-4])))
   PY
   ```
   Esperado: 9 arquivos, `ico-16.png` a `ico-256.png`. Abra o de 16, o de 24 e o de 256: o desenho se lê nos três.
6. Abra `app/ui/atualizando.html` direto no Chromium (roda a demonstração) e `app/ui/index.html`: o popup e a
   barra lateral mostram o mesmo desenho do `icone.svg`. Tire print dos dois.
7. `icone_frente.xml` e `icone_fundo.xml`: mesmas medidas e cores do SVG; o desenho fica dentro do círculo de
   66 dp no centro dos 108 dp (área segura do ícone adaptável).

## Casos de borda
- Desenho com faixa ou detalhe fino: confira o quadro de 16 px ampliado; o que some ali não chega à bandeja.
- Elemento do ícone animado no `atualizando.html`: se o elemento sair do desenho, tire junto a regra CSS dele.
- Mudou os ícones do menu (`MENU` no gerador): aí os `menu-*.bgra` entram no commit; confira o menu na bandeja.

## Evidência obrigatória
- Print dos quadros do `.ico` (16, 24 e 256), do popup e da barra lateral, antes e depois.
- Saída dos passos 3 e 4.

## Limites
- Bandeja do Windows e do Linux, atalho da área de trabalho, janela Tauri e tela inicial do Android só no
  aparelho, depois do release: declare "não verificado na nuvem".
- O XML do Android só é compilado no CI do PR (`assembleDebug`).
