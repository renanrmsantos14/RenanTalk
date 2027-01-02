# Spec · Pedido de microfone entre PC e celular

- Projeto: feature avulsa (continua `docs/features/microfone-pc/`)
- Objetivo: ligar o microfone do celular pelo PC ou pelo celular, com o outro lado confirmando e os dois mostrando que está em uso
- Fora do escopo: internet, USB, Linux, trocar o desenho do ícone do Android, "sempre permitir", tornar o celular o microfone padrão do Windows

## Cenários de aceite
| ID | Cenário (ação → resultado) | Estado | Prova |
|---|---|---|---|
| C1 | Ligar "Microfone do PC" no celular → a barra pergunta no PC em até 2 s, sem tirar o foco do campo em uso | em andamento | MesaCelularTest |
| C2 | Permitir no PC → a voz chega ao CABLE Output e a barra encolhe até o ícone, que ganha a bolinha | pendente | — |
| C3 | Botão direito no ícone do PC → "Usar microfone do celular" → o celular pergunta por cima do app aberto | em andamento | PedidoTest e prints/celular-pergunta-* |
| C4 | Permitir no celular → o microfone liga e a voz chega ao PC | em andamento | MesaCelularTest |
| C5 | Celular bloqueado → o pedido do PC vira notificação com Permitir e Recusar; apagar a tela com o cartão aberto também | em andamento | PedidoTest e prints/celular-pergunta-notificacao-* |
| C6 | Recusar, cancelar ou 30 s sem resposta → nada liga, o pedido some nos dois e quem pediu é avisado | em andamento | tests/test_controle.py; MesaCelularTest |
| C7 | Parar em um lado → o outro desliga em até 2 s e as duas marcas somem | em andamento | tests/test_controle.py; MesaCelularTest |
| C8 | Em uso no PC → bolinha no ícone, "Celular ao vivo" na dica e "Parar microfone do celular" no menu | em andamento | tests/test_controle.py |
| C9 | Em uso no celular → notificação fixa com Parar, ícone na barra de status e bolinha no ícone (se a tela inicial mostrar) | em andamento | PedidoTest e prints/celular-em-uso-* |
| C10 | Celular fora do Wi-Fi ou sem acessibilidade → em 5 s o PC diz "Celular não encontrado" | em andamento | tests/test_controle.py |
| C11 | Pacote com chave errada, repetido ou resposta a pedido que não existe → ignorado | em andamento | tests/test_controle.py; ControleTest e MesaCelularTest |
| C12 | Áudio de sessão não permitida (app antigo do celular) → não toca; o PC pergunta antes | em andamento | tests/test_controle.py |
| C13 | Sem VB-CABLE → o PC avisa o que falta e o celular não fica transmitindo | em andamento | tests/test_controle.py; MesaCelularTest e prints/celular-sem-cabo-* |
| C14 | Permitido e o PC não confirma a voz em 10 s, ou ligado e 60 s seguidos sem confirmação → o celular desliga o microfone e avisa; queda curta de Wi-Fi não derruba | em andamento | MesaCelularTest |
| C15 | PC pareado e notificação negada no celular → a tela do app avisa e leva à permissão | em andamento | PedidoTest |

## Protocolo de controle
- Mesmo UDP do áudio no PC (47800); no celular, porta 47801, aberta pelo serviço da bolha.
- `"RTMC"` | nonce aleatório 12 | AES-256-GCM(mensagem) + tag 16. AAD = `RTMC`. Chave própria: HMAC-SHA256(chave do QR, `renantalk-controle`), para nunca dividir nonce com o áudio.
- Mensagem: tipo u8 | origem u8 (0 PC, 1 celular) | id do pedido 16 | sessão u32 BE | nome UTF-8 (até 32 bytes).
- Tipos: 1 OI, 2 PEDIR, 3 RECEBIDO, 4 ACEITAR, 5 RECUSAR, 6 CANCELAR, 7 PARAR.
- PEDIR repete a cada 1 s até RECEBIDO; vale 30 s. Resposta só vale para o id pendente; id já visto não abre outro pedido nem muda o endereço da resposta; o celular guarda os últimos 64 em disco.
- A sessão de áudio liberada é a que veio em PEDIR (celular) ou ACEITAR (celular). PARAR repete 3 vezes.
- OI: o celular manda ao ligar o serviço, ao acender a tela e ao trocar de rede; o PC guarda o endereço.

## Dados e schema
- `microfone_pc` (ajustes.json) passa a significar "aceita pedidos do celular". Quem já pareou (existe `microfone_sessao.txt`) é ligado uma vez na atualização.
- `microfone_celular.json` (PASTA): último endereço e nome do celular.
- Saída de áudio e numpy só abrem depois do Permitir.

## Quem depende do que muda
- Janela de configurações (`microfone_estado.json`, `config/src/main.rs`, `app/ui/index.html`): mantém os campos; "aguardando" continua valendo.
- Atalho "Mic PC" do ícone do Android: passa a pedir, como o interruptor (C1).
- Barra do ditado: o pedido não pode cobrir uma gravação; espera o ditado acabar.
- App antigo do celular com PC novo: C12. PC antigo com app novo do celular: sem RECEBIDO em 3 s, transmite como hoje, sem o prazo de 10 s (o PC pode estar perguntando ao ouvir a voz).

## Irreversível
Nada.

## Barra do PC (`barra/`): o que o ditado manda e ouve
Os pedidos de microfone usam a linha `estado` que já existe (mesmos 9 campos), com três nomes novos; o texto vem pronto do ditado:
- `pergunta`: ícone de microfone, texto, botões "Recusar" (neutro) e "Permitir" (cor da barra). Fica até o próximo pedido.
- `espera`: texto e botão "Cancelar" (neutro). Fica até o próximo pedido.
- `recado`: só o texto, neutro, 4 s.
- Linha nova `vai <x> <y>` (pixels da tela, centro do ícone na bandeja): a barra visível encolhe e anda até o ponto em ~420 ms, depois some. Sem animação no Windows: some.
- Clique escreve na saída `permitir`, `recusar` ou `cancelar`, uma vez por pergunta.
