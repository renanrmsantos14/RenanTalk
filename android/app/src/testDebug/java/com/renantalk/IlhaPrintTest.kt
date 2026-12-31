package com.renantalk

import android.graphics.Canvas
import android.graphics.Rect
import android.os.SystemClock
import android.view.View
import android.view.View.MeasureSpec
import android.view.WindowManager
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
open class IlhaPrintTest {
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

    private fun Canvas.centralizar(v: View, y: Float) {
        save()
        translate((LARGURA - v.width) / 2f, y)
        v.draw(this)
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

    @Test fun avisoErro() = aviso("aviso-erro", "Não ouvi sua voz. Toque para reanalisar.", erro = true)

    @Test fun avisoReenviar() = aviso("aviso-reenviar", "Sem conexão com a Groq. Toque para reenviar.", erro = true)

    @Test fun avisoDesfazer() = aviso("aviso-desfazer", "Escondido neste app · Desfazer", erro = false, desfaz = "com.exemplo")

    @Test fun esconderAqui() = alvoEsconder("esconder-aqui", sobre = false)

    @Test fun esconderAquiSobre() = alvoEsconder("esconder-aqui-sobre", sobre = true)

    /** O alvo que aparece ao arrastar a pílula, pintado pelo `pintarAlvo` de verdade (em repouso e com o dedo nele). */
    private fun alvoEsconder(nome: String, sobre: Boolean) {
        val servico = Robolectric.buildService(BolhaService::class.java).create().get()
        fun campo(n: String) = BolhaService::class.java.getDeclaredField(n).apply { isAccessible = true }
        BolhaService::class.java.getDeclaredMethod("montar").apply { isAccessible = true }.invoke(servico)
        BolhaService::class.java.getDeclaredMethod("pintarAlvo", java.lang.Boolean.TYPE)
            .apply { isAccessible = true }.invoke(servico, sobre)
        val alvo = campo("esconderAqui").get(servico) as TextView
        alvo.measure(MeasureSpec.UNSPECIFIED, MeasureSpec.UNSPECIFIED)
        alvo.layout(0, 0, alvo.measuredWidth, alvo.measuredHeight)
        val dp = contexto.resources.displayMetrics.density
        val aba = ilha(IlhaView.Modo.DITAR, aberta = false)
        val abaY = 40 + alvo.height + (40 * dp).toInt() - aba.margem
        salvarSobreApps("ilha-$nome", abaY + aba.janelaA + 40) {
            it.centralizar(alvo, 40f)
            it.centralizar(aba, abaY.toFloat())
        }
    }

    /** A legenda dos avisos é montada e colorida dentro do serviço: usa o `avisar` de verdade. */
    private fun aviso(nome: String, texto: String, erro: Boolean, desfaz: String? = null) {
        val servico = Robolectric.buildService(BolhaService::class.java).create().get()
        fun campo(n: String) = BolhaService::class.java.getDeclaredField(n).apply { isAccessible = true }
        BolhaService::class.java.getDeclaredMethod("montar").apply { isAccessible = true }.invoke(servico)
        campo("wm").set(servico, servico.getSystemService(WindowManager::class.java))
        campo("abaVisivel").set(servico, true) // sem isso o aviso vira toast
        (campo("teclado").get(servico) as Rect).set(0, 1400, LARGURA, 2340)
        BolhaService::class.java.getDeclaredMethod("avisar", String::class.java, java.lang.Boolean.TYPE,
            java.lang.Boolean.TYPE, String::class.java).apply { isAccessible = true }
            .invoke(servico, texto, erro, false, desfaz)
        val legenda = campo("legenda").get(servico) as TextView
        val dp = contexto.resources.displayMetrics.density
        val maxima = MeasureSpec.makeMeasureSpec(LARGURA - (32 * dp).toInt(), MeasureSpec.AT_MOST)
        legenda.measure(maxima, MeasureSpec.UNSPECIFIED)
        legenda.layout(0, 0, legenda.measuredWidth, legenda.measuredHeight)
        val aba = ilha(IlhaView.Modo.DITAR, aberta = false)
        val abaY = 40 + legenda.height + (8 * dp).toInt() - aba.margem
        salvarSobreApps("ilha-$nome", abaY + aba.janelaA + 40) {
            it.centralizar(legenda, 40f)
            it.centralizar(aba, abaY.toFloat())
        }
    }
}

/** Os mesmos prints com o celular no tema claro (`-claro` no nome). */
@Config(qualifiers = CELULAR_CLARO)
class IlhaClaroPrintTest : IlhaPrintTest()
