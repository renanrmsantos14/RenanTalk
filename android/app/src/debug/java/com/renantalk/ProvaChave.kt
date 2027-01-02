package com.renantalk

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.util.Log
import java.io.File

/**
 * Prova de UI (tools/ui-proof/roteiro.sh): a tela valida a chave na Groq antes de salvar, então a chave falsa
 * entra direto no cofre. `am broadcast -n com.renantalk.dev/com.renantalk.ProvaChave --es chave gsk_teste…`
 * Com `--ez sem_vocabulario true` esvazia o vocabulário (o app começa com os termos padrão).
 * Com `--es transcrever <wav>` (em files/) transcreve no próprio celular e escreve "prova offline: …" no log.
 * Com `--es ditar <wav>` dita esse áudio no campo em foco, como se a pessoa tivesse falado.
 * Com `--es esconder <pacote>` põe um app na lista "Apps sem a aba", como se a pílula tivesse sido solta no alvo.
 */
class ProvaChave : BroadcastReceiver() {
    override fun onReceive(contexto: Context, intent: Intent) {
        intent.getStringExtra("chave")?.let { Cofre(contexto).salvar(it) }
        if (intent.getBooleanExtra("sem_vocabulario", false)) Vocabulario(contexto).salvar(emptyList())
        intent.getStringExtra("transcrever")?.let { nome ->
            val pcm = audio(contexto, nome)
            val espera = goAsync()
            Thread {
                repeat(2) { // a 1ª carrega o modelo; a 2ª mostra a velocidade
                    val t0 = SystemClock.elapsedRealtime()
                    val texto = runCatching { Offline.transcrever(contexto, pcm, Vocabulario(contexto).ler()) }
                    Log.i("RenanTalk", "prova offline: ${SystemClock.elapsedRealtime() - t0} ms: " +
                        texto.getOrElse { "erro $it" })
                }
                espera.finish()
            }.start()
        }
        intent.getStringExtra("ditar")?.let { BolhaService.ditarAudio(audio(contexto, it)) }
        intent.getStringExtra("esconder")?.let { pacote ->
            val prefs = contexto.getSharedPreferences(BolhaService.PREFS, Context.MODE_PRIVATE)
            val antes = prefs.getStringSet(BolhaService.ESCONDIDOS, null) ?: emptySet()
            prefs.edit().putStringSet(BolhaService.ESCONDIDOS, antes + pacote).apply()
        }
    }

    /** PCM do WAV (cabeçalho de 44 bytes) em files/. */
    private fun audio(contexto: Context, nome: String) =
        File(contexto.filesDir, nome).readBytes().let { it.copyOfRange(44, it.size) }
}
