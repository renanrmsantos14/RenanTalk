package com.renantalk

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** A janela da aba é maior que a pílula (folga da sombra): só o toque na pílula conta. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = CELULAR)
class IlhaToqueTest {
    @Test fun toqueNaFolgaNaoContaComoToqueNaAba() {
        val aba = IlhaView(RuntimeEnvironment.getApplication())
        aba.dimensionar(aba.pilulaL, aba.janelaA)
        aba.repousar()
        val meioX = aba.pilulaL / 2f; val meioY = aba.janelaA / 2f
        assertTrue(aba.tocouDentro(meioX, meioY))
        assertFalse("folga à esquerda", aba.tocouDentro(aba.margem / 3f, meioY))
        assertFalse("folga à direita", aba.tocouDentro(aba.pilulaL - aba.margem / 3f, meioY))
        assertFalse("folga em cima", aba.tocouDentro(meioX, aba.margem / 3f))
        assertFalse("folga embaixo", aba.tocouDentro(meioX, aba.janelaA - aba.margem / 3f))
    }
}
