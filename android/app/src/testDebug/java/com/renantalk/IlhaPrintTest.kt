package com.renantalk

import android.animation.ValueAnimator
import android.app.Activity
import android.graphics.Canvas
import android.graphics.Rect
import android.os.SystemClock
import android.view.View
import android.view.View.MeasureSpec
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.TextView
import org.junit.Assert.assertEquals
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
        fala(it)
    })

    /** Voz normal: sílabas em volta de 0,7, com uma pausa a cada segundo e pouco. */
    private fun fala(quadro: Int) =
        if (quadro % 80 > 66) 0.1f else abs(sin(quadro * 0.17f) * sin(quadro * 0.061f)) * 0.55f + 0.25f

    @Test fun gravandoSilencio() = print("gravando-silencio", ilha(IlhaView.Modo.GRAVANDO, aberta = true))

    @Test fun gravandoSemVoz() = print("gravando-sem-voz", ilha(IlhaView.Modo.GRAVANDO, aberta = true).apply {
        semVoz = true
        rodar(32)
    })

    @Test fun gravandoDezMinutos() = print("gravando-10min", ilha(IlhaView.Modo.GRAVANDO, aberta = true).apply {
        inicio = SystemClock.uptimeMillis() - 605_000
        rodar(2400) { audio(fala(it)) }
    })

    /** Grava [ms] de fala, envia e para [depois] ms adiante. */
    private fun enviada(ms: Int, depois: Int) = gravada(ms).apply {
        definir(IlhaView.Modo.ESCREVENDO)
        rodar(depois)
    }

    private fun gravada(ms: Int) = ilha(IlhaView.Modo.GRAVANDO, aberta = true, ms = 16).apply {
        inicio = SystemClock.uptimeMillis()
        rodar(ms) { audio(fala(it)) }
    }

    @Test fun escrevendo() = print("escrevendo", enviada(6000, 700))

    @Test fun escrevendoGravacaoCurta() = print("escrevendo-curta", enviada(600, 700))

    /** Áudio reenviado: não há barras na memória. */
    @Test fun escrevendoReenvio() = print("escrevendo-reenvio", ilha(IlhaView.Modo.ESCREVENDO, aberta = true, ms = 700))

    @Test fun virandoOk() = print("virando-ok", enviada(6000, 1300).apply { definir(IlhaView.Modo.OK); rodar(260) })

    @Test fun ok() = print("ok", enviada(6000, 1300).apply { definir(IlhaView.Modo.OK); rodar(900) })

    /** 0 = "Remover animações" ligado no celular. O método existe no Android, mas fora da API pública. */
    private fun escalaDasAnimacoes(escala: Float) {
        ValueAnimator::class.java.getMethod("setDurationScale", Float::class.javaPrimitiveType).invoke(null, escala)
    }

    @Test fun semAnimacoes() {
        escalaDasAnimacoes(0f)
        try {
            print("sem-animacoes-escrevendo", enviada(3000, 64))
            print("sem-animacoes-ok", enviada(3000, 64).apply { definir(IlhaView.Modo.OK); rodar(32) })
        } finally {
            escalaDasAnimacoes(1f)
        }
    }

    /** O ditado inteiro em quadros de 32 ms (`build/prints/movimento/`), para montar o vídeo com o ffmpeg. */
    @Test fun movimento() {
        val aba = ilha(IlhaView.Modo.DITAR, aberta = true, ms = 320)
        aba.ancora = (aba.abertaL - aba.pilulaL) / 2f
        aba.repousar()
        // presa a uma janela: solta, a view guarda o postDelayed que fecha o ✓ e nunca o roda
        Robolectric.buildActivity(Activity::class.java).setup().get()
            .addContentView(aba, ViewGroup.LayoutParams(aba.width, aba.height))
        var n = 0
        fun filmar(ms: Int, antes: () -> Unit = {}) = repeat(ms / 32) {
            aba.rodar(32) { antes() }
            salvarQuadro("movimento", n++, aba)
        }
        filmar(400)
        aba.inicio = SystemClock.uptimeMillis()
        aba.definir(IlhaView.Modo.GRAVANDO)
        var q = 0
        filmar(4200) { aba.audio(fala(q++)) }
        aba.definir(IlhaView.Modo.ESCREVENDO)
        filmar(2700)
        aba.definir(IlhaView.Modo.OK)
        filmar(2200)
        assertEquals("o ✓ volta sozinho para a pílula", IlhaView.Modo.DITAR, aba.modo)
    }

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
