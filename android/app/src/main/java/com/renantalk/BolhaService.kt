package com.renantalk

import android.accessibilityservice.AccessibilityService
import android.content.ComponentName
import android.content.res.Configuration
import android.content.ClipData
import android.content.ClipboardManager
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.util.DisplayMetrics
import android.util.Log
import android.view.animation.PathInterpolator
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import android.service.quicksettings.TileService
import android.widget.TextView
import android.widget.Toast
import java.io.File
import java.util.concurrent.Executors
import kotlin.math.abs

/**
 * O RenanTalk flutua sobre o teclado que estiver aberto (o Gboard, por exemplo):
 * - parado: a bolha do microfone em cima do teclado (arrastável para os lados, a posição fica salva);
 * - gravando: a bolha vira a ilha (✕ · barras da voz · tempo · ↑) e uma luz contorna a tela, reagindo à voz;
 * - avisos: uma legenda acima da bolha; nos erros a luz da tela fica vermelha.
 * Segurar = fala e solta para enviar (arrastar para cima cancela); tocar = começa, tocar de novo = envia (✕ cancela).
 * Envio que falha duas vezes deixa o áudio em memória e a legenda vira "toque para reenviar".
 * O texto entra no campo focado pela acessibilidade (ACTION_SET_TEXT; se o app recusar, cola).
 */
class BolhaService : AccessibilityService() {
    private enum class Fase { OCIOSA, GRAVANDO, TRANSCREVENDO }

    /** Áudio que não virou texto, com o aviso que oferece tentar de novo: não chegou à Groq (só em memória) ou, com
     *  `reanalise`, o app não ouviu voz (o áudio também fica em NaoOuvidos; `registro` é o arquivo). */
    private class Pendente(val pcm: ByteArray, val gravarMs: Long, val aviso: String, val reanalise: Boolean = false) {
        @Volatile var registro: File? = null
        /** O aviso já apareceu com a aba na tela: a reanálise não insiste a cada vez que o teclado abre. */
        var visto = false
        private val criado = SystemClock.elapsedRealtime()
        /** Com o teclado fechado o áudio espera, mas não para sempre: ditado velho não cai em outro app. */
        fun venceu() = SystemClock.elapsedRealtime() - criado > VALIDADE_MS
    }

    private val principal = Handler(Looper.getMainLooper())
    private val fundo = Executors.newCachedThreadPool() // envio cancelado não segura o seguinte
    private val dp get() = resources.displayMetrics.density
    private lateinit var wm: WindowManager

    // aba: a pílula/ilha, o único ponto de toque
    private lateinit var aba: IlhaView
    private lateinit var pAba: WindowManager.LayoutParams
    private val abaL get() = aba.pilulaL
    private var recolhendo = false // a ilha está voltando a ser pílula: a janela ainda está aberta

    // luz em volta da tela e legenda dos avisos (não recebem toques)
    private lateinit var contorno: ContornoView
    private lateinit var pContorno: WindowManager.LayoutParams
    private lateinit var legenda: TextView
    private lateinit var pLegenda: WindowManager.LayoutParams

    private var abaVisivel = false
    private var contornoVisivel = false
    private var legendaVisivel = false
    private lateinit var esconderAqui: TextView // alvo que aparece ao arrastar a pílula
    private lateinit var pEsconderAqui: WindowManager.LayoutParams
    private var esconderAquiVisivel = false
    private var sobreEsconder = false // o dedo está sobre o alvo: soltar esconde a bolha neste app
    private var pacoteArrasto: String? = null // app do campo em foco quando o arrasto começou
    private var desfazer: String? = null // app recém-escondido, enquanto o aviso "Desfazer" está na tela
    private val ponto = IntArray(2)
    private val teclado = Rect()
    private val campo = Rect()
    private var fase = Fase.OCIOSA
    private var modoToque = false
    private var tocouEm = 0L
    private var xToque = 0f
    private var yToque = 0f
    private var xAbaNoToque = 0
    private var arrastando = false
    private var comecouNesteToque = false
    private var tocando = false // o DOWN foi aceito: só então MOVE/UP valem
    private var gravouEm = 0L
    private var gravouRealEm = 0L // elapsedRealtime do início da gravação (medição dos tempos)
    private var alvo: AccessibilityNodeInfo? = null
    private val gravador = Gravador(
        aoVolume = { rms -> contorno.audio(Regras.nivel(rms)); aba.audio(Barras.nivel(rms)) },
        aoSemVoz = { aba.semVoz = it },
        aoFalhar = { e -> microfoneFalhou(e) },
        aoAbrir = { microfoneAbriu() },
        aoInterromper = { limite -> gravacaoInterrompida(limite) },
    )
    private val suave = PathInterpolator(0.23f, 1f, 0.32f, 1f)
    private val prefs by lazy { getSharedPreferences(PREFS, MODE_PRIVATE) }

    private val iniciar = Runnable { comecar() }
    private val apagarAviso = Runnable {
        if (ofertaNaTela) pendente = null // ninguém tocou a tempo: descarta o áudio
        esconderLegenda()
    }

