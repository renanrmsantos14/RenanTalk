# RenanTalk

Ditado por voz para Windows, leve e direto ao ponto. Segure **Ctrl + Win**, fale e solte: o texto aparece onde estiver o cursor, em qualquer programa.

A transcrição usa o **Whisper large-v3 na Groq**, com ótima precisão em português e resposta em menos de 1 segundo. O programa ocupa cerca de **30 MB de RAM** e praticamente nada de CPU quando está parado.

## Como funciona

| Momento | O que você vê |
|---|---|
| Segurou Ctrl + Win | Bipe agudo e a barra do ditado aparece embaixo na tela ativa, com o microfone em uso, o tempo e barras que acompanham a sua voz. Se só chega ruído, ela diz "Não ouço sua voz". |
| Soltou | Bipe e a gravação se acende da esquerda para a direita enquanto transcreve. |
| Pronto | As barras viram um ✓ ("Colado"), o texto é colado com Ctrl + V e a área de transferência volta ao que era antes. |
| Erro | Bipe grave e o motivo na barra, em vermelho (e no log). |
| Não ouviu sua voz | Bipe grave e "Não ouvi sua voz" na barra, com o botão **Reanalisar**, que manda o mesmo áudio direto para a transcrição. Uma notificação diz o microfone em uso; troque em **Ajustes › Som › Microfone**. |

No Linux, no lugar da barra há uma linha de luz na borda da tela, que acende em vermelho no erro.

- Segurando **Shift + Win** em vez de Ctrl + Win, você fala em português e o texto é colado em inglês (tradução pela IA de texto da Groq).
- **Corrigir falando:** até 10 s depois de colar, segure **Alt + Win + C**, diga a mudança ("troca terça por quarta", "mais curto") e solte. O trecho colado é selecionado de volta e trocado no lugar pela IA de texto da Groq. Vale só para o último trecho, no mesmo programa e sem nada digitado no meio; fora disso, ou se a IA falhar, o campo fica como estava, a barra mostra o motivo, que também vai ao log. Em terminais não funciona.
- **Mãos livres:** dois toques rápidos em Ctrl + Win (ou Shift + Win) travam a gravação (bipe curto); fale à vontade, digitar não cancela, e o próximo toque encerra. Esquecido travado, encerra sozinho em 10 min.
- Com o comando ligado (tela **Palavras › Comandos falados**; vem desligado), termine o ditado com **"aperta enter"**, sozinho ou depois de pontuação ("Pode mandar. Aperta enter."), para colar e mandar Enter. Só "aperta enter" manda o Enter sozinho.
- No modo Revisado, frases curtas (até 6 palavras) sem autocorreção falada ("na verdade", "quer dizer") não passam pela IA: só ganham maiúscula, ponto e perdem "hã"/"hum".
- **Atalhos que você não usa:** em **Atalhos**, desligue colar, traduzir ou corrigir. Desligado não dispara e libera as teclas para outro; ao religar, volta a mesma combinação. Em instalação nova, traduzir e corrigir vêm desligados.
- Apertar outra tecla junto (ex.: Ctrl + Win + →) cancela o ditado e deixa o atalho do Windows funcionar.
- Gravações muito curtas são ignoradas. Em silêncio, nada é colado (o Whisper costuma inventar texto quando recebe silêncio) e, a partir de 1 s de gravação, o app avisa que não ouviu sua voz; a notificação aparece no máximo uma vez a cada 5 min por microfone.

## Microfone do celular (Windows)

A voz do celular (app Android do RenanTalk) chega ao PC como um microfone, pelo Wi-Fi local, cifrada.

