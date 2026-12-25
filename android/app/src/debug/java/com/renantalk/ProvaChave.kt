package com.renantalk

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Prova de UI (tools/ui-proof/roteiro.sh): a tela valida a chave na Groq antes de salvar, então a chave falsa
 * entra direto no cofre. `am broadcast -n com.renantalk.dev/com.renantalk.ProvaChave --es chave gsk_teste…`
 */
class ProvaChave : BroadcastReceiver() {
    override fun onReceive(contexto: Context, intent: Intent) {
        Cofre(contexto).salvar(intent.getStringExtra("chave").orEmpty())
    }
}