    @Volatile private var pedido = 0 // muda a cada envio ou cancelamento; resposta de pedido velho é ignorada
    private var enviouEm = 0L
    private var tocouNoEnvio = false // o DOWN foi durante "Escrevendo…": o UP só pode cancelar
    private var pendente: Pendente? = null
    private var ofertaNaTela = false
    private var noite = 0 // UI_MODE_NIGHT_* com que as janelas foram montadas
    private var temaMudou = false
    private var escuta: EscutaPc? = null // pedidos de microfone do PC
    private var pergunta: PerguntaPc? = null

    override fun onServiceConnected() {
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        noite = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
        montar()
        ligado = true
        AtalhoActivity.publicar(this)
        instancia = this
        pergunta?.fechar()
        escuta?.fechar()
        pergunta = PerguntaPc(this) { fase == Fase.GRAVANDO }
        escuta = EscutaPc(this).apply { iniciar() }
        fundo.execute { NaoOuvidos.limpar(this) } // os 30 dias valem mesmo sem outro "não ouvi"
        TileService.requestListeningState(this, ComponentName(this, AcessibilidadeTile::class.java))
    }

    /** O celular trocou entre claro e escuro: as cores das janelas são lidas ao montar, então monta de novo. */
    override fun onConfigurationChanged(nova: Configuration) {
        super.onConfigurationChanged(nova)
        val agora = nova.uiMode and Configuration.UI_MODE_NIGHT_MASK
        if (agora == noite) return
        noite = agora
        temaMudou = true
        onAccessibilityEvent(null)
    }

    /**
     * Monta as janelas de novo, nas cores do tema atual. Só com tudo parado: sem ditado, sem dedo na aba e
     * sem aviso ou contorno na tela (senão espera o próximo evento). Vai por post para nunca rodar no meio
     * de um toque, que perderia o UP junto com a janela antiga.
     */
    private val remontar = Runnable {
        if (!temaMudou || fase != Fase.OCIOSA || tocando || arrastando || recolhendo || legendaVisivel ||
            contornoVisivel) return@Runnable
        temaMudou = false
        esconderAba()
        montar()
        onAccessibilityEvent(null)
    }

    override fun onAccessibilityEvent(e: AccessibilityEvent?) {
        if (fase != Fase.OCIOSA || arrastando) return
        if (temaMudou) { principal.removeCallbacks(remontar); principal.post(remontar) }
        val janela = windows.firstOrNull { it.type == AccessibilityWindowInfo.TYPE_INPUT_METHOD }
        if (janela != null) {
            janela.getBoundsInScreen(teclado)
            if (recolhendo) return
            // foi para outro app (escondido ou não): "Escondido neste app" já não vale aqui
            val aqui = if (desfazer != null) pacoteEmFoco() else null
            if (aqui != null && aqui != desfazer) esconderLegenda()
            // com o "Desfazer" na tela e o app ainda desconhecido, a pílula não volta para o lado dele
            if (bolhaAqui() && (desfazer == null || aqui != null)) mostrarAba()
            else { // app escondido pelo usuário: sem pílula; só o "Desfazer" fica, se ainda estiver na tela
                esconderAba()
                if (desfazer == null) esconderLegenda() else posicionarLegenda()
            }
        } else {
            esconderAba()
            esconderLegenda()
        }
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        principal.removeCallbacksAndMessages(null)
        pedido++
        Offline.parar()
        pendente = null
        fundo.shutdown()
        gravador.fechar()
        if (Pedidos.perguntando) Pedidos.parar() // sem o serviço não há mais onde responder
        escuta?.fechar()
        pergunta?.fechar()
        esconderAba()
        esconderLegenda()
        esconderContorno()
        ligado = false
        AtalhoActivity.publicar(this)
        if (instancia === this) instancia = null
        TileService.requestListeningState(this, ComponentName(this, AcessibilidadeTile::class.java))
        super.onDestroy()
    }

    // ---------- janelas ----------

    private fun janela(largura: Int, altura: Int, tocavel: Boolean) = WindowManager.LayoutParams(
        largura, altura,
        WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
        WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
            WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
            (if (tocavel) 0 else WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE),
        PixelFormat.TRANSLUCENT,
    ).apply {
        gravity = Gravity.TOP or Gravity.START
        semAnimarMovimento()
    }

