package com.renantalk

import android.media.MediaCodec
import android.media.MediaFormat
import android.os.SystemClock
import java.io.ByteArrayOutputStream

/**
 * PCM 16 kHz mono 16 bits -> arquivo .flac, pelo codificador FLAC do aparelho (MediaCodec).
 * Qualquer falha devolve null e o envio segue em WAV, como antes.
 */
object Flac {
    private const val TIMEOUT_US = 10_000L
    private const val LIMITE_MS = 8_000L

    fun codificar(pcm: ByteArray): ByteArray? = try {
        executar(pcm)
    } catch (e: Throwable) {
        null
    }

    private fun executar(pcm: ByteArray): ByteArray? {
        if (pcm.size < 2) return null
        val formato = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_FLAC, Regras.TAXA, 1)
        val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_FLAC)
        try {
            codec.configure(formato, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            codec.start()
            val prazo = SystemClock.elapsedRealtime() + LIMITE_MS
            val info = MediaCodec.BufferInfo()
            val config = ByteArrayOutputStream()
            val quadros = ByteArrayOutputStream(pcm.size / 2)
            var enviado = 0
            var fimEnviado = false
            var fim = false
            while (!fim) {
                if (SystemClock.elapsedRealtime() > prazo) return null
                if (!fimEnviado) {
                    val i = codec.dequeueInputBuffer(TIMEOUT_US)
                    if (i >= 0) {
                        val buf = codec.getInputBuffer(i) ?: return null
                        buf.clear()
                        val n = minOf(buf.remaining(), pcm.size - enviado)
                        if (n > 0) buf.put(pcm, enviado, n)
                        val tempoUs = enviado / 2L * 1_000_000L / Regras.TAXA
                        enviado += n
                        fimEnviado = enviado >= pcm.size
                        codec.queueInputBuffer(i, 0, n, tempoUs, if (fimEnviado) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
                    }
                }
                val o = codec.dequeueOutputBuffer(info, TIMEOUT_US)
                when {
                    o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                        // alguns aparelhos entregam o cabeçalho só aqui, como csd-0
                        if (config.size() == 0) {
                            codec.outputFormat.getByteBuffer("csd-0")?.let { csd ->
                                val b = ByteArray(csd.remaining())
                                csd.duplicate().get(b)
                                config.write(b)
                            }
                        }
                    }
                    o >= 0 -> {
                        val buf = codec.getOutputBuffer(o)
                        if (buf != null && info.size > 0) {
                            val b = ByteArray(info.size)
                            buf.position(info.offset)
                            buf.limit(info.offset + info.size)
                            buf.get(b)
                            if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0) {
                                // o buffer de config vale mais que o csd-0: troca, para não juntar dois cabeçalhos
                                config.reset()
                                config.write(b)
                            } else quadros.write(b)
                        }
                        codec.releaseOutputBuffer(o, false)
                        if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) fim = true
                    }
                }
            }
            val cabeca = cabecalho(config.toByteArray()) ?: return null
            if (quadros.size() == 0) return null
            return cabeca + quadros.toByteArray()
        } finally {
            runCatching { codec.stop() }
            runCatching { codec.release() }
        }
    }

    /**
     * Cabeçalho do arquivo ("fLaC" + bloco STREAMINFO) a partir do CSD do codificador.
     * Aceita o CSD já com "fLaC" (e blocos de metadados), só o bloco com cabeçalho de 4 bytes (38)
     * ou só o STREAMINFO cru de 34 bytes. Qualquer outro tamanho: null (cai no WAV).
     */
    fun cabecalho(csd: ByteArray): ByteArray? {
        val marca = byteArrayOf('f'.code.toByte(), 'L'.code.toByte(), 'a'.code.toByte(), 'C'.code.toByte())
        return when {
            csd.size >= 42 && csd.copyOfRange(0, 4).contentEquals(marca) -> csd
            csd.size == 38 -> marca + csd
            csd.size == 34 -> marca + byteArrayOf(0x80.toByte(), 0, 0, 34) + csd // 0x80 = último bloco, tipo 0
            else -> null
        }
    }
}
