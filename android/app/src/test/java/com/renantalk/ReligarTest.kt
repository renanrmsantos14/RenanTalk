package com.renantalk

import com.renantalk.Religar.Acao
import org.junit.Assert.assertEquals
import org.junit.Test

class ReligarTest {
    private val bolha = "com.renantalk/com.renantalk.BolhaService"
    private val outro = "com.outro/com.outro.Servico"

    @Test fun ligadaOuNuncaLigadaNaoFazNada() {
        assertEquals(Acao.NADA, Religar.decidir(1, 2, naLista = true, podeGravar = true))
        assertEquals(Acao.NADA, Religar.decidir(0, 2, naLista = false, podeGravar = true))
    }

    @Test fun desligadaNaMesmaInstalacaoFoiAPessoa() {
        assertEquals(Acao.NADA, Religar.decidir(2, 2, naLista = false, podeGravar = true))
    }

    @Test fun sumiuDepoisDeAtualizar() {
        assertEquals(Acao.RELIGAR, Religar.decidir(1, 2, naLista = false, podeGravar = true))
        assertEquals(Acao.AVISAR, Religar.decidir(1, 2, naLista = false, podeGravar = false))
    }

    @Test fun acrescentaSemMexerNosOutros() {
        assertEquals(bolha, Religar.comServico(null, bolha))
        assertEquals(bolha, Religar.comServico("", bolha))
        assertEquals("$outro:$bolha", Religar.comServico(outro, bolha))
        assertEquals("$bolha:$outro", Religar.comServico("$bolha:$outro", bolha))
    }
}
