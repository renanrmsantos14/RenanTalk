package com.renantalk

import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.os.Looper
import android.view.View
import android.view.View.MeasureSpec
import com.github.takahirom.roborazzi.captureRoboImage
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import java.time.Duration

/** Tela de celular dos prints: 1080 px a 420 dpi, no tema escuro e no claro. */
const val CELULAR = "w411dp-h891dp-night-420dpi"
const val CELULAR_CLARO = "w411dp-h891dp-notnight-420dpi"
const val LARGURA = 1080

/** Grava `app/build/prints/<nome>.png`; no tema claro, `<nome>-claro.png`. */
fun salvarPrint(nome: String, imagem: Bitmap) {
    val uiMode = RuntimeEnvironment.getApplication().resources.configuration.uiMode
    val claro = uiMode and Configuration.UI_MODE_NIGHT_MASK != Configuration.UI_MODE_NIGHT_YES
    imagem.captureRoboImage("build/prints/$nome${if (claro) "-claro" else ""}.png")
}

/** Dá tamanho a uma View solta (sem janela). */
fun View.dimensionar(largura: Int, altura: Int) {
    val exato = MeasureSpec.EXACTLY
    measure(MeasureSpec.makeMeasureSpec(largura, exato), MeasureSpec.makeMeasureSpec(altura, exato))
    layout(0, 0, largura, altura)
}

/**
 * Avança o relógio [ms] em quadros de 16 ms, desenhando a View em cada um: as animações por onDraw
 * param sempre no mesmo quadro. [antes] roda antes de cada quadro (ex.: nível da voz).
 */
fun View.rodar(ms: Int, antes: (quadro: Int) -> Unit = {}) {
    val tela = Canvas(Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888))
    repeat(ms / 16) {
        antes(it)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
        draw(tela)
    }
}

/**
 * Cena das Views que flutuam sobre outros apps: a mesma coisa sobre fundo escuro (em cima) e claro
 * (embaixo). Os blocos imitam teclas, para a transparência aparecer.
 */
fun salvarSobreApps(nome: String, altura: Int, desenhar: (Canvas) -> Unit) {
    val imagem = Bitmap.createBitmap(LARGURA, altura * 2, Bitmap.Config.ARGB_8888)
    val tela = Canvas(imagem)
    val tinta = Paint(Paint.ANTI_ALIAS_FLAG)
    listOf(0xFF101114.toInt() to 0xFF2B2D31.toInt(), 0xFFF4F5F7.toInt() to 0xFFCBD0D8.toInt())
        .forEachIndexed { i, (fundo, tecla) ->
            tela.save()
            tela.translate(0f, (i * altura).toFloat())
            tela.clipRect(0, 0, LARGURA, altura)
            tela.drawColor(fundo)
            tinta.color = tecla
            var x = 18f
            while (x < LARGURA) {
                tela.drawRoundRect(x, altura - minOf(altura * 0.38f, 320f), x + 88f, altura + 20f, 14f, 14f, tinta)
                x += 106f
            }
            desenhar(tela)
            tela.restore()
        }
    salvarPrint(nome, imagem)
}
