package com.renantalk

import android.app.KeyguardManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Intent
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast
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
