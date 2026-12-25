package com.renantalk

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PathMeasure
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RadialGradient
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.os.SystemClock
import android.view.View
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.sqrt

/**
 * A bolha sobre o teclado, no estilo "ilha dinâmica": parada é só um microfone num círculo de
 * vidro azulado translúcido (liquid glass: reflexo na borda e brilho no topo, sem desfoque);
 * gravando, cresce com mola e vira cancelar ✕ + ondas da voz + tempo + enviar ↑;
 * escrevendo, encolhe num círculo com um anel girando; no fim mostra ✓ e volta a ser a bolha.
 * As bordas da cápsula seguem uma mola (posição e velocidade), então trocar de estado no meio
 * da animação continua suave. Tudo anda junto com a mola: o vidro se funde no fundo escuro,
 * o conteúdo antigo some enquanto o novo entra crescendo. Sombras são assadas uma vez em
 * bitmap e os gradientes são reposicionados por matriz, então com a bolha parada nada é recriado.
 */
class IlhaView(contexto: Context) : View(contexto) {
    enum class Modo { DITAR, GRAVANDO, ESCREVENDO, OK }

    /** Chamado quando a cápsula voltou ao tamanho da pílula (a janela pode encolher). */
    var aoRecolher: (() -> Unit)? = null
    /** Quando a gravação começou (para o relógio). */
    var inicio = 0L
    /** x da pílula dentro desta view, quando a janela está aberta e a pílula não está no canto. */
    var ancora = 0f

    private val dp = resources.displayMetrics.density * ESCALA // tudo da ilha cresce junto
    private val fonte: Typeface = resources.getFont(R.font.geist_semibold)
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
    /** 0 = vidro (bolha parada), 1 = fundo escuro (ilha); anda junto com a mola. */
    private var escuro = 0f

