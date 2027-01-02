package com.renantalk

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.widget.Toast
import com.renantalk.MesaCelular.Evento
import com.renantalk.MesaCelular.Fase
import java.net.SocketAddress
import java.util.Base64
import java.util.concurrent.Executors

/**
 * Liga a [MesaCelular] à rede, ao microfone e às telas. Um por processo: o pedido pode começar na tela do app, no atalho
 * do ícone ou no PC (pelo serviço da bolha) e acabar em qualquer um deles. Só a thread principal mexe aqui.
 */
@SuppressLint("StaticFieldLeak") // só o contexto do app
object Pedidos {
    private val principal = Handler(Looper.getMainLooper())
    /** Uma fila só: a rede não pode ser usada na thread principal, e a ordem dos pacotes importa. */
    private val rede = Executors.newSingleThreadExecutor()
    private lateinit var app: Context
    private val mesa = MesaCelular(::enviar, ::mostrar, SystemClock::elapsedRealtime)
    private val tique = Runnable { mexer { passo() } }

    private var par: MicProtocolo.Pareamento? = null // o PC do pedido em curso
    private var canal: Canal? = null // do pedido que saiu daqui: funciona sem a acessibilidade
    private var resposta: Pair<Canal, SocketAddress>? = null // de onde veio o último PEDIR novo do PC

    /** A tela "Aguardando o PC", enquanto está na frente: ela mostra o desfecho, no lugar do aviso solto. */
    var tela: ((Evento) -> Unit)? = null

    val perguntando get() = mesa.fase == Fase.PERGUNTANDO
    val aguardando get() = mesa.fase == Fase.PEDINDO
    /** Pedido ou ligado: o que o interruptor mostra. */
    val emUso get() = aguardando || mesa.liberada
    val nomeDoPc get() = mesa.nome

    private fun iniciar(contexto: Context) {
        app = contexto.applicationContext
        // um PEDIR antigo, repetido na rede, não pode perguntar de novo depois de o processo morrer
        if (mesa.vistos.isEmpty()) mesa.lembrar(prefs.getString(VISTOS, "").orEmpty().split(',').filter { it.isNotEmpty() }
            .mapNotNull { runCatching { Base64.getDecoder().decode(it) }.getOrNull() })
    }

    private val prefs get() = app.getSharedPreferences("microfone", Context.MODE_PRIVATE)

    fun naRede(acao: () -> Unit) { rede.execute { runCatching(acao).onFailure { Log.w("RenanTalk", "pedidos do PC: rede", it) } } }

    /** Chamar com o app na frente e RECORD_AUDIO concedida. Falso se não há PC pareado. */
    fun pedir(contexto: Context): Boolean {
        iniciar(contexto)
        if (mesa.fase == Fase.LIVRE) {
            val novo = MicProtocolo.ler(Cofre(app).lerMicrofone()) ?: return false
            par = novo
            canal?.close()
            canal = Canal(novo, aoReceber = ::chegou)
        }
        mexer { pedir(novaSessao()) }
        return true
    }

