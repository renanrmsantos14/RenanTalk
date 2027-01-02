package com.renantalk

import java.nio.ByteBuffer
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * Pacotes dos pedidos entre PC e celular (docs/features/microfone-pc/protocolo.md, "Controle"). Sem Android.
 * O lado do PC é `app/controle.py`; os dois conferem com `vetor-controle.txt`.
 */
object Controle {
    const val PORTA_CELULAR = 47801
    const val PC = 0
    const val CELULAR = 1
    const val OI = 1
    const val PEDIR = 2
    const val RECEBIDO = 3
    const val ACEITAR = 4
    const val RECUSAR = 5
    const val CANCELAR = 6
    const val PARAR = 7
    /** RECUSAR leva o motivo no lugar do nome: falta o VB-CABLE no PC. */
    const val SEM_CABO = "sem_cabo"

    private const val NONCE = 12
    private const val TAG = 16
    private const val FIXO = 1 + 1 + 16 + 4 // tipo, origem, id do pedido, sessão
    private const val NOME_MAX = 32 // bytes
    const val PACOTE_MAX = 4 + NONCE + FIXO + NOME_MAX + TAG
    private val MAGICO = "RTMC".toByteArray(Charsets.US_ASCII)
    private val sorteio = SecureRandom()

    class Mensagem(val tipo: Int, val origem: Int, val ident: ByteArray, val sessao: Long = 0, val nome: String = "")

    /** Onde o celular está. Leva a hora: o PC ignora um OI mais velho que o último, repetido por alguém na rede. */
    fun oi(nome: String, agoraS: Long) = Mensagem(OI, CELULAR, ByteArray(16), agoraS, nome)

    fun sortear(bytes: Int) = ByteArray(bytes).also(sorteio::nextBytes)

    /** Chave só dos pedidos: o nonce aleatório daqui nunca se encontra com o contado do áudio. */
    fun chave(chaveDoQr: ByteArray): ByteArray = Mac.getInstance("HmacSHA256").run {
        init(SecretKeySpec(chaveDoQr, "HmacSHA256"))
        doFinal("renantalk-controle".toByteArray(Charsets.US_ASCII))
    }

    /** "RTMC" | nonce | AES-256-GCM(mensagem) + tag. [chave] é a de [Controle.chave]. */
    fun montar(chave: ByteArray, m: Mensagem, nonce: ByteArray = sortear(NONCE)): ByteArray {
        val nome = cortar(m.nome)
        val corpo = ByteBuffer.allocate(FIXO + nome.size)
            .put(m.tipo.toByte()).put(m.origem.toByte()).put(m.ident).putInt(m.sessao.toInt()).put(nome).array()
        return MAGICO + nonce + cifra(Cipher.ENCRYPT_MODE, chave, nonce).doFinal(corpo)
    }

    fun ehControle(dados: ByteArray, tamanho: Int) = tamanho >= MAGICO.size && MAGICO.indices.all { dados[it] == MAGICO[it] }

    /** A mensagem do PC, ou null: chave errada, pacote estragado ou eco do próprio celular. */
    fun abrir(chave: ByteArray, dados: ByteArray, tamanho: Int = dados.size, de: Int = PC): Mensagem? {
        if (!ehControle(dados, tamanho) || tamanho !in PACOTE_MAX - NOME_MAX..PACOTE_MAX) return null
        return runCatching {
            val inicio = MAGICO.size + NONCE
            val corpo = cifra(Cipher.DECRYPT_MODE, chave, dados.copyOfRange(MAGICO.size, inicio))
                .doFinal(dados, inicio, tamanho - inicio)
            val b = ByteBuffer.wrap(corpo)
            val tipo = b.get().toInt()
            val origem = b.get().toInt()
            val ident = ByteArray(16).also { b.get(it) }
            val sessao = b.int.toLong() and 0xFFFFFFFFL
            val nome = Charsets.UTF_8.newDecoder().decode(b).toString() // estrito: nome que não é UTF-8 descarta o pacote
            if (origem != de || tipo !in OI..PARAR) null
            else Mensagem(tipo, origem, ident, sessao, nome.filter(::visivel))
        }.getOrNull()
    }

    /** Até 32 bytes, sem cortar letra ao meio. */
    private fun cortar(nome: String): ByteArray {
        var fim = 0
        var bytes = 0
        while (fim < nome.length) {
            val letra = nome.codePointAt(fim)
            val proximo = fim + Character.charCount(letra)
            bytes += nome.substring(fim, proximo).toByteArray(Charsets.UTF_8).size
            if (bytes > NOME_MAX) break
            fim = proximo
        }
        return nome.substring(0, fim).toByteArray(Charsets.UTF_8)
    }

    /** Fora controles e marcas invisíveis (quebra de linha, inversão de texto): o nome vai para a pergunta. */
    private fun visivel(c: Char) = c.category !in setOf(
        CharCategory.CONTROL, CharCategory.FORMAT, CharCategory.LINE_SEPARATOR, CharCategory.PARAGRAPH_SEPARATOR,
        CharCategory.PRIVATE_USE, CharCategory.UNASSIGNED)

    private fun cifra(modo: Int, chave: ByteArray, nonce: ByteArray) = Cipher.getInstance("AES/GCM/NoPadding").apply {
        init(modo, SecretKeySpec(chave, "AES"), GCMParameterSpec(TAG * 8, nonce))
        updateAAD(MAGICO)
    }
}