    private val icone = contexto.getDrawable(R.drawable.ic_mic)!!.mutate()
    private val fundo = Paint(Paint.ANTI_ALIAS_FLAG)
    private val vidro = Paint(Paint.ANTI_ALIAS_FLAG)
    private val brilho = Paint(Paint.ANTI_ALIAS_FLAG)
    private val vidroEm = RectF()
    private val matriz = Matrix()
    private val sombraVidro: Bitmap
    private val sombraEscura: Bitmap
    private val pintaSombra = Paint(Paint.FILTER_BITMAP_FLAG)
    private val corte = Rect()
    private val destino = RectF()
    private val arco = RectF()
    private var segundos = -1
    private var tempo = ""
    private val borda = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val relogio = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = fonte; textSize = 11.5f * resources.displayMetrics.scaledDensity * ESCALA
        fontFeatureSettings = "tnum"; color = 0xFF94A3B8.toInt(); textAlign = Paint.Align.RIGHT
    }
    private var larguraTempo = relogio.measureText("0:00")
    private val traco = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
    private val cheio = Paint(Paint.ANTI_ALIAS_FLAG)
    private val capsula = Path()
    private val rect = RectF()
    private val visto = Path()
    private val vistoParcial = Path()
    private val vistoMedida = PathMeasure()

    val margem = (10 * dp).toInt() // espaço da sombra em volta da cápsula
    val altura = (30 * dp).toInt()
    /** Largura da janela com a bolha parada (um círculo). */
    val pilulaL = margem * 2 + altura
    /** Largura da janela com a ilha aberta. */
    val abertaL = margem * 2 + (196 * dp).toInt()
    val janelaA = altura + margem * 2

    // gradientes do vidro em coordenadas da cápsula (origem no topo); a matriz os leva ao lugar
    private val vidroShader = RadialGradient(0f, altura * 1.1f, altura * 1.2f,
        intArrayOf(0x7360A5FA, 0x1F3B82F6, 0x1F3B82F6), floatArrayOf(0f, 0.65f, 1f), Shader.TileMode.CLAMP)
    private val brilhoShader = LinearGradient(0f, altura * 0.07f, 0f, altura * 0.45f,
        0x8CFFFFFF.toInt(), 0x00FFFFFF, Shader.TileMode.CLAMP)
    private val bordaShader = LinearGradient(0f, 0f, altura.toFloat(), altura.toFloat(),
        intArrayOf(0xD9FFFFFF.toInt(), 0x14FFFFFF, 0x0AFFFFFF, 0x80FFFFFF.toInt()),
        floatArrayOf(0f, 0.4f, 0.6f, 1f), Shader.TileMode.CLAMP)

    init {
        contentDescription = DESCRICAO_DITAR
        icone.setTint(0xFFEFF6FF.toInt())
        fundo.color = 0xF8080B12.toInt()
        vidro.shader = vidroShader
        brilho.shader = brilhoShader
        sombraVidro = assarSombra(8 * dp, 0x661E40AF)
        sombraEscura = assarSombra(10 * dp, 0x99000000.toInt())
    }

    /**
     * Sombra de um círculo do tamanho da cápsula, desfocada uma vez só e com o miolo apagado
     * (só fica por fora, então o vidro translúcido não escurece). Desenhada em 3 fatias:
     * as pontas e o meio esticado, servindo para qualquer largura da cápsula.
     */
    private fun assarSombra(raio: Float, cor: Int): Bitmap {
        // nos lados sobra 2 margens: o desfoque passa da margem e não pode terminar num corte reto
        // quando a cápsula está no meio da janela (escrevendo, ✓)
        val larg = altura + margem * 4; val alt = janelaA
        val b = Bitmap.createBitmap(larg, alt, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = cor; setShadowLayer(raio, 0f, 3 * dp, cor) }
        c.drawCircle(larg / 2f, alt / 2f, altura / 2f, p)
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
        escuro = if (modo == Modo.DITAR) 0f else 1f
        trocouEm = minOf(trocouEm, SystemClock.uptimeMillis() - 1000) // troca de 1 s atrás: já terminou
        invalidate()
    }

    /** Toque na área do ✕ (só existe com a ilha aberta). */
    fun tocouCancelar(x: Float) = modo == Modo.GRAVANDO && x < esq + 36 * dp

    /** Toque em cima da cápsula (a janela aberta é bem mais larga que o círculo). */
    fun tocouCapsula(x: Float) = x >= esq && x <= dir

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
        val alvoEscuro = if (modo == Modo.DITAR) 0f else 1f
        val taxa = if (alvoEscuro > escuro) 30f else 14f // escurece rápido ao abrir, clareia devagar
        escuro += (alvoEscuro - escuro) * (1 - exp(-taxa * dt))
        if (abs(alvoEscuro - escuro) < 0.01f || !ValueAnimator.areAnimatorsEnabled()) escuro = alvoEscuro
        val t = (agora - trocouEm) / 1000f
        // o antigo some rápido; o novo entra logo depois da cápsula começar a mudar
        val sai = 1f - suave((t / 0.12f).coerceIn(0f, 1f))
        val aparece = entrada(t)

        val topo = margem.toFloat()
        val base = topo + altura
        val raio = altura / 2f
        rect.set(esq, topo, maxOf(dir, esq + altura), base)
        capsula.reset()
        capsula.addRoundRect(rect, raio, raio, Path.Direction.CW)
        // cápsula larga é sempre escura: o vidro só aparece quando ela já é quase um círculo,
        // senão o que está atrás (barra do teclado) vaza pelo vidro largo ao abrir e ao fechar
        val opaco = maxOf(escuro, ((rect.width() - altura) / (altura * 0.6f)).coerceIn(0f, 1f))

        desenharSombra(canvas, sombraEscura, (opaco * 255).toInt())
        desenharSombra(canvas, sombraVidro, ((1 - opaco) * 255).toInt())
        if (opaco > 0f) {
            fundo.alpha = (0xF8 * opaco).toInt()
            canvas.drawPath(capsula, fundo)
        }
        if (opaco < 1f) desenharVidro(canvas, 1 - opaco)
        if (opaco > 0f) {
            // contorno da cápsula: acende azul com a voz enquanto grava
            borda.shader = null
            borda.strokeWidth = 1 * dp
            val gravando = modo == Modo.GRAVANDO
            val a = if (gravando) (0.25f + nivel * 0.6f).coerceAtMost(0.9f) else 0x24 / 255f
            borda.color = ((a * opaco * 255).toInt() shl 24) or (if (gravando) 0x3B82F6 else 0xFFFFFF)
            canvas.drawPath(capsula, borda)
        }

        canvas.save()
        canvas.clipPath(capsula)
        if (sai > 0f && anterior != modo)
            desenharConteudo(canvas, anterior, sai * visAnterior, 0.82f + 0.18f * visAnterior, tAnterior + t, topo, base, agora)
        desenharConteudo(canvas, modo, aparece, 0.82f + 0.18f * aparece, t, topo, base, agora)
        canvas.restore()
        if (!repousou || modo != Modo.DITAR || aparece < 1f || escuro > 0f) postInvalidateOnAnimation()
    }

    /** Desenha o conteúdo de um modo com opacidade [vis] e escala [escala] em volta do centro da cápsula. */
    private fun desenharConteudo(c: Canvas, m: Modo, vis: Float, escala: Float, t: Float, topo: Float, base: Float, agora: Long) {
        val alfa = (vis * 255).toInt()
        if (alfa <= 0) return
        if (m == Modo.GRAVANDO) { desenharGravando(c, alfa, topo, base, agora); return }
        c.save()
        c.scale(escala, escala, rect.centerX(), rect.centerY())
        when (m) {
            Modo.DITAR -> desenharDitar(c, alfa)
            Modo.ESCREVENDO -> desenharAnel(c, vis, t)
            else -> desenharOk(c, alfa, t)
        }
        c.restore()
    }

    /** Vidro azulado: corpo translúcido, borda com reflexo e brilho no topo, com opacidade [vis]. */
    private fun desenharVidro(c: Canvas, vis: Float) {
        val h = rect.height()
        // os gradientes são fixos; só a matriz acompanha a cápsula (parada, nada é recriado)
        if (!vidroEm.equals(rect)) {
            vidroEm.set(rect)
            matriz.setTranslate(rect.centerX(), rect.top); vidroShader.setLocalMatrix(matriz)
            matriz.setTranslate(0f, rect.top); brilhoShader.setLocalMatrix(matriz)
            matriz.setScale(rect.width() / h, 1f); matriz.postTranslate(rect.left, rect.top)
            bordaShader.setLocalMatrix(matriz)
        }
        val alfa = (vis * 255).toInt()
        vidro.alpha = alfa
        c.drawPath(capsula, vidro)
        // brilho no topo, como luz batendo numa gota (a oval já cabe dentro da cápsula)
        brilho.alpha = alfa
        c.drawOval(rect.left + h * 0.18f, rect.top + h * 0.07f, rect.right - h * 0.18f, rect.top + h * 0.45f, brilho)
        // borda: clara no alto à esquerda, some no meio e volta embaixo à direita
        borda.strokeWidth = 1 * dp
        borda.color = 0xFFFFFFFF.toInt()
        borda.alpha = alfa
        borda.shader = bordaShader
        c.drawPath(capsula, borda)
    }

    private fun desenharDitar(c: Canvas, alfa: Int) {
        val cx = rect.centerX(); val cy = rect.centerY()
        icone.alpha = alfa
        icone.setBounds((cx - 8 * dp).toInt(), (cy - 8 * dp).toInt(), (cx + 8 * dp).toInt(), (cy + 8 * dp).toInt())
        icone.draw(c)
    }

    private fun desenharGravando(c: Canvas, alfa: Int, topo: Float, base: Float, agora: Long) {
        val cy = (topo + base) / 2
        val r = 11.5f * dp
        // ✕ cancelar
        val xc = margem + 3.5f * dp + r
        cheio.color = 0x14FFFFFF; cheio.alpha = (0x14 * alfa / 255)
        c.drawCircle(xc, cy, r, cheio)
        traco.color = 0xFF94A3B8.toInt(); traco.alpha = alfa; traco.strokeWidth = 1.6f * dp
        val s = 3.5f * dp
        c.drawLine(xc - s, cy - s, xc + s, cy + s, traco); c.drawLine(xc - s, cy + s, xc + s, cy - s, traco)
        // ↑ enviar
        val xe = width - margem - 3.5f * dp - r
        cheio.color = 0xFF3B82F6.toInt(); cheio.alpha = alfa
        c.drawCircle(xe, cy, r * (1f + nivel * 0.08f), cheio)
        traco.color = 0xFFFFFFFF.toInt(); traco.alpha = alfa; traco.strokeWidth = 2 * dp
        c.drawLine(xe, cy + 4.5f * dp, xe, cy - 4.5f * dp, traco)
        c.drawLine(xe - 4 * dp, cy - 0.5f * dp, xe, cy - 4.5f * dp, traco)
        c.drawLine(xe + 4 * dp, cy - 0.5f * dp, xe, cy - 4.5f * dp, traco)
        // tempo (o texto só é refeito quando o segundo muda)
        val seg = ((agora - inicio) / 1000).toInt().coerceAtLeast(0)
        if (seg != segundos) {
            segundos = seg; tempo = "%d:%02d".format(seg / 60, seg % 60)
            larguraTempo = relogio.measureText(tempo) // "10:00" é mais largo: as ondas recuam
        }
        val xt = xe - r - 8 * dp
        relogio.alpha = alfa
        c.drawText(tempo, xt, cy - (relogio.ascent() + relogio.descent()) / 2, relogio)
        // ondas da voz: as mais novas à direita, rolando sem saltos para a esquerda entre amostras
        val ini = xc + r + 10 * dp
        val fim = xt - larguraTempo - 10 * dp
        val passo = 4.5f * dp
        val n = ((fim - ini) / passo).toInt().coerceIn(0, historico.size)
        val frac = ((agora - amostrouEm).toFloat() / AMOSTRA_MS).coerceIn(0f, 1f)
        cheio.color = 0xFFE2E8F0.toInt()
        for (k in 0 until n) {
            val v = historico[historico.size - n + k]
            val h = maxOf(2.5f * dp, v * 18 * dp)
            val x = ini + (k - frac) * passo
            // a mais velha some e a mais nova surge aos poucos, sem piscar
            val entra = when (k) { 0 -> 1 - frac; n - 1 -> frac; else -> 1f }
            cheio.alpha = (alfa * entra * (0.35f + 0.65f * k / maxOf(1, n - 1))).toInt()
            c.drawRoundRect(x, cy - h / 2, x + 2.2f * dp, cy + h / 2, 1.1f * dp, 1.1f * dp, cheio)
        }
    }

    private fun desenharAnel(c: Canvas, vis: Float, t: Float) {
        val alfa = (vis * 255).toInt()
        val cx = rect.centerX(); val cy = rect.centerY(); val r = 7 * dp
        traco.strokeWidth = 2.2f * dp
        traco.color = 0x22FFFFFF; traco.alpha = 0x22 * alfa / 255
        c.drawCircle(cx, cy, r, traco)
        traco.color = 0xFF93C5FD.toInt(); traco.alpha = alfa
        arco.set(cx - r, cy - r, cx + r, cy + r)
        // uma volta a cada 0,7 s; o arco nasce junto com a entrada
        c.drawArc(arco, (t * 514f) % 360f, 100f * vis, false, traco)
    }

    private fun desenharOk(c: Canvas, alfa: Int, t: Float) {
        val cx = rect.centerX(); val cy = rect.centerY()
        visto.reset()
        visto.moveTo(cx - 6 * dp, cy + 0.5f * dp); visto.lineTo(cx - 1.5f * dp, cy + 5 * dp); visto.lineTo(cx + 6.5f * dp, cy - 4.5f * dp)
        vistoMedida.setPath(visto, false)
        vistoParcial.reset()
        vistoMedida.getSegment(0f, vistoMedida.length * (t / 0.22f).coerceIn(0f, 1f), vistoParcial, true)
        traco.color = 0xFF4ADE80.toInt(); traco.alpha = alfa; traco.strokeWidth = 2.5f * dp
        c.drawPath(vistoParcial, traco)
    }

    /** Desaceleração cúbica: começa rápido e pousa macio. */
    private fun suave(x: Float) = 1 - (1 - x) * (1 - x) * (1 - x)

    /** Opacidade do conteúdo novo [t] s depois da troca: entra logo depois da cápsula começar a mudar. */
    private fun entrada(t: Float) = suave(((t - 0.06f) / 0.2f).coerceIn(0f, 1f))

    private companion object {
        const val AMOSTRA_MS = 60L
        const val ESCALA = 1.35f // 30 dp de altura ficou pequeno no POCO; 40,5 dp
        const val DESCRICAO_DITAR = "Ditar com o RenanTalk: segure e fale, ou toque para começar"
    }
}
