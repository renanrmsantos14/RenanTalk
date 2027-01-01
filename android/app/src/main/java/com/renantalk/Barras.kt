package com.renantalk

import kotlin.math.pow

/**
 * As contas das barras da voz, sem nada de tela. Mesmas medidas e mesmo movimento da barra do PC (barra/src/contas.rs):
 * mudou lá, muda aqui. Posições e tamanhos em dp, tempos em segundos, y a partir do meio da cápsula.
 */
object Barras {
    const val PASSO = 8f // de uma barra à outra
    const val BARRA = 5f // largura; no silêncio a barra é uma bolinha desse tamanho
    const val ALTA = 30f // barra com o volume no máximo (32 numa barra de 46 no PC; aqui a cápsula tem 44)
    private const val CERTO_TRACO = 2.6f // grossura do ✓
    const val QUANTAS = 24 // barras que mostram a gravação no envio e que formam o ✓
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

        /** As barras saem do lugar e se juntam no ✓, em volta de [doCerto]. */
        fun virandoCerto(t: Float, centro: Float, doCerto: Float, voz: Int, certo: Int, parado: Boolean, pincel: Pincel) {
            inteira().forEachIndexed { i, v ->
                val u = posicao(i)
                val p = if (parado) 1f else suave((t - u * 0.12f) / 0.38f)
                // o ✓ tem dois traços: desce 7,1 e sobe 13,5
                val d = u * 20.6f
                val desce = d / 7.1f; val sobe = (d - 7.1f) / 13.5f
                val dx = if (d < 7.1f) entre(-7f, -2f, desce) else entre(-2f, 7f, sobe)
                val dy = if (d < 7.1f) entre(0.5f, 5.5f, desce) else entre(5.5f, -4.5f, sobe)
                pincel.barra(entre(noMeio(i, centro), doCerto + dx, p), dy * p, entre(BARRA, CERTO_TRACO, p),
                    entre(altura(v), CERTO_TRACO, p), mistura(voz, certo, p))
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
