package com.renantalk

/**
 * O lado do celular de um pedido de microfone por vez (o do PC é a `Mesa` de `app/controle.py`). Sem rede, tela nem Android:
 * recebe mensagens, toques e o relógio, e devolve o que enviar e o que mostrar. Uma thread só.
 *
 * Nada aqui abre o microfone antes de [Evento.ABRIR], que só sai com um "sim" dos dois lados ou com um PC antigo,
 * que não conhece pedidos.
 */
class MesaCelular(
    /** tipo, id do pedido, sessão, motivo (só no RECUSAR) */
    private val enviar: (Int, ByteArray, Long, String) -> Unit,
    /** evento, nome do PC */
    private val mostrar: (Evento, String) -> Unit,
    /** milissegundos que só crescem */
    private val relogio: () -> Long,
    private val novoId: () -> ByteArray = { Controle.sortear(16) },
) {
    enum class Fase { LIVRE, PEDINDO, PERGUNTANDO, LIGANDO, LIGADO }

    enum class Evento {
        /** O pedido deste celular saiu: aguardando o PC. */
        ESPERA,
        /** O PC pediu. Vem de novo se o PC insistir e a pergunta ainda não tiver aparecido. */
        PERGUNTA,
        /** Liberado: abrir o microfone na [sessao]. */
        ABRIR,
        /** O PC confirmou que a voz chegou. */
        LIGADO,
        RECUSADO, SEM_CABO, CANCELADO, EXPIROU,
        /** Liberado, mas o PC não confirma a voz: o microfone não fica aberto para ninguém. */
        SEM_PC,
        /** O PC desligou. */
        DESLIGADO,
        /** Este lado cancelou, recusou ou parou: não há o que avisar. */
        ENCERREI,
    }

    var fase = Fase.LIVRE
        private set
    var sessao = 0L
        private set
    var nome = ""
        private set
    private var ident = ByteArray(0)
    private var inicio = 0L
    private var ultimoEnvio = 0L
    private var recebido = false // PEDINDO: o PC viu. PERGUNTANDO: a pergunta está na tela
    private var comSim = false // LIGANDO: o outro lado permitiu (falso = PC antigo, que não conhece pedidos)
    private var aceitando = false // repetir o ACEITAR até a voz chegar
    private var ultimaConfirmacao = 0L
    private val lembrados = ArrayDeque<ByteArray>()

    /** O microfone pode estar aberto nesta fase. */
    val liberada get() = fase == Fase.LIGANDO || fase == Fase.LIGADO
    /** Em quantos ms chamar [passo]; null = nenhum relógio. Ligado, cada confirmação do PC empurra o prazo. */
    val proximoPasso: Long? get() = when {
        fase == Fase.PEDINDO || fase == Fase.PERGUNTANDO || (fase == Fase.LIGANDO && comSim) -> TIQUE_MS
        fase == Fase.LIGADO -> (ultimaConfirmacao + VOLTA_MS - relogio()).coerceAtLeast(0)
        else -> null
    }

    /** Os últimos pedidos conhecidos, do mais velho ao mais novo: guardar em disco e devolver em [lembrar]. */
    val vistos: List<ByteArray> get() = lembrados
    /** Falso = PEDIR repetido: não abre pergunta nem muda para onde vão as respostas. */
    fun novo(id: ByteArray) = lembrados.none { it.contentEquals(id) }
    fun lembrar(ids: List<ByteArray>) = ids.forEach(::visto)

    // ---------- o que a pessoa faz no celular ----------

    /** Ligar pelo celular. Com a pergunta do PC na tela, os dois já disseram sim. */
    fun pedir(sessao: Long) {
        if (fase == Fase.PERGUNTANDO) return permitir(sessao)
        if (fase != Fase.LIVRE) return
        abrir(Fase.PEDINDO, novoId(), "")
        this.sessao = sessao
        mandar(Controle.PEDIR)
        mostrar(Evento.ESPERA, "")
    }

    fun permitir(sessao: Long) {
        if (fase != Fase.PERGUNTANDO) return
        this.sessao = sessao
        aceitando = true
        mandar(Controle.ACEITAR)
        liberar(comSim = true)
    }

    /** Recusa a pergunta, cancela o pedido ou desliga a voz, conforme a fase. */
    fun parar() {
        val tipo = when (fase) {
            Fase.LIVRE -> return
            Fase.PEDINDO -> Controle.CANCELAR
            Fase.PERGUNTANDO -> Controle.RECUSAR
            Fase.LIGANDO, Fase.LIGADO -> Controle.PARAR
        }
        avisarFim(tipo, Evento.ENCERREI)
    }

    /** A pergunta apareceu de fato: só agora o PC pode dizer "Confirme no celular". */
    fun visivel() {
        if (fase != Fase.PERGUNTANDO || recebido) return
        recebido = true
        mandar(Controle.RECEBIDO)
    }

    // ---------- o que chega do PC ----------

    fun receber(m: Controle.Mensagem) {
        val desteId = fase != Fase.LIVRE && m.ident.contentEquals(ident)
        val destaVoz = m.sessao != 0L && m.sessao == sessao
        when (m.tipo) {
            Controle.PEDIR -> pedido(m, desteId)
            Controle.RECEBIDO -> if (desteId && fase == Fase.PEDINDO) recebido = true
            Controle.ACEITAR -> if (desteId && fase == Fase.PEDINDO) liberar(comSim = true)
            // sem o id: o PC perguntou ao ouvir a voz (pedido que se perdeu) e a resposta foi não
            Controle.RECUSAR -> if ((desteId && fase == Fase.PEDINDO) || (liberada && destaVoz))
                fim(if (m.nome == Controle.SEM_CABO) Evento.SEM_CABO else Evento.RECUSADO)
            Controle.CANCELAR -> if (desteId && (fase == Fase.PERGUNTANDO || fase == Fase.LIGANDO)) fim(Evento.CANCELADO)
            Controle.PARAR -> if (destaVoz) fim(Evento.DESLIGADO)
        }
    }

    private fun pedido(m: Controle.Mensagem, desteId: Boolean) {
        when {
            desteId && fase == Fase.PERGUNTANDO ->
                if (recebido) mandar(Controle.RECEBIDO) else mostrar(Evento.PERGUNTA, nome)
            desteId && aceitando -> mandar(Controle.ACEITAR)
            // a voz já está indo (o PC reiniciou e pediu): quem está aqui já permitiu, então responde com a sessão em uso
            liberada -> {
                if (novo(m.ident)) visto(m.ident)
                enviar(Controle.ACEITAR, m.ident, sessao, "")
            }
            !novo(m.ident) -> Unit
            // os dois pediram juntos: vale o deste celular, e o PC aceita sem perguntar
            fase == Fase.PEDINDO -> visto(m.ident)
            else -> {
                abrir(Fase.PERGUNTANDO, m.ident, m.nome)
                mostrar(Evento.PERGUNTA, m.nome)
            }
        }
    }

    /** Chegou uma confirmação do áudio (`RTMA`, até 1 por segundo). */
    fun confirmada() {
        ultimaConfirmacao = relogio()
        if (fase != Fase.LIGANDO) return
        fase = Fase.LIGADO
        aceitando = false
        mostrar(Evento.LIGADO, nome)
    }

    /** Repete o que pode ter se perdido e encerra o que venceu. */
    fun passo() {
        val agora = relogio()
        val espera = agora - inicio
        val desdeEnvio = agora - ultimoEnvio
        when {
            fase == Fase.PEDINDO && !recebido && espera >= PC_ANTIGO_MS -> liberar(comSim = false) // transmite como antes dos pedidos
            fase == Fase.PEDINDO && espera >= VALE_MS -> { mandar(Controle.CANCELAR); fim(Evento.EXPIROU) }
            fase == Fase.PEDINDO && !recebido && desdeEnvio >= REPETE_MS -> mandar(Controle.PEDIR)
            fase == Fase.PERGUNTANDO && espera >= VALE_MS -> { mandar(Controle.RECUSAR); fim(Evento.EXPIROU) }
            fase == Fase.LIGANDO && comSim && espera >= COMECAR_MS -> avisarFim(Controle.PARAR, Evento.SEM_PC)
            fase == Fase.LIGADO && agora - ultimaConfirmacao >= VOLTA_MS -> avisarFim(Controle.PARAR, Evento.SEM_PC)
            aceitando && desdeEnvio >= ACEITA_MS -> mandar(Controle.ACEITAR)
        }
    }

    // ---------- interno ----------

    private fun abrir(nova: Fase, id: ByteArray, deQuem: String) {
        fase = nova
        ident = id
        nome = deQuem
        sessao = 0
        inicio = relogio()
        recebido = false
        aceitando = false
        visto(id)
    }

    private fun visto(id: ByteArray) {
        lembrados.addLast(id)
        if (lembrados.size > VISTOS) lembrados.removeFirst()
    }

    private fun mandar(tipo: Int) {
        ultimoEnvio = relogio()
        enviar(tipo, ident, sessao, "")
    }

    private fun liberar(comSim: Boolean) {
        fase = Fase.LIGANDO
        this.comSim = comSim
        inicio = relogio()
        mostrar(Evento.ABRIR, nome)
    }

    /** O aviso vai 3 vezes: pode se perder no Wi-Fi. */
    private fun avisarFim(tipo: Int, evento: Evento) {
        repeat(3) { mandar(tipo) }
        fim(evento)
    }

    private fun fim(evento: Evento) {
        fase = Fase.LIVRE
        sessao = 0
        aceitando = false
        mostrar(evento, nome)
    }

    companion object {
        const val REPETE_MS = 1000L
        const val ACEITA_MS = 500L
        const val PC_ANTIGO_MS = 3000L
        const val VALE_MS = 30_000L
        /** Do sim até a primeira confirmação. */
        const val COMECAR_MS = 10_000L
        /** Ligado e sem confirmação: o mesmo prazo em que o PC esquece a permissão (`VOLTA_S` de `app/controle.py`). */
        const val VOLTA_MS = 60_000L
        private const val TIQUE_MS = 250L
        private const val VISTOS = 64
    }
}
