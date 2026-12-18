package com.renantalk

import java.io.File
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MicProtocoloTest {
    // o Gradle roda os testes em android/app; o mesmo arquivo serve para conferir o PC
    private val vetor = File("../../docs/features/microfone-pc/vetor.txt").readLines()
        .filter { '=' in it && !it.startsWith("#") }.associate { it.substringBefore('=') to it.substringAfter('=') }

    private fun hex(s: String) = ByteArray(s.length / 2) { s.substring(2 * it, 2 * it + 2).toInt(16).toByte() }
    private val chave = hex(vetor.getValue("chave"))
    private val sessao = vetor.getValue("sessao").toLong()
    private val seq = vetor.getValue("seq").toInt()
    private val k = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"

    @Test fun pacoteBateComOVetor() = assertArrayEquals(
        hex(vetor.getValue("pacote")), MicProtocolo.pacote(chave, sessao, seq, hex(vetor.getValue("pcm"))))

    @Test fun confirmacaoDoVetor() {
        val ack = hex(vetor.getValue("confirmacao"))
        assertEquals(seq, MicProtocolo.confirmacao(chave, sessao, ack))
        assertNull(MicProtocolo.confirmacao(chave, sessao + 1, ack))
        assertNull(MicProtocolo.confirmacao(ByteArray(32), sessao, ack))
        assertNull(MicProtocolo.confirmacao(chave, sessao, ack, ack.size - 1))
        ack[11] = (ack[11] + 1).toByte() // seq adulterado: a tag não confere
        assertNull(MicProtocolo.confirmacao(chave, sessao, ack))
    }

    @Test fun lePareamento() {
        val p = MicProtocolo.ler("renantalk://mic?h=192.168.0.10,10.0.0.2&p=5000&k=$k")!!
        assertEquals(listOf("192.168.0.10", "10.0.0.2"), p.hosts)
        assertEquals(5000, p.porta)
        assertArrayEquals(chave, p.chave)
        assertEquals(MicProtocolo.PORTA, MicProtocolo.ler("renantalk://mic?h=172.20.1.1&k=$k")!!.porta)
    }

    @Test fun recusaPareamentoInvalido() {
        listOf(
            "", "https://mic?h=192.168.0.10&k=$k", "renantalk://mic?h=8.8.8.8&k=$k", "renantalk://mic?h=pc.local&k=$k",
            "renantalk://mic?h=192.168.0.999&k=$k", "renantalk://mic?h=192.168.0.10&k=curta",
            "renantalk://mic?h=192.168.0.10&p=0&k=$k", "renantalk://mic?h=192.168.0.10",
        ).forEach { assertNull(it, MicProtocolo.ler(it)) }
    }

    @Test fun sessaoSempreCresce() {
        assertEquals(100L, MicProtocolo.novaSessao(100, 0))
        assertEquals(201L, MicProtocolo.novaSessao(100, 200))
    }

    @Test fun estadoDoEnvio() {
        assertEquals(MicProtocolo.Estado.CONECTANDO, MicProtocolo.estado(2999, 0, 0))
        assertEquals(MicProtocolo.Estado.SEM_RESPOSTA, MicProtocolo.estado(3000, 0, 0))
        assertEquals(MicProtocolo.Estado.CONECTADO, MicProtocolo.estado(5000, 0, 4000))
        assertEquals(MicProtocolo.Estado.SEM_RESPOSTA, MicProtocolo.estado(7000, 0, 4000))
    }

    @Test fun atalhoDoIcone() {
        assertEquals(MicProtocolo.Atalho.DESLIGAR, MicProtocolo.atalho(ligado = true, pareado = true, permissao = true))
        assertEquals(MicProtocolo.Atalho.LIGAR, MicProtocolo.atalho(ligado = false, pareado = true, permissao = true))
        assertEquals(MicProtocolo.Atalho.ABRIR_APP, MicProtocolo.atalho(ligado = false, pareado = false, permissao = true))
        assertEquals(MicProtocolo.Atalho.ABRIR_APP, MicProtocolo.atalho(ligado = false, pareado = true, permissao = false))
    }
}