    /** O "Permitir" da pergunta. [tela] precisa estar na frente: o Android 14+ só abre o microfone assim. */
    fun permitir(tela: Activity) {
        iniciar(tela)
        if (!perguntando) {
            if (!mesa.liberada) avisar("Esse pedido já acabou.") // liberado: foi só um toque duplo no Permitir
            return
        }
        if (tela.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            parar()
            tela.startActivity(Intent(tela, ConfigActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(ConfigActivity.EXTRA_LIGAR_MICROFONE, true))
            return
        }
        mexer { permitir(novaSessao()) }
    }

    /** Recusa, cancela ou desliga, conforme o momento. */
    fun parar(): Unit = mexer { parar() }

    /** A pergunta está mesmo na tela (ou na lista de notificações). */
    fun visivel(): Unit = mexer { visivel() }

    /** Mensagem do PC, de qualquer socket e thread. */
    fun chegou(de: Canal, m: Controle.Mensagem, endereco: SocketAddress) { principal.post {
        val novo = m.tipo == Controle.PEDIR && mesa.novo(m.ident)
        if (novo) { // repetido, e talvez de outro endereço, não desvia as respostas
            resposta = de to endereco
            if (mesa.fase == Fase.LIVRE) par = de.par
        }
        mexer { receber(m) }
        if (novo) prefs.edit().putString(VISTOS, mesa.vistos.joinToString(",", transform = Base64.getEncoder()::encodeToString)).apply()
    } }

    /** Mensagem que chegou junto com as confirmações do áudio: só PARAR e RECUSAR fazem sentido ali. */
    fun chegouPeloAudio(m: Controle.Mensagem) { principal.post { if (m.tipo != Controle.PEDIR) mexer { receber(m) } } }

    /** Pedidos do PC só chegam pelo serviço da bolha: é ele quem prepara o contexto. */
    fun escutando(contexto: Context) = iniciar(contexto)

    // ---------- MicService ----------

    class Liberado(val par: MicProtocolo.Pareamento, val sessao: Long)

    /** O que o microfone pode transmitir agora; null = ninguém permitiu. */
    fun liberado(): Liberado? = par?.takeIf { mesa.liberada }?.let { Liberado(it, mesa.sessao) }

    fun confirmada(sessao: Long) { if (sessao == mesa.sessao) mexer { confirmada() } }

    /** O serviço acabou (Parar na notificação, falha do microfone): o PC precisa saber. */
    fun servicoParou(sessao: Long) { if (mesa.liberada && sessao == mesa.sessao) parar() }

    // ---------- interno ----------

    private fun mexer(acao: MesaCelular.() -> Unit) {
        mesa.acao()
        principal.removeCallbacks(tique)
        mesa.proximoPasso?.let { principal.postDelayed(tique, it) }
        if (mesa.fase == Fase.LIVRE || mesa.fase == Fase.LIGADO) { canal?.close(); canal = null }
    }

    /** Gravada antes de usar: a sessão nunca pode voltar, mesmo se o app morrer (o nonce do áudio sai dela). */
    private fun novaSessao(): Long {
        val nova = MicProtocolo.novaSessao(System.currentTimeMillis() / 1000, prefs.getLong("sessao", 0))
        check(prefs.edit().putLong("sessao", nova).commit()) { "sessão não salva" }
        return nova
    }

    fun nomeDoCelular(): String =
        Settings.Global.getString(app.contentResolver, Settings.Global.DEVICE_NAME)?.ifBlank { null } ?: Build.MODEL.orEmpty()

    private fun enviar(tipo: Int, ident: ByteArray, sessao: Long, motivo: String) {
        val par = par ?: return
        val m = Controle.Mensagem(tipo, Controle.CELULAR, ident, sessao, if (tipo == Controle.RECUSAR) motivo else nomeDoCelular())
        val meu = canal
        val (dele, endereco) = resposta ?: (null to null)
        naRede {
            when (tipo) {
                Controle.RECEBIDO, Controle.ACEITAR, Controle.RECUSAR ->
                    if (dele != null && endereco != null) dele.enviar(m, listOf(endereco))
                Controle.PEDIR -> meu?.enviar(m)
                else -> Canal.avulso(par, m) // CANCELAR e PARAR: o canal já pode ter fechado
            }
        }
    }

    private fun mostrar(evento: Evento, nome: String) {
        when (evento) {
            Evento.PERGUNTA -> BolhaService.perguntar(nome)
            Evento.ESPERA, Evento.LIGADO -> Unit
            Evento.ABRIR -> {
                BolhaService.acabouPergunta(evento)
                abrirMicrofone()
            }
            else -> {
                MicService.desligar(app)
                val recado = recado(evento)
                if (!BolhaService.acabouPergunta(evento) && tela == null && recado != null) avisar(recado.first)
            }
        }
        tela?.invoke(evento)
        MicService.aoMudar?.invoke()
    }

    private fun abrirMicrofone() {
        BolhaService.terminarDitado() // o ditado em curso segue para o texto; o microfone passa para o PC
        try {
            MicService.ligar(app)
        } catch (e: Exception) { // o app saiu da frente bem na hora
            Log.w("RenanTalk", "microfone do PC não ligou", e)
            avisar("Não consegui ligar o microfone do PC.")
            principal.post { parar() }
        }
    }

    /** Título e apoio do desfecho; null = foi a própria pessoa, não há o que contar. */
    fun recado(evento: Evento): Pair<String, String>? = when (evento) {
        Evento.RECUSADO -> "Pedido recusado no PC" to DESLIGADO
        Evento.SEM_CABO -> "Falta instalar o VB-CABLE no PC" to DESLIGADO
        Evento.CANCELADO -> "Pedido cancelado no PC" to DESLIGADO
        Evento.EXPIROU -> "Pedido sem resposta" to DESLIGADO
        Evento.DESLIGADO -> "Microfone desligado pelo PC" to DESLIGADO
        Evento.SEM_PC -> "Microfone desligado: o PC não responde" to "Confira o Wi-Fi e ligue de novo"
        else -> null
    }

    private fun avisar(texto: String) = Toast.makeText(app, texto, Toast.LENGTH_LONG).show()

    private const val DESLIGADO = "O microfone continua desligado"
    private const val VISTOS = "vistos" // ids dos pedidos do PC, em Base64
}