1. Instale o [VB-CABLE](https://vb-audio.com/Cable/) como administrador e reinicie o PC.
2. Em **Configurações… → Ajustes → Celular**, marque "Usar o celular como microfone" (desligado por padrão; desligado, nenhuma porta fica aberta). Depois de parear, ligue pelo celular ou pelo botão direito no ícone do PC: o outro lado sempre pergunta antes, e a bolinha verde no ícone mostra que a voz está chegando.
3. No RenanTalk do celular, abra **Microfone do PC**, toque em **Ler QR do PC** e confirme **Parear**. Se o Windows perguntar, permita o Python na rede privada (porta 47800/UDP).
4. No celular, ligue o interruptor da linha **Microfone do PC**. No programa que vai ouvir, escolha o microfone **CABLE Output**.

"Novo código" troca a chave: o celular precisa parear de novo. Celular e PC precisam estar na mesma rede; se o IP do PC mudar, desligue, ligue e leia o QR outra vez.

## Instalação

Requisitos: Windows 10/11 e uma chave gratuita da Groq ([console.groq.com/keys](https://console.groq.com/keys)).

Baixe o **[RenanTalk-Instalador.exe](https://github.com/renanrmsantos14/RenanTalk/releases/latest/download/RenanTalk-Instalador.exe)** e dê dois cliques. O mesmo arquivo serve para instalar e para atualizar: ele sempre busca a última versão.

Ele instala o que faltar (inclusive o Python), fecha o RenanTalk aberto sem cortar um ditado, coloca o programa para iniciar com o Windows e o abre. Ajustes, chave e histórico ficam como estão. Na primeira vez, o RenanTalk pede a chave da Groq.

O arquivo não tem assinatura paga. Se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações** e em **Executar assim mesmo**. Se a instalação falhar, o motivo está em `%LOCALAPPDATA%\RenanTalk\instalar.log`.

Pelo PowerShell, o resultado é o mesmo:

```powershell
irm https://raw.githubusercontent.com/renanrmsantos14/RenanTalk/main/instalar.ps1 | iex
```

## Ícone perto do relógio

Clique no ícone do RenanTalk (na área de notificação ou na setinha `^`):

- **Configurações…**: abre a janela do RenanTalk (segue o tema claro/escuro do Windows):
  - **Vocabulário**: nomes, siglas e termos que o ditado deve escrever certo (ex.: nomes de clientes, `Dataverse`, `RD Station`). Adicione com Enter, remova no ✕; salva sozinho e vale no próximo ditado. Cabem cerca de 850 caracteres; o que passar fica riscado e de fora.
  - **Início e Substituições**: resumo dos ditados e sugestões de termos novos (aceite ou ignore); comandos falados ("nova linha", "ponto final", "vírgula"…) e regras próprias `quando eu disser => escreva` em `substituicoes.txt`.
  - **Escrita com IA**: modo padrão (Literal, Revisado, Formal/e-mail ou WhatsApp) e modo por aplicativo (ex.: Outlook → Formal, WhatsApp → WhatsApp, VS Code → Literal). Fora do Literal, a IA de texto da Groq reescreve o ditado antes de colar; se ela falhar ou passar de 4 s, cola o texto como você falou.
  - **Chave Groq**: cola a chave nova; ela é validada na Groq antes de ser salva.
  - **Sobre**: versão, memória em uso, ditados do dia, atualização e log.
- **Procurar atualização**: verifica agora em vez de esperar o ciclo automático.

A janela de configurações roda num processo à parte, escrito em Rust/Tauri (WebView2 no Windows, WebKitGTK no Linux), e só consome memória enquanto está aberta. Se o executável dela não existir, abre a versão antiga (servidor local em `127.0.0.1` com token, no navegador). O Esc sai do campo e só fecha a janela quando não há nada por salvar. Se `ajustes.json`, `vocabulario.txt` ou `substituicoes.txt` estiverem ilegíveis, ela avisa, copia o arquivo para `.bak` e não grava por cima até ser corrigido e a janela reaberta.
- **Ver log** e **Sair**.

## Atualização automática

Todo push na `main` que altera `app/` ou `requirements.txt` gera um release novo pelo GitHub Actions (versão `0.0.N`, PATCH + 1, com data e hora de Brasília).

O app instalado procura releases 1 minuto depois de iniciar e depois a cada 6 horas. Quando há versão nova, ele baixa o `RenanTalk.zip`, substitui os arquivos, instala dependências novas, avisa com uma notificação e reinicia sozinho, sem interromper um ditado em andamento. A versão atual aparece no menu do ícone.

## Onde ficam as coisas

| O quê | Onde |
|---|---|
| Programa | `%LOCALAPPDATA%\RenanTalk\app` |
| Chave da Groq | `%APPDATA%\RenanTalk\chave.txt` (nunca vai para o repositório) |
| Vocabulário | `%APPDATA%\RenanTalk\vocabulario.txt` (um termo por linha; `#` comenta) |
| Histórico de ditados | `%APPDATA%\RenanTalk\historico.db` (SQLite; textos dos últimos 30 dias, só neste computador) |
| Log | `%APPDATA%\RenanTalk\ditado.log` |
| Início automático | `shell:startup\RenanTalk.lnk` |

## Estrutura do código

```
app/
  ditado.pyw      atalho, gravação, envio à Groq, colagem e ciclo de atualização
  luz.py          conversa com a barra do ditado (Windows)
  bandeja.py      ícone, menu, notificações, chave e vocabulário
  configuracoes.py  versão antiga da janela (servidor local + navegador), usada sem o executável Rust
  ui/index.html   interface da janela de configurações
  atualizador.py  leitura do último release e troca dos arquivos
  VERSION         preenchido pelo workflow de release ("dev" localmente)
barra/            barra do ditado em Rust (GDI+), um processo próprio, sem foco
config/           janela de configurações em Rust/Tauri
android/          app Android
.github/workflows/release.yml
instalador/       RenanTalk-Instalador.exe (NSIS) e o teste dele no CI
instalar.ps1     instalação e atualização no Windows (o .exe roda este script)
```

Para rodar do código-fonte: `py -3 -m pip install --user -r requirements.txt` e `pythonw app\ditado.pyw`. Com `VERSION` em modo `dev`, a atualização automática fica desligada.

## Privacidade

O áudio de cada ditado é enviado à API da Groq para transcrição. O áudio não é gravado em disco, com uma exceção: quando o app diz "não ouvi sua voz", ele guarda aquele áudio só neste computador (`%APPDATA%\RenanTalk\nao-ouvidos`, os últimos 50, por até 30 dias), para dar para conferir a detecção. O texto de cada ditado fica guardado só neste computador, em `historico.db`, por 30 dias (depois é apagado sozinho); você pode ver, corrigir, excluir um item ou apagar tudo na aba Histórico. Nos modos com IA (Revisado, Formal, WhatsApp), no "Ei Renan" (que também envia o texto selecionado) e nos atalhos de traduzir e de corrigir falando, o texto transcrito também é enviado à Groq para ser reescrito; no modo Literal (padrão) o texto não sai do computador. O log registra só duração e tamanho do texto, nunca o conteúdo.

## Problemas comuns

- **Nada é colado:** veja o log pelo menu. Erro 401 significa chave inválida; troque pelo menu.
- **O menu Iniciar abre ao soltar o Win:** o RenanTalk já envia uma tecla neutra para evitar isso; se acontecer, avise com o log.
- **A luz não aparece:** ela só aparece enquanto você segura o atalho, no monitor da janela ativa.