    /**
     * O sistema anima a troca de x da janela, mas a cápsula já é redesenhada no x novo:
     * ao recolher a ilha a bolha era puxada para a esquerda e deslizava de volta.
     */
    private fun WindowManager.LayoutParams.semAnimarMovimento() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) setCanPlayMoveAnimation(false)
        // antes do Android 14 só existe a flag privada PRIVATE_FLAG_NO_MOVE_ANIMATION; falhou, fica como estava
        else runCatching {
            val campo = WindowManager.LayoutParams::class.java.getField("privateFlags")
            campo.setInt(this, campo.getInt(this) or (1 shl 6))
        }
    }

    private fun montar() {
        aba = IlhaView(this).apply {
            setOnTouchListener { _, ev -> tocar(ev); true }
            aoRecolher = { recolhido() }
        }
        pAba = janela(aba.pilulaL, aba.janelaA, tocavel = true)

        contorno = ContornoView(this).apply { aoApagar = { esconderContorno() } }
        pContorno = janela(-1, -1, tocavel = false).apply {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R)
                layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
            else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P)
                layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }

        legenda = balao().apply { (background as GradientDrawable).setColor(getColor(R.color.superficie)) }
        pLegenda = janela(-2, -2, tocavel = false)
        legenda.setOnClickListener { if (desfazer != null) desfazerEsconder() else reenviar() }

        esconderAqui = balao().apply { text = ESCONDER_AQUI }
        pEsconderAqui = janela(-2, -2, tocavel = false)
    }

    /** A pílula de texto dos avisos e do alvo "Esconder aqui". */
    private fun balao() = TextView(this).apply {
        textSize = 15f
        typeface = resources.getFont(R.font.geist_semibold)
        gravity = Gravity.CENTER
        minHeight = px(44)
        setPadding(px(20), px(11), px(20), px(11))
        background = GradientDrawable().apply { cornerRadius = 22 * dp }
    }

    private fun escondidos(): Set<String> = prefs.getStringSet(ESCONDIDOS, null) ?: emptySet()

    /** A pílula aparece no app do campo em foco? (o usuário pode tê-la escondido ali) */
    private fun bolhaAqui(): Boolean {
        val lista = escondidos()
        if (lista.isEmpty()) return true
        return Regras.bolhaAparece(pacoteEmFoco(), lista, packageName)
    }

    /** App do campo em foco; se o app não mostra o campo à acessibilidade (banco, jogo), o da janela ativa. */
    private fun pacoteEmFoco(): String? =
        (focado()?.packageName ?: rootInActiveWindow?.packageName)?.toString()

    /** x da aba em px, a partir da fração salva (0 = canto esquerdo do teclado, 1 = direito). */
    private fun xAba(fracao: Float): Int {
        val min = teclado.left + px(ABA_LADO) - aba.margem
        val max = teclado.right - abaL - px(ABA_LADO) + aba.margem
        return (min + (max - min) * fracao).toInt().coerceIn(min, maxOf(min, max))
    }

    /** y da aba: acima do teclado; se o campo em foco ficar embaixo dela (WhatsApp), sobe para cima do campo. */
    private fun yAba(): Int {
        val y = teclado.top - aba.janelaA + aba.margem - px(ABA_FOLGA)
        val no = findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: return y
        no.getBoundsInScreen(campo)
        val cobre = campo.bottom > y + aba.margem && campo.top < y + aba.janelaA - aba.margem
        val acima = campo.top - aba.janelaA + aba.margem - px(ABA_FOLGA)
        // campo alto demais (nota em tela cheia): não há onde subir, fica sobre o teclado
        return if (cobre && acima >= px(ABA_TOPO_MIN)) acima else y
    }

    private fun mostrarAba() {
        pAba.width = abaL
        pAba.x = xAba(prefs.getFloat(POSICAO, 0.5f))
        pAba.y = yAba()
        aba.ancora = 0f
        if (!abaVisivel) {
            aba.alpha = 0f
            aba.translationY = px(6).toFloat()
            aba.scaleX = 0.92f; aba.scaleY = 0.92f
            wm.addView(aba, pAba)
            abaVisivel = true
            aba.repousar()
            aba.animate().alpha(1f).translationY(0f).scaleX(1f).scaleY(1f).setDuration(240).setInterpolator(suave).start()
        } else wm.updateViewLayout(aba, pAba)
        if (legendaVisivel) posicionarLegenda()
        else if (fase == Fase.OCIOSA) pendenteValido()?.takeIf { !it.reanalise || !it.visto }?.let { avisar(it.aviso, reenvio = true) } // teclado voltou
    }

    private fun esconderAba() {
        principal.removeCallbacks(iniciar) // teclado fechou nos 120 ms de espera: não começa a gravar sem a aba
        recolhendo = false
        tocando = false
        esconderAlvo()
        if (!abaVisivel) return
        abaVisivel = false
        runCatching { wm.removeView(aba) }
        aba.definir(IlhaView.Modo.DITAR)
    }

    // ---------- esconder neste app ----------

    /** Alvo "Esconder aqui": aparece acima da pílula enquanto ela é arrastada. */
    private fun mostrarAlvo() {
        if (esconderAquiVisivel) return
        pintarAlvo(false)
        esconderAqui.measure(View.MeasureSpec.UNSPECIFIED, View.MeasureSpec.UNSPECIFIED)
        pEsconderAqui.width = esconderAqui.measuredWidth
        pEsconderAqui.height = esconderAqui.measuredHeight
        pEsconderAqui.x = teclado.left + (teclado.width() - esconderAqui.measuredWidth) / 2
        pEsconderAqui.y = (pAba.y + aba.margem - px(ALVO_ACIMA) - esconderAqui.measuredHeight).coerceAtLeast(px(8))
        esconderAqui.alpha = 0f
        esconderAqui.translationY = px(6).toFloat()
        wm.addView(esconderAqui, pEsconderAqui)
        esconderAquiVisivel = true
        esconderAqui.animate().alpha(1f).translationY(0f).setDuration(180).setInterpolator(suave).start()
    }

    private fun esconderAlvo() {
        if (!esconderAquiVisivel) return
        esconderAquiVisivel = false
        sobreEsconder = false
        esconderAqui.animate().cancel()
        runCatching { wm.removeView(esconderAqui) }
        aba.animate().alpha(1f).setDuration(140).setInterpolator(suave).start()
    }

    /** Dedo sobre o alvo: ele inverte as cores e a pílula esmaece, avisando o que soltar ali faz. */
    private fun destacarAlvo(sobre: Boolean) {
        if (!esconderAquiVisivel || sobre == sobreEsconder) return
        sobreEsconder = sobre
        pintarAlvo(sobre)
        aba.animate().alpha(if (sobre) 0.45f else 1f).setDuration(140).setInterpolator(suave).start()
        if (sobre) vibrar()
    }

    private fun pintarAlvo(sobre: Boolean) {
        (esconderAqui.background as GradientDrawable).apply {
            setColor(getColor(if (sobre) R.color.texto else R.color.superficie))
            setStroke(px(1), getColor(R.color.contorno)) // fica no invertido: é o que o separa de um app claro
        }
        esconderAqui.setTextColor(getColor(if (sobre) R.color.fundo else R.color.texto))
    }

    private fun dedoNoAlvo(x: Float, y: Float): Boolean {
        if (!esconderAquiVisivel) return false
        esconderAqui.getLocationOnScreen(ponto)
        return Regras.sobreAlvo(x, y, ponto[0], ponto[1], esconderAqui.width, esconderAqui.height, px(ALVO_FOLGA))
    }

    /** Soltou a pílula no alvo: ela some neste app e fica um "Desfazer" por 10 s. */
    private fun esconderNoApp(pacote: String) {
        prefs.edit().putStringSet(ESCONDIDOS, escondidos() + pacote).apply()
        esconderAba()
        esconderLegenda()
        avisar(AVISO_ESCONDIDO, desfaz = pacote)
    }

    private fun desfazerEsconder() {
        val pacote = desfazer ?: return
        prefs.edit().putStringSet(ESCONDIDOS, escondidos() - pacote).apply()
        esconderLegenda()
        onAccessibilityEvent(null)
    }

    /** Abre a janela da aba para a ilha caber, mantendo a cápsula no lugar e centrada na pílula. */
    private fun abrirIlha() {
        if (!abaVisivel) return
        val centro = pAba.x + pAba.width / 2
        val antes = pAba.x
        pAba.width = aba.abertaL
        pAba.x = (centro - aba.abertaL / 2).coerceIn(teclado.left, maxOf(teclado.left, teclado.right - aba.abertaL))
        aba.deslocar((antes - pAba.x).toFloat())
        wm.updateViewLayout(aba, pAba)
    }

    /** A ilha volta a ser pílula na posição salva; a janela só encolhe quando a animação acaba. */
    private fun fecharIlha(modo: IlhaView.Modo) {
        if (abaVisivel && pAba.width != abaL) {
            recolhendo = true
            aba.ancora = (xAba(prefs.getFloat(POSICAO, 0.5f)) - pAba.x).toFloat()
        }
        aba.definir(modo)
    }

    private fun recolhido() {
        if (!recolhendo) return
        recolhendo = false
        val antes = pAba.x
        mostrarAba()
        aba.deslocar((antes - pAba.x).toFloat())
        onAccessibilityEvent(null) // o teclado pode ter fechado enquanto a ilha recolhia
    }

    private fun mostrarContorno() {
        val m = DisplayMetrics()
        @Suppress("DEPRECATION") wm.defaultDisplay.getRealMetrics(m)
        pContorno.width = m.widthPixels
        pContorno.height = m.heightPixels
        if (!contornoVisivel) {
            wm.addView(contorno, pContorno)
            contornoVisivel = true
        } else wm.updateViewLayout(contorno, pContorno)
    }

    private fun esconderContorno() {
        if (!contornoVisivel) return
        contornoVisivel = false
        runCatching { wm.removeView(contorno) }
    }

    /** A legenda fica centrada sobre o teclado, logo acima da pílula. */
    private fun posicionarLegenda() {
        legenda.measure(View.MeasureSpec.makeMeasureSpec(teclado.width() - px(32), View.MeasureSpec.AT_MOST),
            View.MeasureSpec.UNSPECIFIED)
        pLegenda.width = legenda.measuredWidth
        pLegenda.height = legenda.measuredHeight
        pLegenda.x = teclado.left + (teclado.width() - legenda.measuredWidth) / 2
        // sem a pílula (app escondido, aviso de desfazer) a legenda fica onde a pílula estaria, fora do campo
        val base = (if (abaVisivel) pAba.y else yAba()) + aba.margem
        pLegenda.y = base - px(8) - legenda.measuredHeight
        if (legendaVisivel) wm.updateViewLayout(legenda, pLegenda)
    }

    private fun mostrarLegenda() {
        principal.removeCallbacks(apagarAviso)
        posicionarLegenda()
        if (!legendaVisivel) {
            legenda.alpha = 0f
            legenda.translationY = px(6).toFloat()
            wm.addView(legenda, pLegenda)
            legendaVisivel = true
        }
        legenda.animate().alpha(1f).translationY(0f).setDuration(200).setInterpolator(suave).start()
    }

    private fun esconderLegenda() {
        principal.removeCallbacks(apagarAviso)
        ofertaNaTela = false
        desfazer = null
        if (!legendaVisivel) return
        legendaVisivel = false
        runCatching { wm.removeView(legenda) }
    }

    // ---------- gestos ----------

    private fun tocar(ev: MotionEvent) {
        val folga = ViewConfiguration.get(this).scaledTouchSlop
        if (ev.actionMasked != MotionEvent.ACTION_DOWN && !tocando) return
        when (ev.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                tocando = false // um UP perdido (janela removida com o dedo nela) não vale para este toque
                if (!aba.tocouDentro(ev.x, ev.y)) return // folga transparente da sombra: não é a aba
                if (recolhendo) { // ✓ ou recolhendo: o toque na cápsula já começa o próximo ditado
                    if (!aba.tocouCapsula(ev.x)) return
                    terminarRecolher()
                    if (!abaVisivel) return
                }
                tocouNoEnvio = fase == Fase.TRANSCREVENDO
                // o começo ignorado evita que um toque duplo sem querer jogue o ditado fora
                if (tocouNoEnvio && (SystemClock.uptimeMillis() - enviouEm < IGNORAR_MS || !aba.tocouCapsula(ev.x))) return
                tocando = true
                aba.animate().scaleX(0.96f).scaleY(0.96f).setDuration(100).setInterpolator(suave).start()
                tocouEm = SystemClock.uptimeMillis()
                xToque = ev.rawX; yToque = ev.rawY
                xAbaNoToque = pAba.x
                arrastando = false
                comecouNesteToque = false
                // espera um instante para distinguir arrastar a aba de segurar para falar
                if (fase == Fase.OCIOSA) principal.postDelayed(iniciar, ESPERA_MS)
            }
            MotionEvent.ACTION_MOVE -> {
                val dx = ev.rawX - xToque
                val dy = yToque - ev.rawY
                when {
                    arrastando -> {
                        pAba.x = (xAbaNoToque + dx).toInt().coerceIn(xAba(0f), xAba(1f))
                        wm.updateViewLayout(aba, pAba)
                        destacarAlvo(dedoNoAlvo(ev.rawX, ev.rawY))
                    }
                    fase == Fase.OCIOSA && abs(dx) > folga && abs(dx) > abs(dy) -> {
                        principal.removeCallbacks(iniciar)
                        arrastando = true
                        pacoteArrasto = pacoteEmFoco()?.takeIf { Regras.podeEsconder(it, packageName) }
                        if (pacoteArrasto != null) { esconderLegenda(); mostrarAlvo() }
                    }
                    fase == Fase.GRAVANDO && !modoToque && dy > px(CANCELAR_DP) -> cancelar()
                }
            }
            MotionEvent.ACTION_UP -> {
                tocando = false
                soltar(ev.x, parado = abs(ev.rawX - xToque) <= folga && abs(ev.rawY - yToque) <= folga)
            }
            MotionEvent.ACTION_CANCEL -> {
                tocando = false
                aba.animate().scaleX(1f).scaleY(1f).setDuration(160).setInterpolator(suave).start()
                principal.removeCallbacks(iniciar)
                val arrastava = arrastando
                arrastando = false
                esconderAlvo()
                if (fase == Fase.GRAVANDO && !modoToque) parar()
                else if (arrastava) onAccessibilityEvent(null) // arrasto cancelado: reavalia a tela como ao soltar
            }
        }
    }

    private fun soltar(x: Float, parado: Boolean) {
        aba.animate().scaleX(1f).scaleY(1f).setDuration(160).setInterpolator(suave).start()
        when {
            tocouNoEnvio -> if (parado && fase == Fase.TRANSCREVENDO) cancelarEnvio()
            arrastando -> {
                arrastando = false
                val pacote = pacoteArrasto.takeIf { sobreEsconder }
                esconderAlvo()
                val min = xAba(0f); val max = xAba(1f)
                if (pacote != null) esconderNoApp(pacote)
                else if (max > min) prefs.edit().putFloat(POSICAO, (pAba.x - min).toFloat() / (max - min)).apply()
                // os eventos foram ignorados durante o arrasto: o teclado pode ter fechado, e o aviso que o
                // alvo tirou da tela (oferta de reenvio) volta se a pílula ficou
                onAccessibilityEvent(null)
            }
            fase == Fase.OCIOSA && comecouNesteToque -> Unit // a gravação já acabou com o dedo na bolha
            fase == Fase.OCIOSA -> { // toque rápido: começa no modo toque
                principal.removeCallbacks(iniciar)
                comecar()
                if (fase == Fase.GRAVANDO) modoToque = true
            }
            fase != Fase.GRAVANDO -> Unit
            comecouNesteToque && SystemClock.uptimeMillis() - tocouEm < SEGURAR_MS -> modoToque = true
            modoToque && aba.tocouCancelar(x) -> cancelar()
            else -> parar()
        }
    }

    private fun focado(): AccessibilityNodeInfo? =
        rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: findFocus(AccessibilityNodeInfo.FOCUS_INPUT)

    private fun comecar() {
        comecouNesteToque = true // mesmo recusado: soltar o dedo não tenta de novo
        if (MicService.ligado) return avisar("Microfone em uso") // indo para o PC
        val foco = focado()
        if (foco?.isPassword == true) return avisar(AVISO_SENHA)
        alvo = foco
        gravador.comecar()
        fase = Fase.GRAVANDO
        modoToque = false
        gravouEm = SystemClock.uptimeMillis()
        gravouRealEm = SystemClock.elapsedRealtime()
        Groq.aquecer(Cofre(this).ler())
        esconderLegenda()
        aba.inicio = gravouEm
        abrirIlha()
        aba.definir(IlhaView.Modo.GRAVANDO)
    }

    /** Só agora o que se fala é gravado: é aqui que a luz acende e o celular vibra. */
    private fun microfoneAbriu() {
        if (fase != Fase.GRAVANDO) return
        aba.inicio = SystemClock.uptimeMillis()
        mostrarContorno()
        contorno.definir(ContornoView.Estado.REC)
        vibrar(forte = true)
    }

    private fun gravacaoInterrompida(limite: Boolean) {
        if (fase != Fase.GRAVANDO) return
        val antes = pendente
        if (parar()) avisar(if (limite) "Limite de 5 minutos: enviando." else "Microfone interrompido: enviando o que gravei.")
        else if (!limite && pendente === antes) avisar("Microfone interrompido.", erro = true)
    }

    private fun microfoneFalhou(e: Throwable) {
        if (fase != Fase.GRAVANDO) return
        gravador.parar()
        voltar()
        avisar(if (e is IllegalStateException) e.message ?: "Microfone indisponível."
            else "Sem acesso ao microfone. Abra o RenanTalk e permita o microfone.", erro = true)
    }

    private fun cancelar() {
        gravador.parar()
        vibrar()
        voltar()
        contorno.definir(ContornoView.Estado.PARADA)
        avisar("Cancelado.")
    }

    /** true se a gravação seguiu para a Groq. */
    private fun parar(): Boolean {
        val g = gravador.parar()
        when (Regras.decidir(g.pcm, g.duracaoS)) {
            Regras.Decisao.CURTO -> { voltar(); contorno.definir(ContornoView.Estado.PARADA); avisar("Segure a aba enquanto fala, ou toque para começar.") }
            Regras.Decisao.SILENCIO -> naoOuvi(g.pcm, SystemClock.elapsedRealtime() - gravouRealEm, "a detecção não achou voz")
            Regras.Decisao.ENVIAR -> { enviar(g.pcm, SystemClock.elapsedRealtime() - gravouRealEm); return true }
        }
        return false
    }

    /** Não achou fala: guarda o áudio para conferir a detecção e oferece mandar o mesmo áudio direto à transcrição. */
    private fun naoOuvi(pcm: ByteArray, gravarMs: Long, motivo: String) {
        val p = Pendente(pcm, gravarMs, "Não ouvi sua voz. Toque para reanalisar.", reanalise = true)
        pendente = p
        fundo.execute { p.registro = NaoOuvidos.guardar(this, pcm, motivo) }
        voltar()
        avisar(p.aviso, erro = true, reenvio = true)
    }

    /** `reanalise` = o áudio em que o app não tinha ouvido voz e a pessoa pediu para conferir. */
    private fun enviar(pcm: ByteArray, gravarMs: Long, reanalise: Pendente? = null) {
        fase = Fase.TRANSCREVENDO
        enviouEm = SystemClock.uptimeMillis()
        val id = ++pedido
        pendente = null // ditado novo substitui o áudio que esperava reenvio
        contorno.definir(ContornoView.Estado.PROC)
        aba.definir(IlhaView.Modo.ESCREVENDO)
        vibrar()
        val chave = Cofre(this).ler()
        val vocabulario = Vocabulario(this)
        val prompt = vocabulario.prompt()
        val offline = Offline.pronto(this)
        fundo.execute {
            val t0 = SystemClock.elapsedRealtime()
            val flac = Flac.codificar(pcm) // null em qualquer falha: segue com WAV como antes
            val t1 = SystemClock.elapsedRealtime()
            var formato = "wav"
            var tamanho = 0
            val resultado = runCatching {
                Regras.comTentativas(flac != null, cancelado = { id != pedido }, esperar = { Thread.sleep(PAUSA_MS) },
                    desistir = { offline && Regras.semRede(it) }) { comFlac ->
                    val bytes = if (comFlac) flac!! else Regras.wav(pcm)
                    formato = if (comFlac) "flac" else "wav"
                    tamanho = bytes.size
                    val (nome, mime) = Regras.nomeEMime(comFlac)
                    Groq.transcrever(chave, bytes, nome, mime, prompt, reanalise != null,
                        if (offline) CONEXAO_COM_RESERVA_MS else CONEXAO_MS)
                }
            }.recoverCatching { erro ->
                Regras.reserva(erro, offline) { Offline.transcrever(this, pcm, vocabulario.ler()) { id != pedido } }
                    .also { formato = "offline" }
            }
            val t2 = SystemClock.elapsedRealtime()
            if (reanalise != null) resultado.onSuccess {
                NaoOuvidos.anotar(reanalise.registro, if (Regras.semFala(it)) "sem fala" else "virou texto")
            }
            principal.post {
                if (id != pedido) return@post // cancelado
                val c0 = SystemClock.elapsedRealtime()
                resultado.onSuccess { texto ->
                    when {
                        Regras.semFala(texto) ->
                            if (reanalise == null) naoOuvi(pcm, gravarMs, "a transcrição veio vazia")
                            else { voltar(); avisar("Não achei fala nesse áudio. Dite de novo.", erro = true) }
                        !inserir(texto) -> { voltar(); contorno.definir(ContornoView.Estado.FIM); avisar("Texto copiado: cole no campo.") }
                        else -> { voltar(IlhaView.Modo.OK); contorno.definir(ContornoView.Estado.FIM) }
                    }
                    Log.i("RenanTalk", Regras.linhaTempos(gravarMs, t1 - t0, t2 - t1, SystemClock.elapsedRealtime() - c0, tamanho, formato))
                }.onFailure { erro ->
                    val motivo = if (erro is Groq.Erro) erro.message!! else "Sem conexão com a Groq."
                    val p = Pendente(pcm, gravarMs, "$motivo Toque para reenviar.", reanalise != null)
                    p.registro = reanalise?.registro
                    pendente = p
                    voltar()
                    avisar(p.aviso, erro = true, reenvio = true)
                    Log.i("RenanTalk", Regras.linhaTempos(gravarMs, t1 - t0, t2 - t1, SystemClock.elapsedRealtime() - c0, tamanho, formato,
                        erro = erro.javaClass.simpleName))
                }
            }
        }
    }

    private fun cancelarEnvio() {
        pedido++
        Offline.parar()
        vibrar()
        voltar()
        contorno.definir(ContornoView.Estado.PARADA)
        avisar("Cancelado.")
    }

    private fun pendenteValido(): Pendente? {
        if (pendente?.venceu() == true) pendente = null
        return pendente
    }

    /** Toque na legenda: manda de novo o mesmo áudio, para o campo que estiver focado agora. */
    private fun reenviar() {
        val p = pendenteValido() ?: return esconderLegenda()
        if (fase != Fase.OCIOSA) return
        val foco = focado()
        if (foco?.isPassword == true) return avisar(AVISO_SENHA)
        if (recolhendo) terminarRecolher()
        if (!abaVisivel) return
        alvo = foco
        esconderLegenda()
        aba.esquecerGravacao() // as barras na memória podem ser de outro áudio
        abrirIlha()
        mostrarContorno()
        enviar(p.pcm, p.gravarMs, p.takeIf { it.reanalise })
    }

    /** Prova no emulador, que não tem microfone: dita este áudio no campo em foco, pelo mesmo caminho do reenvio. */
    private fun ditarAudio(pcm: ByteArray) {
        pendente = Pendente(pcm, 0, "")
        reenviar()
    }

    /** Fecha já a ilha que ainda estava recolhendo (✓ na tela), para aceitar o próximo toque. */
    private fun terminarRecolher() {
        aba.definir(IlhaView.Modo.DITAR)
        recolhido()
    }

    private fun voltar(modo: IlhaView.Modo = IlhaView.Modo.DITAR) {
        fase = Fase.OCIOSA
        modoToque = false
        fecharIlha(modo)
        if (!recolhendo) onAccessibilityEvent(null) // o teclado pode ter fechado enquanto transcrevia
    }

    // ---------- avisos ----------

    /** Aviso numa legenda acima da pílula (erro também acende a tela em vermelho); sem teclado, toast. */
    private fun avisar(texto: String, erro: Boolean = false, reenvio: Boolean = false,
                       desfaz: String? = null) {
        if (erro) { mostrarContorno(); contorno.definir(ContornoView.Estado.ERRO); vibrar() }
        val oferta = reenvio || desfaz != null
        if (!abaVisivel && desfaz == null) {
            esconderLegenda()
            Toast.makeText(this, texto, Toast.LENGTH_SHORT).show()
            return
        }
        legenda.text = texto
        // só o erro ganha cor: "Cancelado." e as dicas são recado, não alerta
        legenda.setTextColor(getColor(if (erro) R.color.erro else R.color.texto))
        val traco =
            if (erro) getColor(R.color.erro) and 0x00FFFFFF or 0x80000000.toInt() else getColor(R.color.contorno)
        (legenda.background as GradientDrawable).setStroke(px(1), traco)
        ofertaNaTela = reenvio
        if (reenvio) pendente?.visto = true
        desfazer = desfaz // outro recado substitui o "Desfazer"
        // só a oferta de reenvio e o "Desfazer" recebem toque; os outros avisos deixam o toque passar
        pLegenda.flags = if (oferta) pLegenda.flags and WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE.inv()
            else pLegenda.flags or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
        mostrarLegenda()
        principal.postDelayed(apagarAviso, if (oferta) REENVIO_MS else AVISO_MS)
    }

    // ---------- inserir ----------

    /** Insere no cursor do campo que estava focado; se o app não aceitar, copia e tenta colar. */
    private fun inserir(texto: String): Boolean {
        val campo = alvo?.takeIf { it.refresh() } ?: rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
            ?: return copiar(texto)
        if (campo.isPassword) return copiar(texto) // o foco mudou para uma senha: nunca escreve nem cola nela
        if (campo.isEditable) {
            val atual = Regras.textoDoCampo(campo.text?.toString(), campo.hintText?.toString(), campo.isShowingHintText)
            val (novo, cursor) = Regras.inserir(atual, campo.textSelectionStart, campo.textSelectionEnd, texto)
            val ok = campo.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, Bundle().apply {
                putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, novo)
            })
            if (ok) {
                campo.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, Bundle().apply {
                    putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, cursor)
                    putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, cursor)
                })
                return true
            }
        }
        copiar(texto)
        return campo.performAction(AccessibilityNodeInfo.ACTION_PASTE)
    }

    private fun copiar(texto: String): Boolean {
        (getSystemService(CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("RenanTalk", texto))
        return false
    }

    private fun vibrar(forte: Boolean = false) {
        val v = getSystemService(Vibrator::class.java) ?: return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q)
            v.vibrate(VibrationEffect.createPredefined(if (forte) VibrationEffect.EFFECT_HEAVY_CLICK else VibrationEffect.EFFECT_CLICK))
        else v.vibrate(VibrationEffect.createOneShot(if (forte) 30 else 15, VibrationEffect.DEFAULT_AMPLITUDE))
    }

    companion object {
        /** Estado para a tela principal e o tile; o serviço roda no mesmo processo. */
        @Volatile var ligado = false
            private set
        @Volatile private var instancia: BolhaService? = null
        /** Só a pedido (tile ou botão; API 24+): o Android tira o RenanTalk das acessibilidades ativas. */
        fun desligarAgora() { instancia?.disableSelf() }

        // ---------- pedidos de microfone do PC (chamados por Pedidos, na thread principal) ----------
        fun perguntar(nome: String) { instancia?.pergunta?.mostrar(nome) }
        /** true se o desfecho apareceu no próprio cartão. */
        fun acabouPergunta(evento: MesaCelular.Evento) = instancia?.pergunta?.acabou(evento) ?: false
        /** PC novo: ouve com a chave dele e conta onde o celular está. */
        fun pareou() { instancia?.escuta?.abrir(denovo = true) }
        /** O microfone vai para o PC: o que já foi ditado segue para o texto. */
        fun terminarDitado() { instancia?.run { if (fase == Fase.GRAVANDO) parar() } }

        internal fun ditarAudio(pcm: ByteArray) { instancia?.ditarAudio(pcm) } // só o APK debug usa

        private const val SEGURAR_MS = 350L
        private const val ESPERA_MS = 120L // tempo para decidir entre arrastar a aba e segurar para falar
        private const val AVISO_MS = 2500L
        private const val REENVIO_MS = 10_000L
        private const val VALIDADE_MS = 5 * 60_000L // do áudio que espera reenvio
        private const val IGNORAR_MS = 600L // começo do "Escrevendo…" em que o toque não cancela
        private const val CONEXAO_MS = 10_000
        private const val CONEXAO_COM_RESERVA_MS = 4_000 // com o modelo offline pronto, não vale esperar sinal ruim
        private const val PAUSA_MS = 500L // antes da nova tentativa de envio
        private const val AVISO_SENHA = "Campo de senha: o RenanTalk não dita aqui."
        private const val CANCELAR_DP = 72
        private const val ABA_FOLGA = 6 // a pílula flutua acima do teclado
        private const val ABA_TOPO_MIN = 120 // acima do campo só se sobrar espaço abaixo da barra de status
        private const val ABA_LADO = 12 // distância mínima da pílula até a lateral da tela
        private const val ALVO_ACIMA = 40 // dp entre a pílula e o alvo "Esconder aqui"
        private const val ALVO_FOLGA = 16 // dp a mais em volta do alvo, para o dedo não precisar acertar a borda
        private const val ESCONDER_AQUI = "Esconder aqui"
        private const val AVISO_ESCONDIDO = "Escondido neste app · Desfazer"
        const val PREFS = "bolha"
        const val ESCONDIDOS = "escondidos" // pacotes dos apps em que o usuário escondeu a pílula
        private const val POSICAO = "posicao" // fração 0..1 da pílula sobre o teclado (0,5 = centro)
    }
}
