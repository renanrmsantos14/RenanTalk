package com.renantalk

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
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
 * com o microfone azul e "Ditar"; gravando, cresce com mola e vira cancelar ✕ + barras da voz + tempo +
 * enviar ↑, com contorno e halo azuis; escrevendo, a gravação inteira se acende da esquerda para a direita;
 * no fim as barras se juntam no selo do ✓ e ela volta a ser a pílula. As contas das barras ficam em [Barras].
 * As bordas da cápsula seguem uma mola (posição e velocidade), então trocar de estado no meio da animação
 * continua suave: o halo acende e o conteúdo antigo some enquanto o novo entra. Sombra e halo são assados uma vez em bitmap.
 */
class IlhaView(contexto: Context) : View(contexto) {
    enum class Modo { DITAR, GRAVANDO, ESCREVENDO, OK }

    /** Chamado quando a cápsula voltou ao tamanho da pílula (a janela pode encolher). */
    var aoRecolher: (() -> Unit)? = null
    /** Quando a gravação começou (para o relógio). Mudar o início joga fora as barras da gravação anterior. */
    var inicio = 0L
        set(valor) { field = valor; esquecerGravacao() }
    /** Gravando há um tempo e só chega ruído: mostra "Não ouço sua voz" no lugar das barras. */
    var semVoz = false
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
    /** No ✓ são as mesmas barras do envio: elas saem de onde estão, sem troca cruzada. */
    private val mesmasBarras get() = anterior == Modo.ESCREVENDO && modo == Modo.OK
    private val fecharOk = Runnable { if (modo == Modo.OK) definir(Modo.DITAR) }
    @Volatile private var alvo = 0f
    private var nivel = 0f
    private val gravacao = Barras.Gravacao()
    private val relogio = Barras.Relogio()
    private val pincel = PincelDaTela()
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
    private val corPorVir = contexto.getColor(R.color.por_vir)

