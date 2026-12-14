package com.renantalk

import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/**
 * Atalho nas configurações rápidas: ligado, um toque desliga a acessibilidade do RenanTalk;
 * desligado, abre o RenanTalk com a explicação e o botão para ligar.
 */
class AcessibilidadeTile : TileService() {
    override fun onStartListening() = atualizar()

    override fun onClick() {
        if (BolhaService.ligado) {
            BolhaService.desligarAgora()
            atualizar()
            return
        }
        val intent = Intent(this, ConfigActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(ConfigActivity.EXTRA_EXPLICAR, true)
        if (Build.VERSION.SDK_INT >= 34)
            startActivityAndCollapse(PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
        else @Suppress("DEPRECATION") startActivityAndCollapse(intent)
    }

    private fun atualizar() {
        val tile = qsTile ?: return
        tile.state = if (BolhaService.ligado) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        tile.label = "RenanTalk"
        if (Build.VERSION.SDK_INT >= 29) tile.subtitle = if (BolhaService.ligado) "Ligado" else "Desligado"
        tile.updateTile()
    }
}
