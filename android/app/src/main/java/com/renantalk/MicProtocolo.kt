package com.renantalk

import java.nio.ByteBuffer
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** "Microfone do PC": pareamento, pacotes e confirmação (docs/features/microfone-pc/protocolo.md). Sem Android. */
object MicProtocolo {
    const val PORTA = 47800
    const val TAXA = 48000
    const val AMOSTRAS = 480 // 10 ms
    const val BYTES_BLOCO = AMOSTRAS * 2
    const val SEM_RESPOSTA_MS = 3000L
    private const val CABECALHO = 12
    private const val TAG = 16

    class Pareamento(val hosts: List<String>, val porta: Int, val chave: ByteArray)

    enum class Estado { NAO_PAREADO, DESLIGADO, CONECTANDO, CONECTADO, SEM_RESPOSTA }

    enum class Atalho { LIGAR, DESLIGAR, ABRIR_APP }

    /** O que o atalho do ícone faz: desliga se está ligado; liga só com PC pareado e microfone permitido. */
    fun atalho(ligado: Boolean, pareado: Boolean, permissao: Boolean): Atalho = when {
        ligado -> Atalho.DESLIGAR
        pareado && permissao -> Atalho.LIGAR
        else -> Atalho.ABRIR_APP
    }

    /**
     * Lê `renantalk://mic?h=<ip>[,<ip>]&p=<porta>&k=<chave>`; null se inválido. Só endereços da rede local:
     * um link qualquer não pode apontar o microfone para um servidor na internet.
     */
    fun ler(uri: String): Pareamento? {
        val prefixo = "renantalk://mic?"
        if (!uri.startsWith(prefixo)) return null
        val campos = uri.removePrefix(prefixo).split('&').associate { it.substringBefore('=') to it.substringAfter('=', "") }
        val hosts = campos["h"].orEmpty().replace("%2C", ",", ignoreCase = true).split(',').filter(::ipLocal).distinct()
        val porta = campos["p"]?.let { it.toIntOrNull() ?: return null } ?: PORTA
        val chave = runCatching { Base64.getUrlDecoder().decode(campos["k"].orEmpty()) }.getOrNull()
        if (hosts.isEmpty() || porta !in 1..65535 || chave == null || chave.size != 32) return null
        return Pareamento(hosts, porta, chave)
    }

    private fun ipLocal(ip: String): Boolean {
        val partes = ip.split('.')
        if (partes.size != 4 || partes.any { p -> p.length !in 1..3 || p.any { it !in '0'..'9' } }) return false
        val (a, b, c, d) = partes.map { it.toInt() }
        if (maxOf(a, b, c, d) > 255) return false
        return a == 10 || (a == 172 && b in 16..31) || (a == 192 && b == 168) || (a == 169 && b == 254)
    }

    /** Segundos Unix, sempre maior que a sessão anterior deste aparelho (o nonce nunca se repete). u32. */
    fun novaSessao(agoraS: Long, anterior: Long): Long = maxOf(agoraS, anterior + 1)

    /** "RTM1" | sessão | seq | AES-256-GCM(PCM) + tag. */
    fun pacote(chave: ByteArray, sessao: Long, seq: Int, pcm: ByteArray, tamanho: Int = pcm.size): ByteArray {
        val saida = ByteArray(CABECALHO + tamanho + TAG)
        cabecalho("RTM1", sessao, seq).copyInto(saida)
        cifra(Cipher.ENCRYPT_MODE, chave, sessao, 0, seq, saida).doFinal(pcm, 0, tamanho, saida, CABECALHO)
        return saida
    }

    /** Confere "RTMA" | sessão | seq | tag. Devolve o seq confirmado, ou null se não for desta sessão e chave. */
    fun confirmacao(chave: ByteArray, sessao: Long, dados: ByteArray, tamanho: Int = dados.size): Int? {
        if (tamanho != CABECALHO + TAG) return null
        val b = ByteBuffer.wrap(dados, 0, tamanho)
        val magica = ByteArray(4).also { b.get(it) }
        if (String(magica, Charsets.US_ASCII) != "RTMA" || b.int != sessao.toInt()) return null
        val seq = b.int
        return runCatching {
            cifra(Cipher.DECRYPT_MODE, chave, sessao, 1, seq, dados).doFinal(dados, CABECALHO, TAG)
            seq
        }.getOrNull()
    }

    /** Estado de um envio ligado; tempos em ms do mesmo relógio, [ultima] = 0 sem nenhuma confirmação. */
    fun estado(agora: Long, inicio: Long, ultima: Long): Estado = when {
        ultima == 0L -> if (agora - inicio < SEM_RESPOSTA_MS) Estado.CONECTANDO else Estado.SEM_RESPOSTA
        agora - ultima < SEM_RESPOSTA_MS -> Estado.CONECTADO
        else -> Estado.SEM_RESPOSTA
    }

    private fun cabecalho(magica: String, sessao: Long, seq: Int): ByteArray =
        ByteBuffer.allocate(CABECALHO).put(magica.toByteArray(Charsets.US_ASCII)).putInt(sessao.toInt()).putInt(seq).array()

    /** Nonce = sessão | 00 00 00 direção | seq; AAD = os 12 bytes do cabeçalho. */
    private fun cifra(modo: Int, chave: ByteArray, sessao: Long, direcao: Int, seq: Int, pacote: ByteArray): Cipher {
        val nonce = ByteBuffer.allocate(12).putInt(sessao.toInt()).putInt(direcao).putInt(seq).array()
        return Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(modo, SecretKeySpec(chave, "AES"), GCMParameterSpec(TAG * 8, nonce))
            updateAAD(pacote, 0, CABECALHO)
        }
    }
}
