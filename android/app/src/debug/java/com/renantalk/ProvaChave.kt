package com.renantalk

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Prova de UI (tools/ui-proof/roteiro.sh): a tela valida a chave na Groq antes de salvar, então a chave falsa
 * entra direto no cofre. `am broadcast -n com.renantalk.dev/com.renantalk.ProvaChave --es chave gsk_teste…`
 * Com `--ez sem_vocabulario true` esvazia o vocabulário (o app começa com os termos padrão).
 */
class ProvaChave : BroadcastReceiver() {
    override fun onReceive(contexto: Context, intent: Intent) {
        intent.getStringExtra("chave")?.let { Cofre(contexto).salvar(it) }
        if (intent.getBooleanExtra("sem_vocabulario", false)) Vocabulario(contexto).salvar(emptyList())
    }
}
