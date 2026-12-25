package com.renantalk

import android.graphics.Canvas
import android.os.SystemClock
import android.view.View.MeasureSpec
import android.widget.TextView
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import kotlin.math.abs
import kotlin.math.sin

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = CELULAR)
class IlhaPrintTest {
    private val contexto get() = RuntimeEnvironment.getApplication()

    /** Ilha parada no [modo]; [aberta] = largura da janela da gravação em diante. */
    private fun ilha(modo: IlhaView.Modo, aberta: Boolean, ms: Int = 800, voz: (Int) -> Float = { 0f }) =
        IlhaView(contexto).apply {
            dimensionar(if (aberta) abertaL else pilulaL, janelaA)
            inicio = SystemClock.uptimeMillis() - 7_000
            definir(modo)
            rodar(ms) { audio(voz(it)) }
        }

    private fun print(nome: String, aba: IlhaView) =
        salvarSobreApps("ilha-$nome", aba.janelaA + 80) { it.centralizar(aba, 40f) }

    private fun Canvas.centralizar(aba: IlhaView, y: Float) {
        save()
        translate((LARGURA - aba.width) / 2f, y)
        aba.draw(this)
        restore()
    }

    @Test fun ditar() = print("ditar", ilha(IlhaView.Modo.DITAR, aberta = false))

    @Test fun gravando() = print("gravando", ilha(IlhaView.Modo.GRAVANDO, aberta = true, ms = 2400) {
        abs(sin(it * 0.17f)) * 0.8f + 0.1f
    })

    @Test fun gravandoSilencio() = print("gravando-silencio", ilha(IlhaView.Modo.GRAVANDO, aberta = true))

    @Test fun escrevendo() = print("escrevendo", ilha(IlhaView.Modo.ESCREVENDO, aberta = true))

    @Test fun ok() = print("ok", ilha(IlhaView.Modo.OK, aberta = true, ms = 400))

    @Test fun aviso() = aviso("aviso", "Cancelado.", erro = false)

    @Test fun avisoErro() = aviso("aviso-erro", "Não ouvi voz. Fale mais perto.", erro = true)

    @Test fun avisoReenviar() = aviso("aviso-reenviar", "Sem conexão com a Groq. Toque para reenviar.", erro = true)

    /** A legenda dos avisos é montada dentro do serviço: usa a de verdade, posicionada como lá. */
    private fun aviso(nome: String, texto: String, erro: Boolean) {
        val servico = Robolectric.buildService(BolhaService::class.java).create().get()
        BolhaService::class.java.getDeclaredMethod("montar").apply { isAccessible = true }.invoke(servico)
        val legenda = BolhaService::class.java.getDeclaredField("legenda").apply { isAccessible = true }
            .get(servico) as TextView
        legenda.text = texto
        legenda.setTextColor(if (erro) 0xFFFECACA.toInt() else 0xFFDBEAFE.toInt())
        val dp = contexto.resources.displayMetrics.density
        val maxima = MeasureSpec.makeMeasureSpec(LARGURA - (32 * dp).toInt(), MeasureSpec.AT_MOST)
        legenda.measure(maxima, MeasureSpec.UNSPECIFIED)
        legenda.layout(0, 0, legenda.measuredWidth, legenda.measuredHeight)
        val aba = ilha(IlhaView.Modo.DITAR, aberta = false)
        val abaY = 40 + legenda.height + (8 * dp).toInt() - aba.margem
        salvarSobreApps("ilha-$nome", abaY + aba.janelaA + 40) {
            it.save()
            it.translate((LARGURA - legenda.width) / 2f, 40f)
            legenda.draw(it)
            it.restore()
            it.centralizar(aba, abaY.toFloat())
        }
    }
}
