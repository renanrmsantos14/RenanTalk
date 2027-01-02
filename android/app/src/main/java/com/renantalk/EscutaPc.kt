package com.renantalk

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Handler
import android.os.Looper
import java.net.Inet4Address

/**
 * Enquanto a bolha está ligada e há PC pareado, ouve os pedidos do PC na porta 47801 e conta a ele onde o celular está
 * (OI): ao ligar, ao acender a tela, ao trocar de rede e ao parear. Nada roda entre um evento e outro.
 */
class EscutaPc(private val contexto: Context) {
    private val principal = Handler(Looper.getMainLooper())
    private val conexoes = contexto.getSystemService(ConnectivityManager::class.java)
    private var canal: Canal? = null // só a fila de Pedidos.naRede mexe
    private var ips = emptySet<String>()
    private val reabrirJa = Runnable { abrir(denovo = true) }

    private val telaAcendeu = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) = abrir(denovo = false)
    }

    private val wifi = object : ConnectivityManager.NetworkCallback() {
        // também chega por renovação de IPv6 ou de DNS: só a troca do IPv4 interessa
        override fun onLinkPropertiesChanged(rede: Network, dados: LinkProperties) {
            val novos = dados.linkAddresses.map { it.address }.filterIsInstance<Inet4Address>()
                .mapNotNull { it.hostAddress }.toSet()
            if (novos.isEmpty() || novos == ips) return
            ips = novos
            principal.removeCallbacks(reabrirJa)
            principal.postDelayed(reabrirJa, 500)
        }

        override fun onLost(rede: Network) { ips = emptySet() } // voltar para a mesma rede também manda OI
    }

    fun iniciar() {
        Pedidos.escutando(contexto)
        abrir(denovo = true)
        contexto.registerReceiver(telaAcendeu, IntentFilter(Intent.ACTION_SCREEN_ON))
        runCatching {
            conexoes.registerNetworkCallback(
                NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build(), wifi, principal)
        }
    }

    /** Abre o socket (ou reabre, se [denovo]) no pareamento atual e manda o OI. Sem pareamento, fica fechado. */
    fun abrir(denovo: Boolean) = Pedidos.naRede {
        if (denovo || canal?.aberto == false) { canal?.close(); canal = null }
        val atual = canal ?: MicProtocolo.ler(Cofre(contexto).lerMicrofone())
            ?.let { Canal(it, Controle.PORTA_CELULAR, Pedidos::chegou) }?.also { canal = it } ?: return@naRede
        atual.enviar(Controle.Mensagem(Controle.OI, Controle.CELULAR, ByteArray(16), nome = Pedidos.nomeDoCelular()))
    }

    fun fechar() {
        principal.removeCallbacks(reabrirJa)
        runCatching { contexto.unregisterReceiver(telaAcendeu) }
        runCatching { conexoes.unregisterNetworkCallback(wifi) }
        Pedidos.naRede { canal?.close(); canal = null }
    }
}
