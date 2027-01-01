package com.renantalk

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import java.io.ByteArrayOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Grava PCM 16 kHz mono 16 bits em memória (nada vai para o disco) e informa o volume da voz.
 * Abrir e liberar o microfone leva centenas de ms, então tudo isso roda na thread "gravador":
 * comecar() e parar() voltam na hora e a animação da bolha não trava. A fila de uma thread só
 * garante que a gravação nova só abre o microfone depois que a anterior o liberou.
 */
class Gravador(
    /** RMS de cada 20 ms, na thread "gravador". */
    private val aoVolume: (Float) -> Unit,
    /** Thread principal: gravando há um tempo e só chega ruído (true), ou achou fala (false). */
    private val aoSemVoz: (Boolean) -> Unit,
    /** Chamado na thread principal quando o microfone não abre, só se a gravação ainda é a atual. */
    private val aoFalhar: (Throwable) -> Unit,
    /** Thread principal: o microfone abriu e já está gravando. */
    private val aoAbrir: () -> Unit,
    /** Thread principal: a gravação parou sozinha (true = limite de tempo; false = microfone perdido). */
    private val aoInterromper: (Boolean) -> Unit,
) {
    class Gravacao(val pcm: ByteArray, val duracaoS: Double)

    private class Sessao {
        @Volatile var gravando = true
        @Volatile var abriu = false
        val criada = SystemClock.elapsedRealtime()
        /** Conta só a partir do microfone aberto: soltar antes disso dá duração 0 (CURTO), não SILENCIO. */
        @Volatile var inicio = 0L
        val buffer = ByteArrayOutputStream(Regras.TAXA * 2 * 10)
        val leuTudo = CountDownLatch(1)
    }

    private var atual: Sessao? = null // só a thread principal mexe
    private val fila = Executors.newSingleThreadExecutor { Thread(it, "gravador") }
    private val principal = Handler(Looper.getMainLooper())

    /** Precisa da permissão RECORD_AUDIO (concedida na tela de configurações). */
    fun comecar() {
        if (atual != null) return
        val s = Sessao()
        atual = s
        fila.execute { gravar(s) }
    }

    /** Espera no máximo uma leitura (20 ms); liberar o microfone fica para a thread de gravação. */
    fun parar(): Gravacao {
        val s = atual ?: return Gravacao(ByteArray(0), 0.0)
        atual = null
        s.gravando = false
        // microfone ainda abrindo: não há o que esperar, a gravação volta vazia
        if (s.abriu) s.leuTudo.await(ESPERA_MS, TimeUnit.MILLISECONDS)
        val duracao = if (s.abriu) (SystemClock.elapsedRealtime() - s.inicio) / 1000.0 else 0.0
        return Gravacao(s.buffer.toByteArray(), duracao)
    }

    private fun gravar(s: Sessao) {
        if (!s.gravando) return // parada enquanto esperava a anterior liberar: nem abre o microfone
        val rec = runCatching { abrir() }.getOrElse { e ->
            // confere na thread principal: uma falha atrasada não pode derrubar a gravação seguinte
            principal.post { if (atual === s) aoFalhar(e) }
            return
        }
        s.inicio = SystemClock.elapsedRealtime()
        s.abriu = true
        Log.i("RenanTalk", "microfone abriu em ${s.inicio - s.criada} ms")
        principal.post { if (atual === s) aoAbrir() }
        var limite = false
        try {
            val amostras = ShortArray(Regras.TAXA / 50) // 20 ms
            val bytes = ByteArray(amostras.size * 2)
            val escuta = Regras.Escuta()
            while (s.gravando) {
                val n = rec.read(amostras, 0, amostras.size)
                if (n < 0) break // microfone perdido no meio da gravação: para de ler em vez de girar em falso
                if (n == 0) continue
                for (i in 0 until n) {
                    bytes[2 * i] = (amostras[i].toInt() and 0xFF).toByte()
                    bytes[2 * i + 1] = (amostras[i].toInt() shr 8).toByte()
                }
                s.buffer.write(bytes, 0, n * 2)
                aoVolume(Regras.rms(amostras, n))
                escuta.ouvir(amostras, n)?.let { semVoz -> principal.post { if (atual === s) aoSemVoz(semVoz) } }
                if (s.buffer.size() >= Regras.LIMITE_BYTES) { limite = true; break }
            }
        } finally {
            s.leuTudo.countDown()
            runCatching { rec.stop() } // microfone perdido: stop pode lançar
            rec.release()
        }
        // saiu do laço sem ninguém pedir: avisa (parar() zera atual antes, então não dispara ao soltar)
        if (s.gravando) principal.post { if (atual === s) aoInterromper(limite) }
    }

    fun fechar() {
        parar()
        fila.shutdown()
    }

    @SuppressLint("MissingPermission")
    private fun abrir(): AudioRecord {
        val minimo = AudioRecord.getMinBufferSize(Regras.TAXA, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val rec = AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION, Regras.TAXA,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(minimo, Regras.TAXA / 5 * 2),
        )
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            throw IllegalStateException("Microfone indisponível.")
        }
        // outro app com o microfone (ligação, gravador): startRecording falha ou não entra em gravação
        val comecou = runCatching { rec.startRecording() }.isSuccess && rec.recordingState == AudioRecord.RECORDSTATE_RECORDING
        if (!comecou) {
            rec.release()
            throw IllegalStateException("Microfone ocupado por outro app.")
        }
        return rec
    }

    private companion object {
        const val ESPERA_MS = 100L // folga sobre uma leitura de 20 ms
    }
}
