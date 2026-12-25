# Microfone do PC

## Objetivo
Ligar "Microfone do PC" no RenanTalk do celular e a voz chegar como microfone no Windows.

## Fora do escopo
Webcam, acesso pela internet, cabo USB, driver próprio, Linux, bolha flutuante e atalho no painel do Android. O ditado não muda.

## Desenho
- PC (`app/microfone.py`): recebe UDP na rede local, confere e decifra cada pacote (AES-GCM, chave que só viaja no QR, contador contra repetição) e toca em `CABLE Input` (VB-CABLE). Áudio PCM 16 bits, mono, 48 kHz, blocos de 10 ms. `app/voz.py` tira o ruído de fundo, realça a fala e nivela o volume (alvo -20 dBFS, pico até -1 dBFS); a fila guarda 40 ms e chega a 120 ms quando o Wi-Fi oscila (teto de 160 ms).
- PC (janela de configurações): seção "Microfone do celular" com liga/desliga (desligado por padrão; desligado = nenhuma porta aberta), QR code, estado (sem VB-CABLE, aguardando, recebendo) e link para baixar o VB-CABLE.
- Android: a câmera do celular lê o QR (`renantalk://mic?...`) e abre o app, que guarda o pareamento no Cofre. A tela do app tem o botão ligar/desligar. Um serviço em primeiro plano mantém o envio com a tela apagada, com notificação "Parar".
- Dependências novas no PC: `cryptography` e `segno` (QR). VB-CABLE é instalado à parte, não vai no pacote.

## Cenários de aceite
1. Ligar no PC → QR aparece; desligar → porta fechada.
2. Ler o QR no celular → app abre pareado.
3. Ligar no celular e falar → barra de `CABLE Output` se mexe no Windows.
4. Apagar a tela do celular → o áudio continua.
5. Pacote sem a chave certa ou repetido → descartado.
6. PC sem VB-CABLE → a janela avisa e oferece o link.
7. Ditado no celular com o microfone do PC ligado → avisa "Microfone em uso", sem travar.
8. Ditado no PC (Ctrl + Win) continua igual.

## Dependentes do que será alterado
- `AndroidManifest.xml` (serviço, intent-filter, permissões): ditado pela bolha e atualizador → cenário 7.
- `requirements.txt` (todo PC instalado atualiza sozinho; Linux não instala o que é só Windows) → CI dos dois pacotes.

## Irreversível
Nada de dados. O merge na `main` publica release e os aparelhos se atualizam sozinhos.
