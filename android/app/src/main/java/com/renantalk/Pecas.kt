package com.renantalk

import android.animation.ObjectAnimator
import android.animation.PropertyValuesHolder
import android.animation.StateListAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.graphics.drawable.RippleDrawable
import android.graphics.drawable.StateListDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.accessibility.AccessibilityNodeInfo
import android.view.animation.PathInterpolator
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.Switch
import android.widget.TextView

/* Peças do visual Console (DESIGN.md) usadas pela tela do app. */

fun Context.px(v: Int) = (v * resources.displayMetrics.density).toInt()

private val SAIDA = PathInterpolator(0.23f, 1f, 0.32f, 1f)

fun Context.texto(t: CharSequence, tamanho: Float, cor: Int = R.color.texto, fonte: Int = R.font.geist_regular) =
    TextView(this).apply {
        text = t
        textSize = tamanho
        setTextColor(getColor(cor))
        typeface = resources.getFont(fonte)
    }

fun Context.coluna() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

fun Context.forma(raio: Int, cor: Int? = null, contorno: Int? = null) = GradientDrawable().apply {
    cornerRadius = px(raio).toFloat()
    if (cor != null) setColor(getColor(cor))
    if (contorno != null) setStroke(px(1), getColor(contorno))
}

/** Fundo de tudo que se toca: a ondulação também marca o foco do teclado. */
private fun Context.toque(fundo: Drawable?, raio: Int) = RippleDrawable(
    ColorStateList.valueOf(getColor(R.color.contorno)), fundo, forma(raio, R.color.texto))

/** Fundo de botão: [folga] em cima e embaixo deixa o toque maior que o desenho. */
fun Context.tocavel(cara: Drawable, raio: Int, folga: Int) =
    InsetDrawable(toque(cara, raio), 0, px(folga), 0, px(folga))

/** Aperta para 0,97; a escala de animação do sistema ("remover animações") vale sozinha. */
fun View.apertar() {
    stateListAnimator = StateListAnimator().apply {
        fun escala(valor: Float) = ObjectAnimator.ofPropertyValuesHolder(
            this@apertar,
            PropertyValuesHolder.ofFloat(View.SCALE_X, valor),
            PropertyValuesHolder.ofFloat(View.SCALE_Y, valor),
        ).apply { duration = 130; interpolator = SAIDA }
        addState(intArrayOf(android.R.attr.state_pressed), escala(0.97f))
        addState(intArrayOf(), escala(1f))
    }
}

fun View.surgir() {
    alpha = 0f
    translationY = -context.px(4).toFloat()
    animate().alpha(1f).translationY(0f).setDuration(160).setInterpolator(SAIDA).start()
}

/** Botão é tecla; azul só na ação principal da tela. 48 dp de toque, 40 visíveis. */
fun Context.tecla(rotulo: String, principal: Boolean = false, aoClicar: (View) -> Unit) = Button(this).apply {
    text = rotulo
    isAllCaps = false
    textSize = 14f
    typeface = resources.getFont(R.font.geist_medium)
    setTextColor(getColor(if (principal) R.color.sobre_azul else R.color.texto))
    val cara = if (principal) forma(10, R.color.azul) else forma(10, R.color.superficie2, R.color.contorno)
    background = tocavel(cara, 10, 4)
    minWidth = 0
    minimumWidth = 0
    minHeight = px(48)
    minimumHeight = px(48)
    setPadding(px(16), px(8), px(16), px(8))
    apertar()
    setOnClickListener(aoClicar)
}

fun Context.campo(dica: String) = EditText(this).apply {
    hint = dica
    textSize = 14.5f
    typeface = resources.getFont(R.font.geist_regular)
    setTextColor(getColor(R.color.texto))
    setHintTextColor(getColor(R.color.apagado))
    background = comFoco(10, R.color.fundo, R.color.contorno)
    minHeight = px(48)
    setPadding(px(12), px(10), px(12), px(10))
}

private fun porEstado(estado: Int, com: Drawable, sem: Drawable) = StateListDrawable().apply {
    addState(intArrayOf(estado), com)
    addState(intArrayOf(), sem)
}

fun Context.comFoco(raio: Int, cor: Int, contorno: Int) =
    porEstado(android.R.attr.state_focused, forma(raio, cor, R.color.azul), forma(raio, cor, contorno))

@SuppressLint("UseSwitchCompatOrMaterialCode") // sem AndroidX de UI no app
fun Context.interruptor(descricao: String) = Switch(this).apply {
    contentDescription = descricao
    showText = false
    val ligado = android.R.attr.state_checked
    // folga por contorno transparente: com InsetDrawable o Switch encolhe o trilho junto
    fun bola(cor: Int) = forma(13, cor).apply { setSize(px(26), px(26)); setStroke(px(6), Color.TRANSPARENT) }
    fun trilho(cor: Int, contorno: Int? = null) = forma(13, cor, contorno).apply { setSize(px(44), px(26)) }
    thumbDrawable = porEstado(ligado, bola(R.color.bola_ligada), bola(R.color.apagado))
    trackDrawable = porEstado(ligado, trilho(R.color.azul), trilho(R.color.superficie2, R.color.contorno))
    switchMinWidth = px(44)
    minHeight = px(48)
    minimumWidth = px(48)
    background = null
}

