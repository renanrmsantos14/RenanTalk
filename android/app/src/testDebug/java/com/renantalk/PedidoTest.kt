package com.renantalk

import android.Manifest
import android.app.Activity
import android.app.KeyguardManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.Button
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException
import java.time.Duration

/** Onde a pergunta do PC aparece e o que não pode abrir o microfone. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = CELULAR)
class PedidoTest {
    private val app get() = RuntimeEnvironment.getApplication()
    private val avisos get() = app.getSystemService(NotificationManager::class.java)
    private val servico by lazy { Robolectric.buildService(BolhaService::class.java).create().get() }

    private fun pergunta(ditando: Boolean = false) = PerguntaPc(servico) { ditando }.apply { mostrar("PC") }
    private fun PerguntaPc.cartao() =
        PerguntaPc::class.java.getDeclaredField("cartao").apply { isAccessible = true }.get(this) as CartaoPedido?
    private fun aviso() = avisos.activeNotifications.singleOrNull { it.id == PerguntaPc.AVISO_ID }

    @Test fun desbloqueadoMostraOCartao() {
        val p = pergunta()
        assertNotNull(p.cartao())
        assertNull(aviso())
        p.acabou(MesaCelular.Evento.CANCELADO) // vira recado e some sozinho
        assertNotNull(p.cartao())
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(4))
        assertNull(p.cartao())
    }

    @Test fun bloqueadoViraNotificacaoComAsDuasAcoes() {
        shadowOf(app.getSystemService(KeyguardManager::class.java)).setKeyguardLocked(true)
        val p = pergunta()
        assertNull(p.cartao())
        val n = aviso()!!.notification
        assertEquals(listOf("Recusar", "Permitir"), n.actions.map { it.title.toString() })
        val canal = avisos.getNotificationChannel(n.channelId)
        assertEquals(NotificationManager.IMPORTANCE_HIGH, canal.importance)
        assertNull("o som entraria no ditado", canal.sound)
        assertFalse("bolinha no ícone só em uso", canal.canShowBadge())
        p.acabou(MesaCelular.Evento.EXPIROU)
        assertNull(aviso())
    }

    @Test fun duranteODitadoViraNotificacao() {
        val p = pergunta(ditando = true)
        assertNull(p.cartao())
        assertNotNull(aviso())
        p.fechar()
    }

    @Test fun toqueAssimQueOCartaoApareceNaoConta() {
        var permitiu = 0
        val c = CartaoPedido(servico).apply { pergunta("PC", {}, { permitiu++ }) }
        val botao = c.botoes().single { it.text == "Permitir" }
        botao.performClick()
        assertEquals(0, permitiu)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600))
        botao.performClick()
        assertEquals(1, permitiu)
    }

    @Test fun apagarATelaTrocaOCartaoPelaNotificacao() {
        val p = pergunta()
        app.sendBroadcast(Intent(Intent.ACTION_SCREEN_OFF))
        shadowOf(Looper.getMainLooper()).idle()
        assertNull("respondível por cima do bloqueio", p.cartao())
        assertNotNull(aviso())
        assertFalse("o receiver sai com o cartão", ouveATelaApagar())
        p.fechar()
    }

    @Test fun oReceiverSaiQuandoAPerguntaAcaba() {
        val p = pergunta()
        assertTrue(ouveATelaApagar())
        p.fechar()
        assertFalse(ouveATelaApagar())
    }

    private fun ouveATelaApagar() = shadowOf(app).registeredReceivers.any { it.intentFilter.hasAction(Intent.ACTION_SCREEN_OFF) }

    @Test fun semJanelaViraNotificacao() {
        val real = servico.getSystemService(WindowManager::class.java)
        val recusa = object : WindowManager by real {
            override fun addView(v: View, p: ViewGroup.LayoutParams): Unit = throw WindowManager.BadTokenException("recusada")
        }
        val contexto = object : ContextWrapper(servico) {
            override fun getSystemService(nome: String): Any? =
                if (nome == Context.WINDOW_SERVICE) recusa else super.getSystemService(nome)
        }
        val p = PerguntaPc(contexto) { false }.apply { mostrar("PC") }
        assertNull(p.cartao())
        assertNotNull(aviso())
        p.fechar()
    }

    /** O mesmo PEDIR repetido de outro endereço não desvia a resposta, e o id fica em disco. */
    @Test fun pedidoRepetidoNaoDesviaAResposta() {
        parear()
        Pedidos.escutando(app)
        val par = MicProtocolo.ler(Cofre(app).lerMicrofone())!!
        val local = InetAddress.getLoopbackAddress()
        val canal = Canal(par) { _, _, _ -> }
        val pc = DatagramSocket(0, local).apply { soTimeout = 5000 }
        val outro = DatagramSocket(0, local).apply { soTimeout = 300 }
        val pedido = Controle.Mensagem(Controle.PEDIR, Controle.PC, Controle.sortear(16), 0, "PC")
        try {
            Pedidos.chegou(canal, pedido, pc.localSocketAddress)
            Pedidos.chegou(canal, pedido, outro.localSocketAddress)
            shadowOf(Looper.getMainLooper()).idle()
            assertTrue(Pedidos.perguntando)
            Pedidos.visivel()
            val pacote = DatagramPacket(ByteArray(Controle.PACOTE_MAX), Controle.PACOTE_MAX)
            pc.receive(pacote)
            assertEquals(Controle.RECEBIDO, Controle.abrir(Controle.chave(par.chave), pacote.data, pacote.length)!!.tipo)
            assertThrows(SocketTimeoutException::class.java) { outro.receive(pacote) }

            Pedidos.parar()
            esquecer() // o processo morreu
            Pedidos.escutando(app)
            Pedidos.chegou(canal, pedido, outro.localSocketAddress)
            shadowOf(Looper.getMainLooper()).idle()
            assertFalse("pedido antigo não pergunta de novo", Pedidos.perguntando)
        } finally {
            Pedidos.parar()
            canal.close(); pc.close(); outro.close()
        }
    }

    private fun esquecer() {
        val mesa = Pedidos::class.java.getDeclaredField("mesa").apply { isAccessible = true }.get(Pedidos)
        val lembrados = MesaCelular::class.java.getDeclaredField("lembrados").apply { isAccessible = true }.get(mesa)
        (lembrados as MutableList<*>).clear()
    }

    @Test fun notificacaoNegadaComPcPareadoLevaAPermissao() {
        parear()
        shadowOf(app).grantPermissions(Manifest.permission.RECORD_AUDIO)
        fun permitir(tela: Activity) = tela.window.decorView.botoes().filter { it.text.toString() == "Permitir" }
        val tela = Robolectric.buildActivity(ConfigActivity::class.java).setup()
        assertTrue("com notificação, nada a avisar", permitir(tela.get()).isEmpty())
        shadowOf(avisos).setNotificationsEnabled(false)
        tela.pause().resume()
        permitir(tela.get()).single().performClick()
        val aberta = shadowOf(tela.get()).nextStartedActivity
        assertEquals(Settings.ACTION_APP_NOTIFICATION_SETTINGS, aberta.action)
        assertEquals(app.packageName, aberta.getStringExtra(Settings.EXTRA_APP_PACKAGE))
    }

    private fun parear() {
        ChaveiroFalso.instalar()
        Cofre(app).salvarMicrofone("renantalk://mic?h=10.255.255.1&k=AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8")
    }

    /** O PC só aceita PEDIR com sessão maior que todas as anteriores, mesmo de pedido cancelado e com o relógio atrasado. */
    @Test fun cadaPedidoGuardaUmaSessaoMaior() {
        parear()
        val prefs = app.getSharedPreferences("microfone", 0)
        val usada = System.currentTimeMillis() / 1000 + 100_000
        prefs.edit().putLong("sessao", usada).commit()
        try {
            for (n in 1L..3L) {
                assertTrue(Pedidos.pedir(app))
                assertTrue("ainda sem resposta do PC", Pedidos.aguardando)
                assertEquals(usada + n, prefs.getLong("sessao", 0))
                Pedidos.parar()
            }
        } finally {
            Pedidos.parar()
        }
    }

    @Test fun toqueDuploNoPermitirNaoDizQueAcabou() {
        parear()
        try {
            assertTrue(Pedidos.pedir(app))
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(3500)) // PC antigo: liberado
            assertFalse(Pedidos.aguardando)
            ShadowToast.reset()
            val permitir = Intent(app, AtalhoActivity::class.java).setAction(AtalhoActivity.ACAO_PERMITIR)
            Robolectric.buildActivity(AtalhoActivity::class.java, permitir).create()
            assertNull(ShadowToast.getLatestToast())
            assertTrue(Pedidos.emUso)
        } finally {
            Pedidos.parar()
        }
    }

    @Test fun semLiberacaoOMicrofoneNaoAbre() {
        val s = Robolectric.buildService(MicService::class.java, Intent(app, MicService::class.java)).create().startCommand(0, 1)
        assertTrue(shadowOf(s.get()).isStoppedBySelf)
        assertFalse(MicService.ligado)
        s.destroy()
    }

    /** O canal das versões anteriores foi criado sem falar da bolinha: o padrão já mostra, então o id não muda. */
    @Test fun canalAntigoJaMostraABolinha() =
        assertTrue(NotificationChannel("x", "x", NotificationManager.IMPORTANCE_LOW).canShowBadge())

    private fun View.botoes(): List<Button> = when (this) {
        is Button -> listOf(this)
        is ViewGroup -> (0 until childCount).flatMap { getChildAt(it).botoes() }
        else -> emptyList()
    }
}
