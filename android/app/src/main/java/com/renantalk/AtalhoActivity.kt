package com.renantalk

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ShortcutInfo
import android.content.pm.ShortcutManager
import android.graphics.drawable.Icon
import android.widget.Toast

/**
 * Atalhos de segurar o ícone do app: liga/desliga o "Microfone do PC" e desliga a acessibilidade.
 * Sem tela: faz a ação, avisa por toast e fecha.
 */
class AtalhoActivity : Activity() {
    // em onResume, não em onCreate: o Android só deixa abrir o microfone com o app de fato na frente
    override fun onResume() {
        super.onResume()
        when (intent?.action) {
            ACAO_MICROFONE -> microfone()
            ACAO_ACESSIBILIDADE -> acessibilidade()
        }
        finish()
    }

    private fun microfone() {
        val acao = MicProtocolo.atalho(
            ligado = MicService.ligado,
            pareado = Cofre(this).lerMicrofone().isNotEmpty(),
            permissao = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED,
        )
        when (acao) {
            MicProtocolo.Atalho.DESLIGAR -> { MicService.desligar(this); avisar("Microfone do PC desligado") }
            MicProtocolo.Atalho.LIGAR -> { MicService.ligar(this); avisar("Ligando o microfone do PC…") }
            // falta parear ou permitir o microfone: a tela do app resolve
            MicProtocolo.Atalho.ABRIR_APP -> startActivity(
                Intent(this, ConfigActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    .putExtra(ConfigActivity.EXTRA_LIGAR_MICROFONE, true))
        }
    }

    private fun acessibilidade() {
        if (BolhaService.ligado) {
            BolhaService.desligarAgora()
            avisar("Acessibilidade do RenanTalk desligada")
        } else avisar("A acessibilidade do RenanTalk já está desligada")
    }

    private fun avisar(texto: String) = Toast.makeText(applicationContext, texto, Toast.LENGTH_SHORT).show()

    companion object {
        private const val ACAO_MICROFONE = "com.renantalk.ATALHO_MICROFONE"
        private const val ACAO_ACESSIBILIDADE = "com.renantalk.ATALHO_ACESSIBILIDADE"

        /** Registra os atalhos do ícone. Dinâmicos porque o pacote muda no build de teste (.dev). */
        fun publicar(contexto: Context) {
            fun atalho(id: String, acao: String, rotulo: String) = ShortcutInfo.Builder(contexto, id)
                .setShortLabel(rotulo)
                .setIcon(Icon.createWithResource(contexto, R.mipmap.ic_launcher))
                .setIntent(Intent(contexto, AtalhoActivity::class.java).setAction(acao))
                .build()
            runCatching {
                contexto.getSystemService(ShortcutManager::class.java)?.setDynamicShortcuts(listOf(
                    atalho("microfone-pc", ACAO_MICROFONE, "Microfone do PC"),
                    atalho("acessibilidade", ACAO_ACESSIBILIDADE, "Desligar acessibilidade"),
                ))
            }
        }
    }
}
