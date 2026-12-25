package com.renantalk

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PathMeasure
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.Rect
import android.graphics.RectF
import android.os.SystemClock
import android.view.View
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.sqrt

/**
 * A bolha sobre o teclado, no estilo "ilha dinâmica", no visual Console: parada é uma pílula escura
 * com o microfone azul e "Ditar"; gravando, cresce com mola e vira cancelar ✕ + ondas da voz + tempo +
 * enviar ↑, com contorno e halo azuis; escrevendo, encolhe num círculo com um anel girando; no fim
 * mostra ✓ e volta a ser a pílula. As bordas da cápsula seguem uma mola (posição e velocidade), então
 * trocar de estado no meio da animação continua suave: o halo acende e o conteúdo antigo some
 * enquanto o novo entra crescendo. Sombra e halo são assados uma vez em bitmap.
 */
class IlhaView(contexto: Context) : View(contexto) {
    enum class Modo { DITAR, GRAVANDO, ESCREVENDO, OK }

    /** Chamado quando a cápsula voltou ao tamanho da pílula (a janela pode encolher). */
    var aoRecolher: (() -> Unit)? = null
    /** Quando a gravação começou (para o relógio). */
    var inicio = 0L
    /** x da pílula dentro desta view, quando a janela está aberta e a pílula não está no canto. */
    var ancora = 0f

    private val dp = resources.displayMetrics.density
    var modo = Modo.DITAR
        private set
    private var anterior = Modo.DITAR
    /** Quanto o conteúdo anterior estava visível (0..1) e há quanto tempo (s) ele entrou, na troca. */
    private var visAnterior = 1f
    private var tAnterior = 0f
    private var trocouEm = 0L
    @Volatile private var alvo = 0f
    private var nivel = 0f
    private val historico = FloatArray(40)
    private var amostrouEm = 0L
    private var quadroEm = 0L

    // mola das bordas esquerda e direita da cápsula
    private var esq = 0f; private var dir = 0f
    private var vEsq = 0f; private var vDir = 0f
    private var repousou = true
    /** 0 = contorno neutro, 1 = contorno e halo azuis (gravando). */
    private var aceso = 0f

    private val corSuperficie2 = contexto.getColor(R.color.superficie2)
    private val corContorno = contexto.getColor(R.color.contorno)
    private val corTexto = contexto.getColor(R.color.texto)
    private val corAzul = contexto.getColor(R.color.azul)
    private val corSobreAzul = contexto.getColor(R.color.sobre_azul)
    private val corCerto = contexto.getColor(R.color.certo)