fun Context.filete() = View(this).apply {
    setBackgroundColor(getColor(R.color.linha))
    layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, px(1))
}

/** Linha de 56 dp com nome e, embaixo, o apoio; o que for somado depois fica à direita. */
fun Context.linhaDeTexto(nome: String, apoio: View?) = LinearLayout(this).apply {
    gravity = Gravity.CENTER_VERTICAL
    minimumHeight = px(56)
    setPadding(0, px(8), 0, px(8))
    val textos = coluna()
    textos.addView(texto(nome, 15f, fonte = R.font.geist_semibold))
    apoio?.let(textos::addView)
    addView(textos, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
}

/** Ajuste numa linha de 56 dp; tocar abre a edição ([bloco]) ali embaixo. */
@SuppressLint("ViewConstructor")
class Linha(contexto: Context, nome: String, aoTocar: (Linha) -> Unit) : LinearLayout(contexto) {
    val apoio = contexto.texto("", 12.5f, R.color.apagado).apply { visibility = View.GONE }
    val valor = contexto.texto("", 13.5f, R.color.apagado).apply {
        gravity = Gravity.END
        maxLines = 2
        setPadding(contexto.px(12), 0, 0, 0)
    }
    private val seta = contexto.texto("›", 16f, R.color.apagado).apply {
        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        gravity = Gravity.CENTER
    }
    val cabeca = contexto.linhaDeTexto(nome, apoio).apply {
        background = contexto.toque(null, 8)
        apertar()
        setOnClickListener { aoTocar(this@Linha) }
        accessibilityDelegate = object : View.AccessibilityDelegate() {
            override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                super.onInitializeAccessibilityNodeInfo(host, info)
                info.addAction(if (aberta) AccessibilityNodeInfo.AccessibilityAction.ACTION_COLLAPSE
                    else AccessibilityNodeInfo.AccessibilityAction.ACTION_EXPAND)
            }

            override fun performAccessibilityAction(host: View, acao: Int, args: Bundle?): Boolean {
                if (acao != AccessibilityNodeInfo.ACTION_EXPAND && acao != AccessibilityNodeInfo.ACTION_COLLAPSE) {
                    return super.performAccessibilityAction(host, acao, args)
                }
                return host.performClick()
            }
        }
    }
    val bloco = contexto.coluna().apply {
        background = contexto.forma(14, R.color.superficie, R.color.linha)
        setPadding(contexto.px(14), contexto.px(12), contexto.px(14), contexto.px(12))
        visibility = View.GONE
    }

    var aberta = false
        set(v) {
            if (field == v) return
            field = v
            bloco.visibility = if (v) View.VISIBLE else View.GONE
            if (v) bloco.surgir()
            seta.animate().rotation(if (v) 90f else 0f).setDuration(160).setInterpolator(SAIDA).start()
        }

    init {
        orientation = VERTICAL
        cabeca.addView(valor)
        // caixa quadrada: girada, a seta não encosta no valor
        cabeca.addView(seta, LayoutParams(contexto.px(20), contexto.px(20)).apply { marginStart = contexto.px(4) })
        addView(cabeca)
        addView(bloco, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT)
            .apply { bottomMargin = contexto.px(12) })
        addView(contexto.filete())
    }
}

/** Quebra os filhos em linhas (chips), sem depender de bibliotecas. Só criado por código, nunca por XML. */
@SuppressLint("ViewConstructor")
class Fluxo(contexto: Context, private val espaco: Int, private val entre: Int = espaco) : ViewGroup(contexto) {
    override fun onMeasure(largura: Int, altura: Int) {
        val total = MeasureSpec.getSize(largura)
        val max = MeasureSpec.makeMeasureSpec(total - paddingLeft - paddingRight, MeasureSpec.AT_MOST)
        for (i in 0 until childCount) getChildAt(i).measure(max, MeasureSpec.UNSPECIFIED)
        val usada = dispor(total) { _, _, _ -> }
        setMeasuredDimension(total, usada + paddingTop + paddingBottom)
    }

    override fun onLayout(mudou: Boolean, l: Int, t: Int, r: Int, b: Int) {
        dispor(r - l) { f, x, y ->
            val esquerda = paddingLeft + x
            val topo = paddingTop + y
            f.layout(esquerda, topo, esquerda + f.measuredWidth, topo + f.measuredHeight)
        }
    }

    /** Posiciona os filhos já medidos, quebrando a linha quando não cabem; devolve a altura usada. */
    private inline fun dispor(largura: Int, colocar: (View, Int, Int) -> Unit): Int {
        val max = largura - paddingLeft - paddingRight
        var x = 0; var y = 0; var linha = 0
        for (i in 0 until childCount) {
            val f = getChildAt(i)
            if (x > 0 && x + f.measuredWidth > max) { x = 0; y += linha + entre; linha = 0 }
            colocar(f, x, y)
            x += f.measuredWidth + espaco
            linha = maxOf(linha, f.measuredHeight)
        }
        return y + linha
    }
}
