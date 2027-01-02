package com.renantalk

import com.renantalk.MesaCelular.Evento
import com.renantalk.MesaCelular.Fase
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MesaCelularTest {
    private class Envio(val tipo: Int, val ident: ByteArray, val sessao: Long)

    private val envios = mutableListOf<Envio>()
    private val eventos = mutableListOf<Evento>()
    private var agora = 1000L
    private var meuId = ByteArray(16) { 7 }
    private val idPc = ByteArray(16) { 9 }
    private val mesa = MesaCelular({ t, i, s, _ -> envios += Envio(t, i, s) }, { e, _ -> eventos += e }, { agora }, { meuId })

    private val tipos get() = envios.map { it.tipo }
    private fun chega(tipo: Int, ident: ByteArray = meuId, sessao: Long = 0, nome: String = "") =
        mesa.receber(Controle.Mensagem(tipo, Controle.PC, ident, sessao, nome))

    /** Anda o relógio em passos de 250 ms, como o app. */
    private fun passar(ms: Long) = repeat((ms / 250).toInt()) { agora += 250; mesa.proximoPasso?.let { if (it <= 250) mesa.passo() } }

    // ---------- ligar pelo celular ----------

    @Test fun pcAceita() {
        mesa.pedir(50)
        assertEquals(listOf(Evento.ESPERA), eventos)
        chega(Controle.RECEBIDO)
        passar(5000)
        assertEquals("depois do RECEBIDO não repete", listOf(Controle.PEDIR), tipos)
        assertFalse(mesa.liberada)
        chega(Controle.ACEITAR, sessao = 50)
        assertEquals(Evento.ABRIR, eventos.last())
        assertEquals(50L, mesa.sessao)
        mesa.confirmada()
        assertEquals(Fase.LIGADO, mesa.fase)
        assertEquals("quem aceitou foi o PC: nada de ACEITAR", listOf(Controle.PEDIR), tipos)
    }

    @Test fun pedirRepeteACadaSegundoAteOPcVer() {
        mesa.pedir(50)
        passar(2750)
        assertEquals(List(3) { Controle.PEDIR }, tipos)
        assertTrue(envios.all { it.ident.contentEquals(meuId) && it.sessao == 50L })
    }

    @Test fun pcRecusa() {
        mesa.pedir(50)
        chega(Controle.RECEBIDO)
        chega(Controle.RECUSAR)
        assertEquals(listOf(Evento.ESPERA, Evento.RECUSADO), eventos)
        assertEquals(Fase.LIVRE, mesa.fase)
        chega(Controle.ACEITAR, sessao = 50)
        assertEquals("resposta atrasada não abre nada", Fase.LIVRE, mesa.fase)
    }

    @Test fun pcSemCabo() {
        mesa.pedir(50)
        chega(Controle.RECUSAR, nome = Controle.SEM_CABO)
        assertEquals(Evento.SEM_CABO, eventos.last())
    }

    @Test fun cancelarAvisaOPc() {
        mesa.pedir(50)
        envios.clear()
        mesa.parar()
        assertEquals(List(3) { Controle.CANCELAR }, tipos)
        assertEquals(50L, envios[0].sessao)
        assertEquals(Evento.ENCERREI, eventos.last())
        assertNull(mesa.proximoPasso)
    }

    @Test fun pedidoExpiraEm30s() {
        mesa.pedir(50)
        chega(Controle.RECEBIDO)
        passar(29_750)
        assertEquals(Fase.PEDINDO, mesa.fase)
        passar(250)
        assertEquals(Evento.EXPIROU, eventos.last())
        assertEquals(Controle.CANCELAR, tipos.last())
    }

    @Test fun pcAntigoTransmiteDepoisDe3s() {
        mesa.pedir(50)
        passar(2750)
        assertFalse(mesa.liberada)
        passar(250)
        assertEquals(listOf(Evento.ESPERA, Evento.ABRIR), eventos)
        assertEquals(50L, mesa.sessao)
        assertNull("sem prazo: o PC pode estar perguntando ao ouvir a voz", mesa.proximoPasso)
        passar(120_000)
        assertTrue(mesa.liberada)
    }

    /** O pedido se perdeu, o PC perguntou ao ouvir a voz (id dele, sessão nossa) e a resposta foi não. */
    @Test fun recusaPelaVozDesliga() {
        mesa.pedir(50)
        passar(3000)
        chega(Controle.RECUSAR, idPc, sessao = 49)
        assertTrue(mesa.liberada)
        chega(Controle.RECUSAR, idPc, sessao = 50, nome = Controle.SEM_CABO)
        assertEquals(Evento.SEM_CABO, eventos.last())
    }

    @Test fun respostaDeOutroPedidoNaoVale() {
        mesa.pedir(50)
        chega(Controle.RECEBIDO, idPc)
        chega(Controle.ACEITAR, idPc, sessao = 50)
        chega(Controle.RECUSAR, idPc)
        assertEquals(Fase.PEDINDO, mesa.fase)
        passar(1000)
        assertEquals("o RECEBIDO alheio não para a repetição", 2, envios.size)
    }

    // ---------- o PC pede ----------

    @Test fun recebidoSoComAPerguntaVisivel() {
        chega(Controle.PEDIR, idPc, nome = "PC")
        assertEquals(listOf(Evento.PERGUNTA), eventos)
        assertEquals("PC", mesa.nome)
        assertTrue(envios.isEmpty())
        chega(Controle.PEDIR, idPc, nome = "PC")
        assertEquals("ainda não apareceu: tenta mostrar de novo", 2, eventos.size)
        mesa.visivel()
        mesa.visivel()
        assertEquals(listOf(Controle.RECEBIDO), tipos)
        chega(Controle.PEDIR, idPc, nome = "PC")
        assertEquals("o RECEBIDO se perdeu", listOf(Controle.RECEBIDO, Controle.RECEBIDO), tipos)
        assertEquals("sem segunda pergunta", 2, eventos.size)
    }

    private fun perguntando() { chega(Controle.PEDIR, idPc, nome = "PC"); mesa.visivel(); envios.clear() }

    @Test fun permitirRepeteAteAVozChegar() {
        perguntando()
        mesa.permitir(60)
        assertEquals(Evento.ABRIR, eventos.last())
        passar(1000)
        assertEquals(List(3) { Controle.ACEITAR }, tipos)
        assertArrayEquals(idPc, envios[0].ident)
        assertEquals(60L, envios[0].sessao)
        mesa.confirmada()
        passar(2000)
        assertEquals(3, envios.size)
        assertEquals(Evento.LIGADO, eventos.last())
    }

    // ---------- o PC não confirma a voz ----------

    private fun desligouPorFaltaDoPc(sessao: Long) {
        assertEquals(Evento.SEM_PC, eventos.last())
        assertEquals(List(3) { Controle.PARAR }, tipos.takeLast(3))
        assertEquals(sessao, envios.last().sessao)
        assertEquals(Fase.LIVRE, mesa.fase)
        assertNull(mesa.proximoPasso)
    }

    @Test fun permitidoNoCelularESemVozDesligaEm10s() {
        perguntando()
        mesa.permitir(60)
        passar(9_750)
        assertTrue(mesa.liberada)
        passar(250)
        desligouPorFaltaDoPc(60)
    }

    @Test fun permitidoNoPcESemVozDesligaEm10s() {
        mesa.pedir(50)
        chega(Controle.RECEBIDO)
        passar(20_000) // a pessoa demorou a responder: os 10 s contam do sim
        chega(Controle.ACEITAR, sessao = 50)
        passar(9_750)
        assertTrue(mesa.liberada)
        passar(250)
        desligouPorFaltaDoPc(50)
    }

    @Test fun sessentaSegundosSemConfirmacaoDesligam() {
        ligado()
        passar(59_750)
        assertEquals(Fase.LIGADO, mesa.fase)
        passar(250)
        desligouPorFaltaDoPc(50)
    }

    @Test fun quedaCurtaDeWifiNaoDerruba() {
        ligado()
        repeat(3) {
            passar(59_000)
            mesa.confirmada()
        }
        assertEquals(Fase.LIGADO, mesa.fase)
        assertEquals("o prazo recomeça inteiro", MesaCelular.VOLTA_MS, mesa.proximoPasso)
        assertEquals("avisa que ligou uma vez só", 1, eventos.count { it == Evento.LIGADO })
        assertTrue(envios.isEmpty())
    }

    @Test fun recusar() {
        perguntando()
        mesa.parar()
        assertEquals(List(3) { Controle.RECUSAR }, tipos)
        mesa.permitir(60)
        assertFalse("toque atrasado não abre", mesa.liberada)
    }

    @Test fun pcCancela() {
        perguntando()
        chega(Controle.CANCELAR)
        assertEquals("outro id", Fase.PERGUNTANDO, mesa.fase)
        chega(Controle.CANCELAR, idPc)
        assertEquals(Evento.CANCELADO, eventos.last())
    }

    @Test fun pcCancelaEnquantoOAceitarViaja() {
        perguntando()
        mesa.permitir(60)
        chega(Controle.CANCELAR, idPc)
        assertEquals(Evento.CANCELADO, eventos.last())
        assertFalse(mesa.liberada)
    }

    @Test fun perguntaExpiraEm30s() {
        perguntando()
        passar(30_000)
        assertEquals(Evento.EXPIROU, eventos.last())
        assertEquals(listOf(Controle.RECUSAR), tipos)
    }

    @Test fun idRepetidoNaoPerguntaDeNovo() {
        perguntando()
        mesa.parar()
        eventos.clear()
        chega(Controle.PEDIR, idPc, nome = "PC")
        assertTrue(eventos.isEmpty())
        assertEquals(Fase.LIVRE, mesa.fase)
    }

    /** O que volta do disco depois de o processo morrer. */
    @Test fun pedidoLembradoNaoPergunta() {
        mesa.lembrar(listOf(idPc))
        chega(Controle.PEDIR, idPc, nome = "PC")
        assertTrue(eventos.isEmpty())
        assertEquals(Fase.LIVRE, mesa.fase)
    }

    @Test fun lembraOsUltimos64() {
        val ids = (0..64).map { ByteArray(16) { _ -> it.toByte() } }
        mesa.lembrar(ids)
        assertEquals(64, mesa.vistos.size)
        assertTrue("o mais velho saiu", mesa.novo(ids[0]))
        assertFalse(mesa.novo(ids[1]))
    }

    /** O PC reiniciou com a pergunta na tela: o pedido novo também precisa do RECEBIDO. */
    @Test fun pedidoNovoComAPerguntaNaTela() {
        perguntando()
        val outro = ByteArray(16) { 5 }
        chega(Controle.PEDIR, outro, nome = "PC")
        mesa.visivel()
        assertEquals(listOf(Controle.RECEBIDO), tipos)
        assertArrayEquals(outro, envios[0].ident)
    }

    // ---------- o PC repete: ACEITAR até a voz chegar; RECUSAR, CANCELAR e PARAR três vezes ----------

    private val idNovo = ByteArray(16) { 8 }

    @Test fun aceitarRepetidoAbreUmaVezSo() {
        mesa.pedir(50)
        repeat(3) { chega(Controle.ACEITAR, sessao = 50) }
        mesa.confirmada()
        chega(Controle.ACEITAR, sessao = 50)
        assertEquals(listOf(Evento.ESPERA, Evento.ABRIR, Evento.LIGADO), eventos)
        assertEquals(Fase.LIGADO, mesa.fase)
        mesa.parar()
        meuId = idNovo
        mesa.pedir(51)
        chega(Controle.ACEITAR, ByteArray(16) { 7 }, sessao = 50)
        assertFalse("o sim do pedido anterior não vale para o novo", mesa.liberada)
    }

    @Test fun recusarRepetidoAvisaUmaVezENaoDerrubaONovo() {
        mesa.pedir(50)
        val velho = meuId
        repeat(3) { chega(Controle.RECUSAR, velho, sessao = 50) }
        assertEquals(listOf(Evento.ESPERA, Evento.RECUSADO), eventos)
        meuId = idNovo
        mesa.pedir(51)
        chega(Controle.RECUSAR, velho, sessao = 50)
        assertEquals(Fase.PEDINDO, mesa.fase)
        chega(Controle.ACEITAR, idNovo, sessao = 51)
        chega(Controle.RECUSAR, velho, sessao = 50)
        assertTrue(mesa.liberada)
    }

    @Test fun cancelarRepetidoAvisaUmaVezENaoDerrubaONovo() {
        perguntando()
        repeat(3) { chega(Controle.CANCELAR, idPc) }
        assertEquals(1, eventos.count { it == Evento.CANCELADO })
        chega(Controle.PEDIR, idNovo, nome = "PC")
        chega(Controle.CANCELAR, idPc)
        assertEquals(Fase.PERGUNTANDO, mesa.fase)
    }

    @Test fun pararRepetidoNaoDerrubaONovo() {
        ligado()
        repeat(3) { chega(Controle.PARAR, sessao = 50) }
        assertEquals(1, eventos.count { it == Evento.DESLIGADO })
        meuId = idNovo
        mesa.pedir(51)
        chega(Controle.PARAR, ByteArray(16) { 7 }, sessao = 50)
        assertEquals(Fase.PEDINDO, mesa.fase)
        chega(Controle.ACEITAR, idNovo, sessao = 51)
        chega(Controle.PARAR, ByteArray(16) { 7 }, sessao = 50)
        assertTrue(mesa.liberada)
    }

    // ---------- os dois juntos ----------

    @Test fun osDoisPedemJuntosValeODoCelular() {
        mesa.pedir(50)
        chega(Controle.PEDIR, idPc)
        assertEquals("sem pergunta e sem resposta ao do PC", listOf(Evento.ESPERA), eventos)
        assertEquals(listOf(Controle.PEDIR), tipos)
        chega(Controle.ACEITAR, sessao = 50)
        assertEquals(Evento.ABRIR, eventos.last())
    }

    @Test fun ligarComAPerguntaNaTelaPermite() {
        perguntando()
        mesa.pedir(60)
        assertEquals(listOf(Controle.ACEITAR), tipos)
        assertArrayEquals(idPc, envios[0].ident)
        assertEquals(Evento.ABRIR, eventos.last())
    }

    @Test fun pcPedeComAVozJaIndo() {
        mesa.pedir(50)
        chega(Controle.ACEITAR, sessao = 50)
        mesa.confirmada()
        envios.clear()
        chega(Controle.PEDIR, idPc)
        assertEquals(listOf(Controle.ACEITAR), tipos)
        assertArrayEquals(idPc, envios[0].ident)
        assertEquals(50L, envios[0].sessao)
        assertEquals(Fase.LIGADO, mesa.fase)
        chega(Controle.PEDIR, idPc)
        assertEquals("a resposta pode ter se perdido", 2, envios.size)
        mesa.parar()
        chega(Controle.PEDIR, idPc)
        assertEquals("já respondido: não vira pergunta", Fase.LIVRE, mesa.fase)
    }

    // ---------- parar ----------

    private fun ligado() {
        mesa.pedir(50)
        chega(Controle.ACEITAR, sessao = 50)
        mesa.confirmada()
        envios.clear()
    }

    @Test fun pararNoCelular() {
        ligado()
        mesa.parar()
        assertEquals(List(3) { Controle.PARAR }, tipos)
        assertEquals(50L, envios[0].sessao)
        mesa.parar()
        assertEquals("parado não manda nada", 3, envios.size)
    }

    @Test fun pararNoPc() {
        ligado()
        chega(Controle.PARAR, ByteArray(16), sessao = 49)
        chega(Controle.PARAR, ByteArray(16), sessao = 0)
        assertEquals("outra sessão", Fase.LIGADO, mesa.fase)
        chega(Controle.PARAR, ByteArray(16), sessao = 50)
        assertEquals(Evento.DESLIGADO, eventos.last())
        assertTrue("não devolve PARAR", envios.isEmpty())
        chega(Controle.PARAR, ByteArray(16), sessao = 50)
        assertEquals("repetido não avisa de novo", 1, eventos.count { it == Evento.DESLIGADO })
    }

    @Test fun depoisDePararPedeDeNovo() {
        ligado()
        mesa.parar()
        mesa.pedir(51)
        assertEquals(Fase.PEDINDO, mesa.fase)
        assertEquals(51L, envios.last().sessao)
    }
}
