package com.renantalk

import java.io.File
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class ControleTest {
    // o mesmo arquivo é lido pelos testes do PC
    private val vetor = File("../../docs/features/microfone-pc/vetor-controle.txt").readLines()
        .filter { '=' in it && !it.startsWith("#") }.associate { it.substringBefore('=') to it.substringAfter('=') }

    private fun hex(s: String) = ByteArray(s.length / 2) { s.substring(2 * it, 2 * it + 2).toInt(16).toByte() }
    private fun campo(nome: String) = hex(vetor.getValue(nome))
    private val chave = Controle.chave(campo("chave_qr"))
    private val ident = campo("ident")

    @Test fun chaveBateComOVetor() = assertArrayEquals(campo("chave_controle"), chave)

    @Test fun pacoteBateComOVetor() = assertArrayEquals(campo("pacote"), Controle.montar(chave,
        Controle.Mensagem(vetor.getValue("tipo").toInt(), vetor.getValue("origem").toInt(), ident,
            vetor.getValue("sessao").toLong(), vetor.getValue("nome")), campo("nonce")))

    @Test fun abreOVetor() {
        val m = Controle.abrir(chave, campo("pacote"), de = Controle.CELULAR)!!
        assertEquals(Controle.PEDIR, m.tipo)
        assertArrayEquals(ident, m.ident)
        assertEquals(1_800_000_000L, m.sessao)
        assertEquals("Celular do João", m.nome)
    }

    @Test fun recusaOQueNaoEDoPc() {
        val pacote = campo("pacote")
        assertNull("eco do próprio celular", Controle.abrir(chave, pacote))
        assertNull("chave errada", Controle.abrir(ByteArray(32), pacote, de = Controle.CELULAR))
        assertNull("cortado", Controle.abrir(chave, pacote, pacote.size - 1, de = Controle.CELULAR))
        assertNull("vazio", Controle.abrir(chave, ByteArray(0)))
        pacote[20] = (pacote[20] + 1).toByte()
        assertNull("adulterado", Controle.abrir(chave, pacote, de = Controle.CELULAR))
        assertNull("tipo desconhecido", Controle.abrir(chave, doPc(tipo = 9)))
    }

    private fun doPc(tipo: Int = Controle.PEDIR, nome: String = "", sessao: Long = 0) =
        Controle.montar(chave, Controle.Mensagem(tipo, Controle.PC, ident, sessao, nome))

    @Test fun nomeLongoNaoCortaLetra() {
        assertEquals("a" + "ç".repeat(15), Controle.abrir(chave, doPc(nome = "a" + "ç".repeat(40)))!!.nome)
        assertEquals("😀".repeat(8), Controle.abrir(chave, doPc(nome = "😀".repeat(20)))!!.nome)
    }

    @Test fun nomeSemMarcasInvisiveis() =
        assertEquals("PC da sala", Controle.abrir(chave, doPc(nome = "PC\n da\u202E sala"))!!.nome)

    @Test fun sessaoU32() = assertEquals(0xFFFFFFF0L, Controle.abrir(chave, doPc(sessao = 0xFFFFFFF0L))!!.sessao)

    @Test fun oiLevaAHora() {
        val oi = Controle.abrir(chave, Controle.montar(chave, Controle.oi("Celular", 1_798_900_000)), de = Controle.CELULAR)!!
        assertEquals(Controle.OI, oi.tipo)
        assertEquals(1_798_900_000L, oi.sessao)
        assertEquals("Celular", oi.nome)
    }

    @Test fun nonceMudaACadaPacote() = assertNotNull(Controle.abrir(chave, doPc().also { a ->
        assertEquals(false, a.contentEquals(doPc()))
    }))

    /** Ida e volta por UDP de verdade, na própria máquina. */
    @Test fun canalRecebeERespondePeloMesmoSocket() {
        val local = InetAddress.getByName("127.0.0.1")
        DatagramSocket(0, local).use { pc ->
            pc.soTimeout = 5000
            val chegou = LinkedBlockingQueue<Controle.Mensagem>()
            val par = MicProtocolo.Pareamento(listOf("127.0.0.1"), pc.localPort, campo("chave_qr"))
            Canal(par) { canal, m, de ->
                chegou.add(m)
                canal.enviar(Controle.Mensagem(Controle.RECEBIDO, Controle.CELULAR, m.ident), listOf(de))
            }.use { canal ->
                val celular = InetSocketAddress(local, canal.porta)
                pc.send(DatagramPacket(ByteArray(50), 50, celular)) // lixo é ignorado
                val pedido = doPc(nome = "PC")
                pc.send(DatagramPacket(pedido, pedido.size, celular))
                assertEquals("PC", chegou.poll(5, TimeUnit.SECONDS)!!.nome)
                val volta = DatagramPacket(ByteArray(200), 200)
                pc.receive(volta)
                assertEquals(canal.porta, volta.port)
                assertEquals(Controle.RECEBIDO, Controle.abrir(chave, volta.data, volta.length, Controle.CELULAR)!!.tipo)

                canal.close()
                canal.enviar(Controle.Mensagem(Controle.PARAR, Controle.CELULAR, ident, 7)) // fechado: sai avulso
                volta.length = 200
                pc.receive(volta)
                assertEquals(7L, Controle.abrir(chave, volta.data, volta.length, Controle.CELULAR)!!.sessao)
            }
        }
    }
}
