package com.renantalk

import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.pow

/**
 * As contas das barras da voz, sem nada de tela. Mesmas medidas e mesmo movimento da barra do PC (barra/src/contas.rs):
 * mudou lá, muda aqui. Posições e tamanhos em dp, tempos em segundos, y a partir do meio da cápsula.
 */
object Barras {
    const val PASSO = 8f // de uma barra à outra
    const val BARRA = 5f // largura; no silêncio a barra é uma bolinha desse tamanho
    const val ALTA = 30f // barra com o volume no máximo (32 numa barra de 46 no PC; aqui a cápsula tem 44)
    const val SELO = 11f // raio do selo verde
    const val CERTO_TRACO = 2.6f // grossura do ✓
    private const val PONTO = 6f // as barras se juntam num ponto desse tamanho
    const val JUNTA_S = 0.22f
    const val NASCE_S = 0.16f // o selo nasce um pouco antes de as barras chegarem
    private const val DESCE = 0.35f // parte do risco do ✓ que é o traço curto
    const val QUANTAS = 24 // barras que mostram a gravação no envio e que se juntam no selo
    const val ACENDE_S = 1.25f // a luz percorre a gravação nesse tempo
    private const val VOLTA_S = 1.5f // e recomeça depois de uma pausa
    private const val POR_SEGUNDO = 10 // barras novas por segundo
    private const val VOZ_NORMAL = 2500f // RMS
    private const val SEM_GRAVACAO = 0.3f

    /** Recebe cada barra pronta para desenhar. */
    fun interface Pincel {
        fun barra(x: Float, y: Float, largo: Float, altura: Float, cor: Int)
    }

    /** RMS das amostras em altura de barra, de 0 a 1. A voz normal fica perto de 0,7: sobra folga para as sílabas. */
    fun nivel(rms: Float): Float = (rms / VOZ_NORMAL / 2.3f).coerceIn(0f, 1f).pow(0.4f)

    /** Começa rápido e pousa macio. */
    fun curva(p: Float): Float = 1 - (1 - p.coerceIn(0f, 1f)).pow(4)

    private fun suave(p: Float): Float = p.coerceIn(0f, 1f).let { it * it * (3 - 2 * it) }

    private fun entre(a: Float, b: Float, p: Float) = a + (b - a) * p

    /** Cor opaca entre [a] (p = 0) e [b] (p = 1). */
    fun mistura(a: Int, b: Int, p: Float): Int {
        fun canal(d: Int) = entre((a shr d and 255).toFloat(), (b shr d and 255).toFloat(), p).toInt() shl d
        return 0xFF000000.toInt() or canal(16) or canal(8) or canal(0)
    }

    /** Raio do selo do ✓, [t] s depois do envio: nasce do ponto das barras, passa um pouco do tamanho e volta. */
    fun raioDoSelo(t: Float, parado: Boolean): Float {
        val n = t - NASCE_S
        if (parado) return SELO
        return if (n < 0) 0f else entre(PONTO / 2, SELO, 1 - exp(-15 * n) * cos(17 * n))
    }

    /** De 0 (selo no meio da cápsula) a 1 (selo no lugar, com "Colado" ao lado). */
    fun abreDoSelo(t: Float, parado: Boolean): Float = if (parado) 1f else curva((t - 0.3f) / 0.32f)

    /** Risca o ✓ em volta do centro do selo: recebe as pontas de cada traço. */
    fun riscarCerto(t: Float, parado: Boolean, traco: (Float, Float, Float, Float) -> Unit) {
        val p = if (parado) 1f else suave((t - 0.26f) / 0.2f)
        if (p <= 0) return
        val d = minOf(p / DESCE, 1f)
        traco(-5f, 0f, entre(-5f, -1.4f, d), entre(0f, 3.6f, d))
        if (p <= DESCE) return
        val s = (p - DESCE) / (1 - DESCE)
        traco(-1.4f, 3.6f, entre(-1.4f, 5f, s), entre(3.6f, -3.6f, s))
    }

    private fun altura(v: Float) = maxOf(ALTA * v, BARRA)