    private val icone = contexto.getDrawable(R.drawable.ic_mic)!!.mutate()
    private val corpo = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = contexto.getColor(R.color.superficie) }
    private val rotulo = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = resources.getFont(R.font.geist_semibold); color = corTexto
        textSize = 15 * resources.displayMetrics.scaledDensity
    }
    /** Pílula parada: 15 + microfone 18 + 9 + "Ditar" + 20. */
    private val larguraDitar = 62 * dp + rotulo.measureText(ROTULO)
    private val sombra: Bitmap
    private val halo: Bitmap
    private val pintaSombra = Paint(Paint.FILTER_BITMAP_FLAG)
    private val corte = Rect()
    private val destino = RectF()
    private val arco = RectF()
    private var segundos = -1
    private var tempo = ""
    private val borda = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val relogio = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = resources.getFont(R.font.geist_mono_medium); textSize = 13 * resources.displayMetrics.scaledDensity
        color = corTexto; textAlign = Paint.Align.RIGHT
    }
    private var larguraTempo = relogio.measureText("0:00")
    private val traco = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val cheio = Paint(Paint.ANTI_ALIAS_FLAG)
    private val capsula = Path()
    private val rect = RectF()
    private val interno = RectF()
    private val visto = Path()
    private val vistoParcial = Path()
    private val vistoMedida = PathMeasure()

    val margem = (14 * dp).toInt() // espaço da sombra e do halo em volta da cápsula
    val altura = (44 * dp).toInt()
    /** Largura da janela com a pílula parada. */
    val pilulaL = margem * 2 + larguraDitar.toInt()
    /** Largura da janela com a ilha aberta. */
    val abertaL = margem * 2 + (268 * dp).toInt()
    val janelaA = altura + margem * 2

    init {
        contentDescription = DESCRICAO_DITAR
        icone.setTint(corAzul)
        sombra = assarSombra(10 * dp, 4 * dp, 2 * dp, contexto.getColor(R.color.sombra))
        halo = assarSombra(12 * dp, 0f, 2 * dp, comAlfa(corAzul, 0.5f))
    }

    private fun comAlfa(cor: Int, alfa: Float) = (cor and 0x00FFFFFF) or ((alfa * 255).toInt() shl 24)

    /**
     * Sombra (ou halo) de um círculo da altura da cápsula, [recuo] para dentro, desfocada uma vez só
     * e com o miolo apagado (só fica por fora). Desenhada em 3 fatias: as pontas e o meio esticado,
     * servindo para qualquer largura da cápsula.
     */
    private fun assarSombra(raio: Float, dy: Float, recuo: Float, cor: Int): Bitmap {
        // nos lados sobra 2 margens: o desfoque passa da margem e não pode terminar num corte reto
        // quando a cápsula está no meio da janela (escrevendo, ✓)
        val larg = altura + margem * 4; val alt = janelaA
        val b = Bitmap.createBitmap(larg, alt, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.color = cor or 0xFF000000.toInt()
        p.setShadowLayer(raio, 0f, dy, cor)
        c.drawCircle(larg / 2f, alt / 2f, altura / 2f - recuo, p)
        p.clearShadowLayer(); p.xfermode = PorterDuffXfermode(PorterDuff.Mode.CLEAR)
        c.drawCircle(larg / 2f, alt / 2f, altura / 2f, p)
        return b
    }

    private fun desenharSombra(c: Canvas, b: Bitmap, alfa: Int) {
        if (alfa <= 0) return
        pintaSombra.alpha = alfa
        val larg = b.width; val alt = b.height; val meio = larg / 2
        val folga = ((larg - altura) / 2).toFloat() // sobra horizontal do bitmap em volta da cápsula
        val m = margem.toFloat()
        val cima = rect.top - m; val baixo = rect.bottom + m
        val fimEsq = rect.left - folga + meio
        val iniDir = rect.right + folga - (larg - meio)
        corte.set(0, 0, meio, alt); destino.set(rect.left - folga, cima, fimEsq, baixo)
        c.drawBitmap(b, corte, destino, pintaSombra)
        if (iniDir > fimEsq) {
            corte.set(meio - 1, 0, meio + 1, alt); destino.set(fimEsq, cima, iniDir, baixo)
            c.drawBitmap(b, corte, destino, pintaSombra)
        }
        corte.set(meio, 0, larg, alt); destino.set(iniDir, cima, rect.right + folga, baixo)
        c.drawBitmap(b, corte, destino, pintaSombra)
    }

    fun audio(n: Float) { alvo = n }

    fun definir(novo: Modo) {
        if (novo == modo) return
        val agora = SystemClock.uptimeMillis()
        // o que sai parte de onde estava (opacidade, escala e giro), sem pular para "inteiro"
        tAnterior = (agora - trocouEm) / 1000f
        visAnterior = entrada(tAnterior)
        anterior = modo
        modo = novo
        trocouEm = agora
        if (novo == Modo.GRAVANDO) { nivel = 0f; historico.fill(0f) }
        repousou = false
        contentDescription = when (novo) {
            Modo.DITAR -> DESCRICAO_DITAR
            Modo.GRAVANDO -> "Gravando: toque para enviar, ou no X para cancelar"
            Modo.ESCREVENDO -> "Escrevendo o texto"
            Modo.OK -> "Texto inserido"
        }
        if (novo == Modo.OK) postDelayed({ if (modo == Modo.OK) definir(Modo.DITAR) }, 650)
        postInvalidateOnAnimation()
    }

    /** Move a cápsula junto quando a janela muda de x (dx = x antigo - x novo). */
    fun deslocar(dx: Float) { esq += dx; dir += dx; invalidate() }

    /** Coloca a cápsula direto no alvo, sem animar. */
    fun repousar() {
        calcularAlvo()
        esq = alvoEsq; dir = alvoDir; vEsq = 0f; vDir = 0f; repousou = true
        // fundo e conteúdo também já no estado final (a aba pode voltar depois de trocar de modo escondida)
        aceso = if (modo == Modo.GRAVANDO) 1f else 0f
        trocouEm = minOf(trocouEm, SystemClock.uptimeMillis() - 1000) // troca de 1 s atrás: já terminou
        invalidate()
    }

    /** Toque na área do ✕ (só existe com a ilha aberta). */
    fun tocouCancelar(x: Float) = modo == Modo.GRAVANDO && x < esq + 48.6f * dp

    /** Toque em cima da cápsula (a janela aberta é bem mais larga que o círculo). */
    fun tocouCapsula(x: Float) = x >= esq && x <= dir

    /**
     * O toque começou na cápsula, e não na folga transparente da sombra em volta dela.
     * Sobram 2 dp para cima e para baixo: a cápsula tem 44 dp e o alvo de toque fica com 48.
     */
    fun tocouDentro(x: Float, y: Float): Boolean {
        val sobra = 2 * dp
        return x >= esq - sobra && x <= dir + sobra && y >= margem - sobra && y <= margem + altura + sobra
    }

    // alvo das bordas da cápsula; em campos para não alocar um Pair a cada quadro
    private var alvoEsq = 0f; private var alvoDir = 0f

    private fun calcularAlvo() {
        when (modo) {
            Modo.DITAR -> { alvoEsq = ancora + margem; alvoDir = ancora + pilulaL - margem }
            Modo.GRAVANDO -> { alvoEsq = margem.toFloat(); alvoDir = (width - margem).toFloat() }
            Modo.ESCREVENDO, Modo.OK -> { alvoEsq = width / 2f - altura / 2f; alvoDir = width / 2f + altura / 2f }
        }
    }

    private fun mola(dt: Float) {
        calcularAlvo()
        val l = alvoEsq; val r = alvoDir // cópias locais para o laço
        if (!ValueAnimator.areAnimatorsEnabled()) { esq = l; dir = r; vEsq = 0f; vDir = 0f }
        // rigidez 520, amortecimento 0,72 do crítico: um leve "quique" no fim.
        // Passos de até 4 ms: o movimento sai igual a 60, 90 ou 120 Hz e não treme em quadro lento.
        val k = 520f; val c = 2 * sqrt(k) * 0.72f
        var resta = dt
        while (resta > 0f) {
            val h = minOf(resta, 0.004f)
            vEsq += (k * (l - esq) - c * vEsq) * h; esq += vEsq * h
            vDir += (k * (r - dir) - c * vDir) * h; dir += vDir * h
            resta -= h
        }
        val parado = abs(l - esq) < 0.5f && abs(r - dir) < 0.5f && abs(vEsq) < 8f && abs(vDir) < 8f
        if (parado) { esq = l; dir = r; vEsq = 0f; vDir = 0f }
        if (parado && !repousou) {
            repousou = true
            if (modo == Modo.DITAR) post { if (modo == Modo.DITAR) aoRecolher?.invoke() }
        }
    }

    override fun onDraw(canvas: Canvas) {
        if (width == 0) return
        val agora = SystemClock.uptimeMillis()
        val dt = if (quadroEm == 0L) 0.016f else ((agora - quadroEm) / 1000f).coerceIn(0.001f, 0.033f)
        quadroEm = agora
        if (esq == 0f && dir == 0f) repousar()
        mola(dt)
        // voz sobe rápido e desce devagar, igual em qualquer taxa de quadros
        nivel += (alvo - nivel) * (1 - exp(-(if (alvo > nivel) 40f else 8f) * dt))
        if (modo == Modo.GRAVANDO && agora - amostrouEm >= AMOSTRA_MS) {
            System.arraycopy(historico, 1, historico, 0, historico.size - 1)
            historico[historico.size - 1] = nivel
            amostrouEm = if (agora - amostrouEm > AMOSTRA_MS * 2) agora else amostrouEm + AMOSTRA_MS
        }
        val alvoAceso = if (modo == Modo.GRAVANDO) 1f else 0f
        aceso += (alvoAceso - aceso) * (1 - exp(-18f * dt))
        if (abs(alvoAceso - aceso) < 0.01f || !ValueAnimator.areAnimatorsEnabled()) aceso = alvoAceso
        val t = (agora - trocouEm) / 1000f
        // o antigo some rápido; o novo entra logo depois da cápsula começar a mudar
        val sai = 1f - suave((t / 0.12f).coerceIn(0f, 1f))
        val aparece = entrada(t)

        val topo = margem.toFloat()
        val raio = altura / 2f
        rect.set(esq, topo, maxOf(dir, esq + altura), topo + altura)
        capsula.reset()
        capsula.addRoundRect(rect, raio, raio, Path.Direction.CW)
        desenharSombra(canvas, sombra, 255)
        desenharSombra(canvas, halo, (aceso * 255).toInt())
        canvas.drawPath(capsula, corpo)
        // contorno por dentro: neutro parado; azul gravando, um pouco mais forte com a voz
        val meio = 0.5f * dp
        borda.strokeWidth = 1 * dp
        borda.color = corContorno
        borda.alpha = ((1 - aceso) * 255).toInt()
        interno.set(rect.left + meio, rect.top + meio, rect.right - meio, rect.bottom - meio)
        canvas.drawRoundRect(interno, raio - meio, raio - meio, borda)
        if (aceso > 0f) {
            borda.color = corAzul
            borda.alpha = ((0.5f + nivel * 0.4f).coerceAtMost(0.9f) * aceso * 255).toInt()
            canvas.drawRoundRect(interno, raio - meio, raio - meio, borda)
        }

        canvas.save()
        canvas.clipPath(capsula)
        if (sai > 0f && anterior != modo) {
            desenharConteudo(canvas, anterior, sai * visAnterior, 0.82f + 0.18f * visAnterior, tAnterior + t, agora)
        }
        desenharConteudo(canvas, modo, aparece, 0.82f + 0.18f * aparece, t, agora)
        canvas.restore()
        if (!repousou || modo != Modo.DITAR || aparece < 1f || aceso > 0f) postInvalidateOnAnimation()
    }

    /** Desenha o conteúdo de um modo com opacidade [vis] e escala [escala] em volta do centro da cápsula. */
    private fun desenharConteudo(c: Canvas, m: Modo, vis: Float, escala: Float, t: Float, agora: Long) {
        val alfa = (vis * 255).toInt()
        if (alfa <= 0) return
        if (m == Modo.GRAVANDO) { desenharGravando(c, alfa, agora); return }
        c.save()
        c.scale(escala, escala, rect.centerX(), rect.centerY())
        when (m) {
            Modo.DITAR -> desenharDitar(c, alfa)
            Modo.ESCREVENDO -> desenharAnel(c, vis, t)
            else -> desenharOk(c, alfa, t)
        }
        c.restore()
    }

    private fun desenharDitar(c: Canvas, alfa: Int) {
        // centrado na cápsula: enquanto ela ainda abre ou fecha, o corte pega os dois lados por igual
        val x = rect.centerX() - larguraDitar / 2 + 15 * dp; val cy = rect.centerY()
        icone.alpha = alfa
        icone.setBounds(x.toInt(), (cy - 9 * dp).toInt(), (x + 18 * dp).toInt(), (cy + 9 * dp).toInt())
        icone.draw(c)
        rotulo.alpha = alfa
        c.drawText(ROTULO, x + 27 * dp, cy - (rotulo.ascent() + rotulo.descent()) / 2, rotulo)
    }

    private fun desenharGravando(c: Canvas, alfa: Int, agora: Long) {
        val cy = rect.centerY()
        val r = 17 * dp
        // ✕ cancelar
        val xc = margem + 5 * dp + r
        cheio.color = corSuperficie2; cheio.alpha = alfa
        c.drawCircle(xc, cy, r, cheio)
        traco.color = corTexto; traco.alpha = alfa * 4 / 5; traco.strokeWidth = 1.5f * dp
        val s = 3.75f * dp
        c.drawLine(xc - s, cy - s, xc + s, cy + s, traco); c.drawLine(xc - s, cy + s, xc + s, cy - s, traco)
        // ↑ enviar
        val xe = width - margem - 5 * dp - r
        cheio.color = corAzul; cheio.alpha = alfa
        c.drawCircle(xe, cy, r * (1f + nivel * 0.08f), cheio)
        traco.color = corSobreAzul; traco.alpha = alfa; traco.strokeWidth = 1.8f * dp
        val v4 = 4.4f * dp
        c.drawLine(xe, cy + v4, xe, cy - v4, traco)
        c.drawLine(xe - v4, cy, xe, cy - v4, traco)
        c.drawLine(xe + v4, cy, xe, cy - v4, traco)
        // tempo (o texto só é refeito quando o segundo muda)
        val seg = ((agora - inicio) / 1000).toInt().coerceAtLeast(0)
        if (seg != segundos) {
            segundos = seg; tempo = "%d:%02d".format(seg / 60, seg % 60)
            larguraTempo = relogio.measureText(tempo) // "10:00" é mais largo: as ondas recuam
        }
        val xt = xe - r - 11 * dp
        relogio.alpha = alfa * 4 / 5
        c.drawText(tempo, xt, cy - (relogio.ascent() + relogio.descent()) / 2, relogio)
        // ondas da voz: as mais novas à direita, rolando sem saltos para a esquerda entre amostras
        val ini = xc + r + 11 * dp
        val fim = xt - larguraTempo - 11 * dp
        val passo = 6 * dp
        val n = ((fim - ini) / passo).toInt().coerceIn(0, historico.size)
        val folga = (fim - ini - n * passo + 3 * dp) / 2 // a sobra da divisão fica igual dos dois lados
        val frac = ((agora - amostrouEm).toFloat() / AMOSTRA_MS).coerceIn(0f, 1f)
        cheio.color = corAzul
        for (k in 0 until n) {
            val v = historico[historico.size - n + k]
            val h = maxOf(3 * dp, v * 20 * dp)
            val x = ini + folga + (k - frac) * passo
            // a mais velha some e a mais nova surge aos poucos, sem piscar
            val entra = when (k) { 0 -> 1 - frac; n - 1 -> frac; else -> 1f }
            cheio.alpha = (alfa * entra * (0.35f + 0.65f * k / maxOf(1, n - 1))).toInt()
            c.drawRoundRect(x, cy - h / 2, x + 3 * dp, cy + h / 2, 1.5f * dp, 1.5f * dp, cheio)
        }
    }

    private fun desenharAnel(c: Canvas, vis: Float, t: Float) {
        val alfa = (vis * 255).toInt()
        val cx = rect.centerX(); val cy = rect.centerY(); val r = 9 * dp
        traco.strokeWidth = 2.2f * dp
        traco.color = corTexto; traco.alpha = alfa / 8
        c.drawCircle(cx, cy, r, traco)
        traco.color = corAzul; traco.alpha = alfa
        arco.set(cx - r, cy - r, cx + r, cy + r)
        // uma volta a cada 0,7 s; o arco nasce junto com a entrada
        c.drawArc(arco, (t * 514f) % 360f, 100f * vis, false, traco)
    }

    private fun desenharOk(c: Canvas, alfa: Int, t: Float) {
        val cx = rect.centerX(); val cy = rect.centerY()
        visto.reset()
        visto.moveTo(cx - 7 * dp, cy + 0.5f * dp); visto.lineTo(cx - 2 * dp, cy + 5.5f * dp)
        visto.lineTo(cx + 7 * dp, cy - 4.5f * dp)
        vistoMedida.setPath(visto, false)
        vistoParcial.reset()
        vistoMedida.getSegment(0f, vistoMedida.length * (t / 0.22f).coerceIn(0f, 1f), vistoParcial, true)
        traco.color = corCerto; traco.alpha = alfa; traco.strokeWidth = 2.5f * dp
        c.drawPath(vistoParcial, traco)
    }

    /** Desaceleração cúbica: começa rápido e pousa macio. */
    private fun suave(x: Float) = 1 - (1 - x) * (1 - x) * (1 - x)

    /** Opacidade do conteúdo novo [t] s depois da troca: entra logo depois da cápsula começar a mudar. */
    private fun entrada(t: Float) = suave(((t - 0.06f) / 0.2f).coerceIn(0f, 1f))

    private companion object {
        const val AMOSTRA_MS = 60L
        const val ROTULO = "Ditar"
        const val DESCRICAO_DITAR = "Ditar com o RenanTalk: segure e fale, ou toque para começar"
    }
}
