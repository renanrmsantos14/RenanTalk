package com.renantalk

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.view.Gravity
import android.view.View
import android.view.animation.PathInterpolator
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout

/**
 * O pedido de microfone no alto da tela: pergunta, espera ou desfecho. É o mesmo por cima dos outros apps ([PerguntaPc]) e
 * na tela do pedido ([PedidoActivity]), com a fonte e as cores da ilha. A folga em volta do cartão é da sombra.
 */
@SuppressLint("ViewConstructor")
class CartaoPedido(contexto: Context) : FrameLayout(contexto) {
    private val cartao = contexto.coluna().apply {
        background = contexto.forma(22, R.color.superficie, R.color.contorno)
        elevation = contexto.px(8).toFloat()
        setPadding(contexto.px(18), contexto.px(16), contexto.px(18), contexto.px(14))
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        if (Build.VERSION.SDK_INT >= 28) accessibilityPaneTitle = "Pedido de microfone"
    }

    init {
        clipChildren = false
        clipToPadding = false
        setPadding(contexto.px(8), contexto.px(6), contexto.px(8), contexto.px(18))
        addView(cartao, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT, Gravity.TOP))
    }

    fun pergunta(nome: String, recusar: () -> Unit, permitir: () -> Unit) {
        // o cartão aparece sem aviso: um toque que já ia para o app de baixo não pode valer como resposta
        val valeEm = SystemClock.uptimeMillis() + IGNORAR_MS
        fun aposAparecer(acao: () -> Unit): () -> Unit = { if (SystemClock.uptimeMillis() >= valeEm) acao() }
        conteudo("Usar este celular como microfone do PC?", "Pedido do ${nome.ifBlank { "seu PC" }}",
            botao("Recusar", false, aposAparecer(recusar)), botao("Permitir", true, aposAparecer(permitir)))
    }

    fun espera(cancelar: () -> Unit) =
        conteudo("Aguardando o PC", "Confirme no computador", botao("Cancelar", false, cancelar))

    fun recado(titulo: String, apoio: String) = conteudo(titulo, apoio)

    private fun conteudo(titulo: String, apoio: String, vararg botoes: Button) {
        cartao.removeAllViews()
        cartao.addView(context.texto(titulo, 16f, fonte = R.font.manrope_semibold))
        cartao.addView(context.texto(apoio, 13.5f, R.color.apagado, R.font.manrope_medium)
            .apply { setPadding(0, context.px(3), 0, 0) })
        if (botoes.isEmpty()) return
        val linha = LinearLayout(context)
        botoes.forEachIndexed { i, b ->
            linha.addView(b, LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
                .apply { if (i > 0) marginStart = context.px(8) })
        }
        cartao.addView(linha, LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT)
            .apply { topMargin = context.px(14) })
    }

    private fun botao(rotulo: String, principal: Boolean, aoTocar: () -> Unit) = context.tecla(rotulo, principal) { aoTocar() }.apply {
        typeface = resources.getFont(R.font.manrope_semibold)
        background = context.tocavel(context.forma(24, if (principal) R.color.azul else R.color.superficie2), 24, 0)
        filterTouchesWhenObscured = true // outro app desenhando por cima não pode enganar o toque
    }

    fun entrar() {
        cartao.alpha = 0f
        cartao.translationY = -context.px(10).toFloat()
        cartao.animate().alpha(1f).translationY(0f).setDuration(200).setInterpolator(SUAVE).start()
    }

    fun sair(depois: () -> Unit) {
        cartao.animate().alpha(0f).translationY(-context.px(6).toFloat()).setDuration(140).setInterpolator(SUAVE)
            .withEndAction(depois).start()
    }

    /** Aceito: o cartão encolhe na direção do ícone do microfone na barra de status. */
    fun encolher(depois: () -> Unit) {
        cartao.animate().cancel()
        cartao.alpha = 1f
        cartao.translationY = 0f
        cartao.pivotX = cartao.width - context.px(28).toFloat()
        cartao.pivotY = 0f
        ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 420
            interpolator = null // linear: a escala usa a curva dela, e o esmaecer só o fim
            addUpdateListener {
                val t = it.animatedFraction
                val escala = 1f - 0.94f * IDA.getInterpolation(t)
                cartao.scaleX = escala
                cartao.scaleY = escala
                cartao.alpha = ((1f - t) / 0.3f).coerceAtMost(1f)
            }
            addListener(object : AnimatorListenerAdapter() {
                override fun onAnimationEnd(a: Animator) = depois()
            })
        }.start()
    }

    private companion object {
        const val IGNORAR_MS = 500L
        val SUAVE = PathInterpolator(0.23f, 1f, 0.32f, 1f)
        val IDA = PathInterpolator(0.5f, 0f, 0.2f, 1f)
    }
}