    /** As barras da voz: uma a cada 1/10 s, com o maior volume desse pedaço. Ouve numa thread e desenha em outra. */
    class Gravacao {
        private val barras = ArrayList<Float>()
        @Volatile private var pico = 0f
        private var resumo: FloatArray? = null

        fun limpar() { barras.clear(); pico = 0f; resumo = null }

        fun ouvir(v: Float) { if (v > pico) pico = v }

        /** Acerta a quantidade de barras para [t] s de gravação. Quadro atrasado repete a barra em vez de abrir um buraco. */
        fun avancar(t: Float) {
            val devidas = (t * POR_SEGUNDO).toInt()
            if (devidas <= barras.size) return
            while (barras.size < devidas) barras.add(pico)
            pico = 0f
            resumo = null
        }

        /** Gravando: a faixa anda da direita para a esquerda, uma barra inteira por vez (não treme). */
        fun correndo(esq: Float, dir: Float, cor: Int, pincel: Pincel) {
            for (i in 0 until ((dir - esq) / PASSO).toInt()) {
                val v = barras.getOrElse(barras.size - 1 - i) { 0f }
                pincel.barra(dir - BARRA / 2 - i * PASSO, 0f, BARRA, altura(v), cor)
            }
        }

        /** A gravação inteira fica parada e se acende da esquerda para a direita. [parado] = animações desligadas. */
        fun escrevendo(t: Float, centro: Float, porVir: Int, voz: Int, parado: Boolean, pincel: Pincel) {
            val luz = (if (parado) 0.5f else suave(t % VOLTA_S / ACENDE_S)) * QUANTAS
            inteira().forEachIndexed { i, v ->
                val cresce = if (parado) 1f else curva((t - posicao(i) * 0.12f) / 0.3f)
                pincel.barra(noMeio(i, centro), 0f, BARRA, entre(BARRA, altura(v), cresce),
                    mistura(porVir, voz, (luz - i).coerceIn(0f, 1f)))
            }
        }

        /** As barras correm para o meio e viram um ponto, de onde nasce o selo. Nada depois que chegaram. */
        fun juntando(t: Float, centro: Float, voz: Int, parado: Boolean, pincel: Pincel) {
            val p = suave(t / JUNTA_S)
            if (parado || p >= 1) return
            inteira().forEachIndexed { i, v ->
                pincel.barra(entre(noMeio(i, centro), centro, p), 0f, entre(BARRA, PONTO, p), entre(altura(v), PONTO, p), voz)
            }
        }

        /** O volume médio de cada trecho da gravação. Sem gravação (áudio reenviado), barras iguais. */
        private fun inteira(): FloatArray = resumo ?: FloatArray(QUANTAS) { i ->
            val de = i * barras.size / QUANTAS
            val ate = maxOf((i + 1) * barras.size / QUANTAS, de + 1)
            if (barras.isEmpty()) SEM_GRAVACAO else barras.subList(de, ate).average().toFloat()
        }.also { resumo = it }

        private fun posicao(i: Int) = i / (QUANTAS - 1f)

        private fun noMeio(i: Int, centro: Float) = centro + (i - (QUANTAS - 1) / 2f) * PASSO
    }

    /** O tempo da gravação: o dígito novo sobe para o lugar e o antigo sai por cima. */
    class Relogio {
        var novo = ""
            private set
        private var antes = ""
        private var mudouEm = 0L
        private var segundo = -1

        /** [agora] em ms. Mudou a quantidade de dígitos (9:59 → 10:00), troca sem animar. */
        fun acertar(segundos: Int, agora: Long) {
            if (segundos == segundo) return // chamado a cada quadro
            segundo = segundos
            val texto = "${segundos / 60}:${(segundos % 60).toString().padStart(2, '0')}"
            antes = if (texto.length == novo.length) novo else texto
            novo = texto
            mudouEm = agora
        }

        /** Começa outra gravação: o primeiro tempo entra sem animar. */
        fun limpar() { novo = ""; segundo = -1 }

        /** O dígito que está saindo da casa [i], ou null se ela não mudou. */
        fun saindo(i: Int): Char? = antes[i].takeIf { it != novo[i] }

        /** Progresso da troca, de 0 a 1. */
        fun troca(agora: Long): Float = curva((agora - mudouEm) / 420f)
    }
}
