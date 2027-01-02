# Protocolo (celular → PC)

- Pareamento (QR no PC): `renantalk://mic?h=<ipv4>[,<ipv4>...]&p=<porta>&k=<chave>`; chave = 32 bytes aleatórios em base64url sem `=`. Porta padrão 47800/UDP.
- Áudio: PCM s16le, mono, 48000 Hz, 480 amostras (960 bytes) por pacote.
- Pacote celular → PC: `"RTM1"` (4) | sessão u32 BE (4) | seq u32 BE (4) | AES-256-GCM(PCM) + tag 16. AAD = os 12 bytes do cabeçalho. Nonce (12) = sessão | `00 00 00 00` | seq.
- Sessão: segundos Unix no momento de ligar, sempre maior que a anterior usada no aparelho. seq começa em 0 e cresce.
- Confirmação PC → celular, no máximo 1 por segundo enquanto recebe: `"RTMA"` | sessão | seq do último pacote aceito | tag 16 (GCM de texto vazio, AAD = 12 bytes do cabeçalho, nonce = sessão | `00 00 00 01` | seq). Vai para o endereço de origem.
- O PC descarta: tag inválida; sessão menor que a última aceita (persistida); seq não maior que o último da mesma sessão.
- O celular envia para todos os IPs de `h` até chegar a primeira confirmação; depois só para o que respondeu. Sem confirmação por 3 s = "PC não responde".

# Controle (pedidos entre PC e celular)

- Pacote: `"RTMC"` (4) | nonce aleatório (12) | AES-256-GCM(mensagem) + tag 16. AAD = `RTMC`. Chave = HMAC-SHA256(chave do QR, `renantalk-controle`).
- Mensagem: tipo u8 | origem u8 (0 PC, 1 celular) | id do pedido (16) | sessão u32 BE | nome UTF-8 (0 a 32 bytes, sem cortar letra ao meio). Cada lado ignora a própria origem.
- Tipos: 1 OI, 2 PEDIR, 3 RECEBIDO, 4 ACEITAR, 5 RECUSAR, 6 CANCELAR, 7 PARAR. `nome` é o do aparelho que envia; no RECUSAR é o motivo (`sem_cabo` = falta o VB-CABLE no PC, ou vazio).
- O PC escuta na porta do QR (47800/UDP), junto com o áudio. O celular escuta na 47801/UDP, no serviço da bolha. Resposta vai sempre para o endereço de onde a mensagem veio.
- OI (id zerado; no campo sessão, a hora Unix do celular em segundos, e o PC ignora OI com hora menor que a do último): sai do socket 47801 do celular ao ligar o serviço, ao acender a tela, ao trocar de rede e ao parear. O PC guarda endereço e porta, e é para lá que manda PEDIR.
- PEDIR: repete a cada 1 s até RECEBIDO. Do celular leva a sessão de áudio que ele vai usar; do PC leva 0. Sem resposta em 30 s, acaba. Id já visto não abre outra pergunta, e a sessão do PEDIR tem de ser maior que qualquer outra já usada, mesmo em pedido recusado ou cancelado: o PC guarda a maior e ignora o resto.
- RECUSAR, CANCELAR e PARAR do PC saem 3 vezes seguidas.
- ACEITAR: do PC, libera a sessão do PEDIR, e só então o celular abre o microfone; repete a cada 1 s até a voz chegar. Do celular leva a sessão nova e repete a cada 500 ms até a primeira confirmação do áudio (`RTMA`).
- CANCELAR (mesmo id): quem pediu desistiu.
- PARAR (com a sessão): desliga a voz nos dois. Vai 3 vezes. O PC manda para a origem do áudio; o celular precisa tratar `RTMC` também no socket do áudio. Áudio de sessão já encerrada recebe PARAR de novo, no máximo 1 por segundo.
- Os dois pediram ao mesmo tempo: vale o PEDIR do celular, aceito sem perguntar (os dois já disseram sim).
- PC antigo não responde RECEBIDO: depois de 3 s o celular transmite como antes. Celular antigo não manda PEDIR: o PC pergunta quando a voz chega e só toca depois do Permitir.
