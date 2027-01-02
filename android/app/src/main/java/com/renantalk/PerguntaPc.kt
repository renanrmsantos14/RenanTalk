package com.renantalk

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.PixelFormat
import android.media.AudioAttributes
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.VibrationEffect
import android.os.Vibrator
import android.view.Gravity
import android.view.ViewTreeObserver
import android.view.WindowManager
import com.renantalk.MesaCelular.Evento

/**
 * A pergunta do PC: cartão por cima de qualquer app; com o celular bloqueado ou durante um ditado, notificação.
 * [servico] é o da acessibilidade, o único que pode pôr a janela por cima dos outros apps.
 */
class PerguntaPc(private val servico: Context, private val ditando: () -> Boolean) {
    private val principal = Handler(Looper.getMainLooper())
    private val janelas = servico.getSystemService(WindowManager::class.java)
    private val avisos = servico.getSystemService(NotificationManager::class.java)
    private var cartao: CartaoPedido? = null
    private var perguntando = false // o cartão na tela é a pergunta, e não o desfecho dela
    private var vista = false // o cartão já foi desenhado
    private var notificada = false
    private val tirarCartao = Runnable { tirar() }
    private val naoAbriu = Runnable { if (Pedidos.perguntando) { tirar(); notificar(Pedidos.nomeDoPc) } }
    /** Apagar a tela bloqueia o celular: o cartão ficaria respondível por cima do bloqueio. */
    private val telaApagou = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            if (!perguntando) return // é só o desfecho, que some sozinho
            tirar()
            notificar(Pedidos.nomeDoPc)
        }
    }
    private val acordado = servico.getSystemService(PowerManager::class.java)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "renantalk:pedido").apply { setReferenceCounted(false) }

    private val conferirAviso = Runnable {
        if (notificada && avisos.activeNotifications.any { it.id == AVISO_ID }) Pedidos.visivel()
    }

    fun mostrar(nome: String) {
        if (perguntando) { // pedido novo do PC com a pergunta ainda na tela: ela serve para ele também
            if (vista) principal.post { Pedidos.visivel() }
            return
        }
        val bloqueado = servico.getSystemService(KeyguardManager::class.java).isKeyguardLocked ||
            !servico.getSystemService(PowerManager::class.java).isInteractive
        if (bloqueado || ditando()) notificar(nome) else abrirCartao(nome)
    }

    /** true se o desfecho apareceu aqui (ou não precisa de aviso). */
    fun acabou(evento: Evento): Boolean {
        principal.removeCallbacks(naoAbriu)
        principal.removeCallbacks(conferirAviso)
        if (notificada) { avisos.cancel(AVISO_ID); notificada = false }
        if (acordado.isHeld) acordado.release()
        val c = cartao?.takeIf { perguntando } ?: return false
        perguntando = false
        val recado = Pedidos.recado(evento)
        when {
            evento == Evento.ABRIR -> c.encolher { tirar(c) }
            recado == null -> c.sair { tirar(c) }
            else -> {
                c.recado(recado.first, recado.second)
                principal.postDelayed(tirarCartao, RECADO_MS)
            }
        }
        return true
    }

    fun fechar() {
        principal.removeCallbacksAndMessages(null)
        if (notificada) avisos.cancel(AVISO_ID)
        if (acordado.isHeld) acordado.release()
        tirar()
    }

    // ---------- cartão ----------

    private fun abrirCartao(nome: String) {
        tirar()
        if (notificada) { avisos.cancel(AVISO_ID); notificada = false }
        val c = CartaoPedido(servico)
        c.pergunta(nome, recusar = { Pedidos.parar() }, permitir = ::permitir)
        val metrica = servico.resources.displayMetrics
        val p = WindowManager.LayoutParams(
            minOf(metrica.widthPixels, servico.px(420)), WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            // sem foco: o teclado e o campo do app de baixo continuam como estavam
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            y = alturaDaBarra()
        }
        // o PC só ouve "a pergunta apareceu" depois do primeiro quadro desenhado
        c.viewTreeObserver.addOnPreDrawListener(object : ViewTreeObserver.OnPreDrawListener {
            override fun onPreDraw(): Boolean {
                c.viewTreeObserver.removeOnPreDrawListener(this)
                c.post { if (cartao === c && c.isShown) { vista = true; Pedidos.visivel() } }
                return true
            }
        })
        if (runCatching { janelas.addView(c, p) }.isFailure) return notificar(nome)
        cartao = c
        servico.registerReceiver(telaApagou, IntentFilter(Intent.ACTION_SCREEN_OFF))
        perguntando = true
        vista = false
        c.entrar()
        vibrar()
    }

    private fun alturaDaBarra(): Int {
        val id = servico.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id == 0) servico.px(24) else servico.resources.getDimensionPixelSize(id)
    }

    /** O microfone só abre com o app na frente: passa pela tela transparente dos atalhos. */
    private fun permitir() {
        runCatching { servico.startActivity(intentPermitir(servico)) }
        // aparelho que não deixa abrir tela por cima dos outros apps (MIUI): a notificação deixa
        principal.postDelayed(naoAbriu, ABRIR_MS)
    }

    private fun tirar(qual: CartaoPedido? = cartao) {
        if (qual == null || qual !== cartao) return
        principal.removeCallbacks(tirarCartao)
        cartao = null
        perguntando = false
        servico.unregisterReceiver(telaApagou)
        runCatching { janelas.removeView(qual) }
    }

    // ---------- notificação ----------

    private fun notificar(nome: String) {
        acordado.acquire(MesaCelular.VALE_MS) // o prazo e o "cancelado" do PC valem com a tela apagada
        avisos.createNotificationChannel(canal())
        avisos.notify(AVISO_ID, notificacao(servico, nome))
        if (!notificada && !ditando()) vibrar() // durante o ditado, a vibração entraria na gravação
        notificada = true
        // notify() só põe na fila: desligadas nas configurações, ela nunca aparece
        principal.removeCallbacks(conferirAviso)
        principal.postDelayed(conferirAviso, 300)
    }

    @Suppress("DEPRECATION") // VibrationAttributes só existe no Android 11+; sem o uso, a tela apagada corta a vibração
    private fun vibrar() {
        servico.getSystemService(Vibrator::class.java)?.vibrate(
            VibrationEffect.createWaveform(longArrayOf(0, 40, 90, 40), -1),
            AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build())
    }

    companion object {
        const val AVISO_ID = 3
        private const val CANAL = "pedido-microfone"
        private const val RECADO_MS = 3000L
        private const val ABRIR_MS = 1500L

        /** Aparece por cima (alta), mas calado: o som entraria no ditado. Quem vibra é o serviço. */
        private fun canal() = NotificationChannel(CANAL, "Pedidos do PC", NotificationManager.IMPORTANCE_HIGH).apply {
            setSound(null, null)
            enableVibration(false)
            setShowBadge(false) // a bolinha no ícone quer dizer "em uso"
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        }

        /** Falso = o pedido do PC não aparece com o celular bloqueado nem durante um ditado. */
        fun avisosLigados(c: Context): Boolean = c.getSystemService(NotificationManager::class.java).run {
            areNotificationsEnabled() && getNotificationChannel(CANAL)?.importance != NotificationManager.IMPORTANCE_NONE
        }

        private fun intentPermitir(c: Context) = Intent(c, AtalhoActivity::class.java)
            .setAction(AtalhoActivity.ACAO_PERMITIR).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

        fun notificacao(c: Context, nome: String): Notification {
            val recusar = PendingIntent.getBroadcast(c, 0, Intent(c, RecusarPedido::class.java), PendingIntent.FLAG_IMMUTABLE)
            val permitir = PendingIntent.getActivity(c, 1, intentPermitir(c), PendingIntent.FLAG_IMMUTABLE)
            val ver = PendingIntent.getActivity(c, 2, Intent(c, PedidoActivity::class.java)
                .setAction(PedidoActivity.ACAO_PERGUNTA).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE)
            return Notification.Builder(c, CANAL)
                .setSmallIcon(R.drawable.ic_mic)
                .setColor(c.getColor(R.color.azul))
                .setContentTitle("Usar este celular como microfone do PC?")
                .setContentText("Pedido do ${nome.ifBlank { "seu PC" }}")
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setOnlyAlertOnce(true)
                .setTimeoutAfter(MesaCelular.VALE_MS)
                .setContentIntent(ver)
                .setDeleteIntent(recusar)
                .addAction(Notification.Action.Builder(null, "Recusar", recusar).build())
                .addAction(Notification.Action.Builder(null, "Permitir", permitir).build())
                .build()
        }
    }
}

/** "Recusar" na notificação: não precisa desbloquear o celular. */
class RecusarPedido : BroadcastReceiver() {
    override fun onReceive(contexto: Context, intent: Intent) { if (Pedidos.perguntando) Pedidos.parar() }
}
