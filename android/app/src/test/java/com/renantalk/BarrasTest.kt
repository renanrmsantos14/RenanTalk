package com.renantalk

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

/** As mesmas provas de barra/src/contas.rs: as duas barras têm de andar igual. */
class BarrasTest {
    private class Traco(val x: Float, val y: Float, val altura: Float, val cor: Int)

    private val voz = 0xFF5AA2FF.toInt()
    private val porVir = 0xFF3A404B.toInt()

    private fun tracos(desenhar: (Barras.Pincel) -> Unit) = buildList {
        desenhar { x, y, _, altura, cor -> add(Traco(x, y, altura, cor)) }
    }

    private fun gravou(segundos: Float, v: Float) = Barras.Gravacao().apply { ouvir(v); avancar(segundos) }

    @Test fun vozNormalDeixaFolgaESilencioEhBolinha() {
        assertEquals(0f, Barras.nivel(0f))
        assertTrue("chiado", Barras.ALTA * Barras.nivel(20f) < Barras.BARRA)
        assertTrue("voz baixa", Barras.ALTA * Barras.nivel(125f) > Barras.BARRA)
        assertTrue("voz normal", Barras.nivel(2500f) in 0.6f..0.8f)
        assertEquals(1f, Barras.nivel(20_000f))
    }

    @Test fun faixaCabeNaAreaEAVozEntraPelaDireita() {
        val g = Barras.Gravacao()
        fun faixa() = tracos { g.correndo(50f, 180f, voz, it) }
        assertTrue(faixa().all { it.altura == Barras.BARRA })
        g.ouvir(0.5f); g.avancar(1f)
        g.ouvir(1f); g.avancar(1.1f)
        val barras = faixa()
        assertEquals(16, barras.size)
        assertEquals(listOf(Barras.ALTA, Barras.ALTA / 2), barras.take(2).map { it.altura })
        assertTrue(barras.all { it.x - 2.5f >= 50f && it.x + 2.5f <= 180f })
        assertEquals("área estreita", 0, tracos { g.correndo(50f, 40f, voz, it) }.size)
    }

    @Test fun gravacaoSeAcendeESeJunta() {
        for (segundos in listOf(0f, 0.5f, 20f, 300f)) { // sem gravação, menos de 1 s, comum e no limite
            val g = gravou(segundos, 0.8f)
            fun acesas(t: Float) = tracos { g.escrevendo(t, 134f, porVir, voz, false, it) }.count { it.cor == voz }
            assertEquals(0, acesas(0f))
            assertTrue(acesas(Barras.ACENDE_S / 2) in 1 until Barras.QUANTAS)
            assertEquals(Barras.QUANTAS, acesas(Barras.ACENDE_S))
            val quase = tracos { g.juntando(Barras.JUNTA_S * 0.95f, 134f, voz, false, it) }
            assertEquals(Barras.QUANTAS, quase.size)
            assertTrue(quase.all { abs(it.x - 134f) < 2f && it.altura < 7f })
            assertEquals(0, tracos { g.juntando(Barras.JUNTA_S, 134f, voz, false, it) }.size)
        }
    }

    @Test fun seloNascePassaUmPoucoDoTamanhoERiscaOCerto() {
        assertEquals(0f, Barras.raioDoSelo(Barras.NASCE_S - 0.01f, false))
        assertTrue("sem quadro vazio", Barras.raioDoSelo(Barras.NASCE_S, false) > 0 && Barras.NASCE_S < Barras.JUNTA_S)
        val maior = (0..120).maxOf { Barras.raioDoSelo(it / 120f, false) }
        assertTrue("$maior", maior > Barras.SELO && maior < Barras.SELO + 1)
        fun pontas(t: Float, parado: Boolean) = buildList { Barras.riscarCerto(t, parado) { _, _, x, y -> add(x to y) } }
        assertEquals(0, pontas(0.2f, false).size)
        val (curta, longa) = pontas(1f, false)
        assertEquals(-1.4f, curta.first, 0.001f); assertEquals(3.6f, curta.second, 0.001f)
        assertEquals(5f, longa.first, 0.001f); assertEquals(-3.6f, longa.second, 0.001f)
        assertEquals(pontas(1f, false), pontas(0f, true))
    }

    @Test fun animacoesDesligadasFicamParadas() {
        val g = gravou(3f, 0.8f)
        fun cores(t: Float) = tracos { g.escrevendo(t, 134f, porVir, voz, true, it) }.map { it.cor }
        assertEquals(cores(0f), cores(0.9f))
        assertEquals(Barras.QUANTAS / 2, cores(0f).count { it == voz })
        assertEquals(0, tracos { g.juntando(0f, 134f, voz, true, it) }.size)
        assertEquals(Barras.SELO, Barras.raioDoSelo(0f, true))
    }

    @Test fun gravacaoNovaNaoMostraAAnterior() {
        val g = gravou(3f, 1f)
        g.limpar()
        assertTrue(tracos { g.correndo(50f, 180f, voz, it) }.all { it.altura == Barras.BARRA })
    }

    @Test fun relogioAnimaSoODigitoQueMudou() {
        val r = Barras.Relogio()
        r.acertar(9, 0)
        assertEquals("0:09", r.novo)
        r.acertar(10, 1000)
        assertEquals(listOf(null, null, '0', '9'), r.novo.indices.map { r.saindo(it) })
        assertEquals(0f, r.troca(1000))
        assertEquals(1f, r.troca(1420))
        r.acertar(599, 2000)
        r.acertar(600, 3000)
        assertEquals("10:00", r.novo)
        assertNull("mudou a quantidade de dígitos", r.saindo(0))
    }
}
