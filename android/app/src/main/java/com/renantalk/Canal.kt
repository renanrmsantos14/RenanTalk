package com.renantalk

import java.io.Closeable
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.SocketAddress
import kotlin.concurrent.thread

/**
 * Socket dos pedidos com o PC pareado. A thread dorme dentro do `receive` até chegar um pacote: parado, não gasta nada.
 * [aoReceber] é chamado nessa thread, só com mensagem autêntica do PC.
 */
class Canal(
    val par: MicProtocolo.Pareamento,
    porta: Int = 0, // 0 = qualquer uma livre
    private val aoReceber: (Canal, Controle.Mensagem, SocketAddress) -> Unit,
) : Closeable {
    private val chave = Controle.chave(par.chave)
    private val socket = DatagramSocket(porta)
    val aberto get() = !socket.isClosed
    val porta: Int get() = socket.localPort

    init { thread(name = "pedidos-pc", isDaemon = true) { escutar() } }

    private fun escutar() {
        val pacote = DatagramPacket(ByteArray(Controle.PACOTE_MAX + 1), Controle.PACOTE_MAX + 1)
        var falhas = 0
        while (falhas < 5) { // rede quebrada: desiste, e a próxima troca de rede ou acender da tela reabre
            try {
                pacote.length = pacote.data.size
                socket.receive(pacote)
                falhas = 0
                Controle.abrir(chave, pacote.data, pacote.length)?.let { aoReceber(this, it, pacote.socketAddress) }
            } catch (_: IOException) {
                if (socket.isClosed) return
                falhas++
                Thread.sleep(200)
            }
        }
        socket.close()
    }

    /** Fora da thread principal. Com o canal já fechado (trocou de rede), sai por um socket avulso. */
    fun enviar(m: Controle.Mensagem, destinos: List<SocketAddress> = enderecos(par)) {
        if (aberto) mandar(socket, chave, m, destinos) else avulso(par, m, destinos)
    }

    override fun close() = socket.close()

    companion object {
        fun enderecos(par: MicProtocolo.Pareamento): List<SocketAddress> =
            par.hosts.map { InetSocketAddress(InetAddress.getByName(it), par.porta) }

        fun avulso(par: MicProtocolo.Pareamento, m: Controle.Mensagem, destinos: List<SocketAddress> = enderecos(par)) {
            runCatching { DatagramSocket().use { mandar(it, Controle.chave(par.chave), m, destinos) } }
        }

        private fun mandar(socket: DatagramSocket, chave: ByteArray, m: Controle.Mensagem, destinos: List<SocketAddress>) {
            val dados = Controle.montar(chave, m)
            // um endereço sem rota não impede os outros
            for (d in destinos) try { socket.send(DatagramPacket(dados, dados.size, d)) } catch (_: IOException) {}
        }
    }
}