    private val escalaTexto = resources.displayMetrics.scaledDensity
    private val icone = contexto.getDrawable(R.drawable.ic_mic)!!.mutate()
    private val corpo = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = contexto.getColor(R.color.superficie) }
    private val rotulo = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = resources.getFont(R.font.geist_semibold); color = corTexto
        textSize = 15 * escalaTexto
    }
    /** Pílula parada: 15 + microfone 18 + 9 + "Ditar" + 20. */
    private val larguraDitar = 62 * dp + rotulo.measureText(ROTULO)
    private val sombra: Bitmap
    private val halo: Bitmap
    private val pintaSombra = Paint(Paint.FILTER_BITMAP_FLAG)
    private val corte = Rect()
    private val destino = RectF()
    private val borda = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = resources.getFont(R.font.manrope_semibold); textSize = 14 * escalaTexto
        color = corTexto; textAlign = Paint.Align.CENTER; fontFeatureSettings = "tnum"
    }
    private val umDigito = CharArray(1)
    private val casaDigito = tinta.measureText("0")
    private val casaPontos = tinta.measureText(":")
    private val aviso = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = resources.getFont(R.font.manrope_medium)
        color = contexto.getColor(R.color.aviso); textAlign = Paint.Align.CENTER
    }
    private val colado = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = resources.getFont(R.font.manrope_medium); textSize = 14 * escalaTexto; color = corTexto
    }
    private val larguraColado = colado.measureText(COLADO)
    private val traco = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }
    private val cheio = Paint(Paint.ANTI_ALIAS_FLAG)
    private val risco = Paint(Paint.ANTI_ALIAS_FLAG).apply { // o ✓ dentro do selo
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeWidth = Barras.CERTO_TRACO * dp
        color = contexto.getColor(R.color.superficie)
    }
    private val capsula = Path()
    private val rect = RectF()
    private val interno = RectF()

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
        // quando a cápsula está no meio da janela (✓)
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

    /** Volume da voz agora, de [Barras.nivel]. Vem da thread do gravador. */
    fun audio(n: Float) { alvo = n; gravacao.ouvir(n) }

    /** Joga fora as barras e o tempo da gravação que está na memória. */
    fun esquecerGravacao() { gravacao.limpar(); relogio.limpar() }

    fun definir(novo: Modo) {
        if (novo == modo) return
        val agora = SystemClock.uptimeMillis()
        // o que sai parte de onde estava (opacidade, escala e giro), sem pular para "inteiro"
        tAnterior = (agora - trocouEm) / 1000f
        visAnterior = if (mesmasBarras) 1f else entrada(tAnterior)
        anterior = modo
        modo = novo
        trocouEm = agora
        if (novo == Modo.GRAVANDO) { nivel = 0f; semVoz = false }
        repousou = false
        contentDescription = when (novo) {
            Modo.DITAR -> DESCRICAO_DITAR
            Modo.GRAVANDO -> "Gravando: toque para enviar, ou no X para cancelar"
            Modo.ESCREVENDO -> "Escrevendo o texto"
            Modo.OK -> "Texto inserido"
        }
        removeCallbacks(fecharOk) // o ✓ do ditado anterior não fecha este antes da hora
        if (novo == Modo.OK) postDelayed(fecharOk, OK_MS)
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

    /** Toque em cima da cápsula (a janela aberta é mais larga que ela). */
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
            Modo.ESCREVENDO -> centrar(ESCREVENDO_L * dp)
            Modo.OK -> centrar(maxOf(OK_L * dp, SELO_TEXTO * dp + larguraColado + 52 * dp))
        }
    }

    private fun centrar(largura: Float) {
        val metade = minOf(largura, (width - 2 * margem).toFloat()) / 2
        alvoEsq = width / 2f - metade; alvoDir = width / 2f + metade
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
        if (modo == Modo.GRAVANDO) gravacao.avancar((agora - inicio) / 1000f)
        val alvoAceso = if (modo == Modo.GRAVANDO) 1f else 0f
        aceso += (alvoAceso - aceso) * (1 - exp(-18f * dt))
        if (abs(alvoAceso - aceso) < 0.01f || !ValueAnimator.areAnimatorsEnabled()) aceso = alvoAceso
        val t = (agora - trocouEm) / 1000f
        // o antigo some rápido; o novo entra logo depois da cápsula começar a mudar
        val semAnimacao = !ValueAnimator.areAnimatorsEnabled()
        val sai = if (semAnimacao) 0f else 1f - suave((t / 0.12f).coerceIn(0f, 1f))
        val aparece = if (mesmasBarras || semAnimacao) 1f else entrada(t)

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
        if (sai > 0f && anterior != modo && !mesmasBarras) {
            desenharConteudo(canvas, anterior, sai * visAnterior, 0.82f + 0.18f * visAnterior, tAnterior + t, agora)
        }
        desenharConteudo(canvas, modo, aparece, 0.82f + 0.18f * aparece, t, agora)
        canvas.restore()
        if (!repousou || modo != Modo.DITAR || aparece < 1f || aceso > 0f) postInvalidateOnAnimation()
    }

    /** Desenha o conteúdo de um modo com opacidade [vis]; "Ditar" também cresce, na escala [escala]. */
    private fun desenharConteudo(c: Canvas, m: Modo, vis: Float, escala: Float, t: Float, agora: Long) {
        val alfa = (vis * 255).toInt()
        if (alfa <= 0) return
        when (m) {
            Modo.DITAR -> {
                c.save()
                c.scale(escala, escala, rect.centerX(), rect.centerY())
                desenharDitar(c, alfa)
                c.restore()
            }
            Modo.GRAVANDO -> desenharGravando(c, alfa, agora)
            Modo.ESCREVENDO -> desenharEscrevendo(c, alfa, t)
            Modo.OK -> desenharOk(c, alfa, t)
        }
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
        // tempo: cada dígito na sua casa, o novo sobe para o lugar e o antigo sai por cima
        relogio.acertar(((agora - inicio) / 1000).toInt().coerceAtLeast(0), agora)
        val troca = if (ValueAnimator.areAnimatorsEnabled()) relogio.troca(agora) else 1f
        var x = xe - r - 11 * dp
        for (i in relogio.novo.indices.reversed()) {
            val casa = if (relogio.novo[i] == ':') casaPontos else casaDigito
            x -= casa
            val sai = relogio.saindo(i)
            val p = if (sai == null) 1f else troca
            desenharDigito(c, relogio.novo[i], x + casa / 2, cy + (1 - p) * 13 * dp, alfa * p)
            if (sai != null) desenharDigito(c, sai, x + casa / 2, cy - p * 13 * dp, alfa * (1 - p))
        }
        // entre o ✕ e o tempo: as barras da voz, ou o aviso de que só chega ruído
        val ini = xc + r + 11 * dp; val fim = x - 11 * dp
        pincel.preparar(c, cy, alfa)
        if (!semVoz) { gravacao.correndo(ini / dp, fim / dp, corAzul, pincel); return }
        aviso.textSize = 13 * escalaTexto
        aviso.textSize *= minOf(1f, (fim - ini) / aviso.measureText(SEM_VOZ)) // letra grande do sistema: cabe inteiro
        aviso.alpha = alfa
        c.drawText(SEM_VOZ, (ini + fim) / 2, cy - 4 * dp - (aviso.ascent() + aviso.descent()) / 2, aviso)
        cheio.color = corPorVir; cheio.alpha = alfa
        for (i in 0 until ((fim - ini) / (Barras.PASSO * dp)).toInt()) {
            c.drawCircle(fim - (Barras.BARRA / 2 + i * Barras.PASSO) * dp, cy + 12 * dp, 1.25f * dp, cheio)
        }
    }

    private fun desenharDigito(c: Canvas, digito: Char, x: Float, cy: Float, alfa: Float) {
        tinta.alpha = alfa.toInt()
        umDigito[0] = digito
        c.drawText(umDigito, 0, 1, x, cy - (tinta.ascent() + tinta.descent()) / 2, tinta)
    }

    private fun desenharEscrevendo(c: Canvas, alfa: Int, t: Float) {
        pincel.preparar(c, rect.centerY(), alfa)
        gravacao.escrevendo(t, rect.centerX() / dp, corPorVir, corAzul, !ValueAnimator.areAnimatorsEnabled(), pincel)
    }

    /** As barras se juntam no selo do ✓, que abre espaço para "Colado"; os dois centrados na cápsula. */
    private fun desenharOk(c: Canvas, alfa: Int, t: Float) {
        val parado = !ValueAnimator.areAnimatorsEnabled()
        val cx = rect.centerX(); val cy = rect.centerY()
        pincel.preparar(c, cy, alfa)
        gravacao.juntando(t, cx / dp, corAzul, parado, pincel)
        val abre = Barras.abreDoSelo(t, parado)
        val ini = cx - (SELO_TEXTO * dp + larguraColado) / 2
        val meio = cx + (ini + Barras.SELO * dp - cx) * abre
        if (abre > 0) {
            c.save()
            c.clipRect(meio + (Barras.SELO + 1) * dp, rect.top, rect.right, rect.bottom) // sai de trás do selo
            colado.alpha = (alfa * abre).toInt()
            c.drawText(COLADO, ini + SELO_TEXTO * dp * abre, cy - (colado.ascent() + colado.descent()) / 2, colado)
            c.restore()
        }
        val raio = Barras.raioDoSelo(t, parado)
        if (raio <= 0) return
        cheio.color = corCerto; cheio.alpha = alfa
        c.drawCircle(meio, cy, raio * dp, cheio)
        risco.alpha = alfa
        Barras.riscarCerto(t, parado) { x0, y0, x1, y1 -> c.drawLine(meio + x0 * dp, cy + y0 * dp, meio + x1 * dp, cy + y1 * dp, risco) }
    }

    /** Desenha as contas de [Barras] (em dp) na tela. */
    private inner class PincelDaTela : Barras.Pincel {
        private lateinit var tela: Canvas
        private var cy = 0f
        private var alfa = 255

        fun preparar(c: Canvas, meio: Float, opacidade: Int) { tela = c; cy = meio; alfa = opacidade }

        override fun barra(x: Float, y: Float, largo: Float, altura: Float, cor: Int) {
            cheio.color = cor; cheio.alpha = alfa
            val l = largo / 2 * dp; val a = altura / 2 * dp
            tela.drawRoundRect(x * dp - l, cy + y * dp - a, x * dp + l, cy + y * dp + a, l, l, cheio)
        }
    }

    /** Desaceleração cúbica: começa rápido e pousa macio. */
    private fun suave(x: Float) = 1 - (1 - x) * (1 - x) * (1 - x)

    /** Opacidade do conteúdo novo [t] s depois da troca: entra logo depois da cápsula começar a mudar. */
    private fun entrada(t: Float) = suave(((t - 0.06f) / 0.2f).coerceIn(0f, 1f))

    private companion object {
        const val OK_MS = 1300L // 0,5 s para o selo se formar e o resto para ele ser visto
        const val ESCREVENDO_L = 230 // dp
        const val OK_L = 136 // dp
        const val SELO_TEXTO = 30 // dp: o selo (22) e a folga até "Colado"
        const val SEM_VOZ = "Não ouço sua voz"
        const val COLADO = "Colado"
        const val ROTULO = "Ditar"
        const val DESCRICAO_DITAR = "Ditar com o RenanTalk: segure e fale, ou toque para começar"
    }
}
