# Protocolo (celular → PC)

- Pareamento (QR no PC): `renantalk://mic?h=<ipv4>[,<ipv4>...]&p=<porta>&k=<chave>`; chave = 32 bytes aleatórios em base64url sem `=`. Porta padrão 47800/UDP.
- Áudio: PCM s16le, mono, 48000 Hz, 480 amostras (960 bytes) por pacote.
- Pacote celular → PC: `"RTM1"` (4) | sessão u32 BE (4) | seq u32 BE (4) | AES-256-GCM(PCM) + tag 16. AAD = os 12 bytes do cabeçalho. Nonce (12) = sessão | `00 00 00 00` | seq.
- Sessão: segundos Unix no momento de ligar, sempre maior que a anterior usada no aparelho. seq começa em 0 e cresce.
- Confirmação PC → celular, no máximo 1 por segundo enquanto recebe: `"RTMA"` | sessão | seq do último pacote aceito | tag 16 (GCM de texto vazio, AAD = 12 bytes do cabeçalho, nonce = sessão | `00 00 00 01` | seq). Vai para o endereço de origem.
- O PC descarta: tag inválida; sessão menor que a última aceita (persistida); seq não maior que o último da mesma sessão.
- O celular envia para todos os IPs de `h` até chegar a primeira confirmação; depois só para o que respondeu. Sem confirmação por 3 s = "PC não responde".
