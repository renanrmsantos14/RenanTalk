package com.renantalk

import android.app.Notification
import android.view.View
import android.view.View.MeasureSpec
import android.widget.FrameLayout
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** O pedido de microfone: cartão, espera, desfecho e a notificação de quando está em uso. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = CELULAR)
open class PedidoPrintTest {
    private val app get() = RuntimeEnvironment.getApplication().apply { setTheme(R.style.Tema) }

    private fun print(nome: String, v: View) {
        v.measure(MeasureSpec.makeMeasureSpec(LARGURA, MeasureSpec.EXACTLY), MeasureSpec.UNSPECIFIED)
        v.layout(0, 0, LARGURA, v.measuredHeight)
        salvarSobreApps("pedido-$nome", v.height + 120) { it.translate(0f, 40f); v.draw(it) }
    }

    private fun cartao(nome: String, montar: CartaoPedido.() -> Unit) = print(nome, CartaoPedido(app).apply(montar))

    @Test fun pergunta() = cartao("pergunta") { pergunta("PC-DO-ESCRITORIO", {}, {}) }

    @Test fun perguntaNomeLongoLetraGrande() {
        RuntimeEnvironment.setFontScale(1.6f)
        try {
            cartao("pergunta-letra-grande") { pergunta("COMPUTADOR-DA-SALA-DE-REUNIAO-01", {}, {}) }
        } finally {
            RuntimeEnvironment.setFontScale(1f)
        }
    }

    @Test fun espera() = cartao("espera") { espera {} }

    @Test fun recusado() = cartao("recusado") { Pedidos.recado(MesaCelular.Evento.RECUSADO)!!.let { recado(it.first, it.second) } }

    @Test fun semCabo() = cartao("sem-cabo") { Pedidos.recado(MesaCelular.Evento.SEM_CABO)!!.let { recado(it.first, it.second) } }

    @Test fun emUso() = notificacao("em-uso", MicService.notificacao(app))

    @Test fun perguntaNotificacao() = notificacao("pergunta-notificacao", PerguntaPc.notificacao(app, "PC-DO-ESCRITORIO"))

    /** A notificação aberta, montada pelo próprio Android; o fundo e as bordas quem dá é a gaveta do sistema. */
    private fun notificacao(nome: String, n: Notification) {
        val caixa = FrameLayout(app).apply { background = app.forma(22, R.color.superficie) }
        @Suppress("DEPRECATION")
        caixa.addView(Notification.Builder.recoverBuilder(app, n).createBigContentView().apply(app, caixa))
        print(nome, caixa)
    }
}

/** Os mesmos prints com o celular no tema claro (`-claro` no nome). */
@Config(qualifiers = CELULAR_CLARO)
class PedidoClaroPrintTest : PedidoPrintTest()
