package com.renantalk

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ShortcutInfo
import android.content.pm.ShortcutManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.drawable.Icon
import android.widget.Toast

/**
 * Atalhos de segurar o ícone do app: liga/desliga o "Microfone do PC" e desliga a acessibilidade.
 * Também é por aqui que o "Permitir" da pergunta do PC põe o app na frente antes de abrir o microfone.
 * Sem tela: faz a ação, avisa por toast e fecha.
 */
class AtalhoActivity : Activity() {
    // em onResume, não em onCreate: o Android só deixa abrir o microfone com o app de fato na frente
    override fun onResume() {
        super.onResume()
        when (intent?.action) {
            ACAO_MICROFONE -> microfone()
            ACAO_ACESSIBILIDADE -> acessibilidade()
            ACAO_PERMITIR -> Pedidos.permitir(this)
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
            MicProtocolo.Atalho.DESLIGAR -> { Pedidos.parar(); avisar("Microfone do PC desligado") }
            MicProtocolo.Atalho.LIGAR -> startActivity(Intent(this, PedidoActivity::class.java))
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
        const val ACAO_PERMITIR = "com.renantalk.PERMITIR_PEDIDO"
        private const val ACAO_MICROFONE = "com.renantalk.ATALHO_MICROFONE"
        private const val ACAO_ACESSIBILIDADE = "com.renantalk.ATALHO_ACESSIBILIDADE"
        private const val CINZA = 0xFF64748B.toInt()

        /**
         * Registra os atalhos do ícone, cada um com o estado atual no nome e no desenho.
         * Dinâmicos porque o pacote muda no build de teste (.dev) e porque o estado muda.
         */
        fun publicar(contexto: Context) {
            fun atalho(id: String, acao: String, nome: String, glifo: Int, ligado: Boolean) =
                ShortcutInfo.Builder(contexto, id)
                    .setShortLabel("$nome · ${if (ligado) "on" else "off"}")
                    .setIcon(icone(contexto, glifo, ligado))
                    .setIntent(Intent(contexto, AtalhoActivity::class.java).setAction(acao))
                    .build()
            runCatching {
                contexto.getSystemService(ShortcutManager::class.java)?.setDynamicShortcuts(listOf(
                    atalho("microfone-pc", ACAO_MICROFONE, "Mic PC", R.drawable.ic_mic, MicService.ligado),
                    atalho("acessibilidade", ACAO_ACESSIBILIDADE, "Acessib.", R.drawable.ic_acessibilidade, BolhaService.ligado),
                ))
            }
        }

        /** Círculo azul com o desenho quando ligado; cinza e riscado quando desligado. */
        private fun icone(contexto: Context, glifo: Int, ligado: Boolean): Icon {
            val lado = (48 * contexto.resources.displayMetrics.density).toInt()
            val inicio = lado / 4
            val fim = lado - inicio
            val bitmap = Bitmap.createBitmap(lado, lado, Bitmap.Config.ARGB_8888)
            val tela = Canvas(bitmap)
            val tinta = Paint(Paint.ANTI_ALIAS_FLAG)
            tinta.color = if (ligado) contexto.getColor(R.color.azul_atalho) else CINZA
            tela.drawCircle(lado / 2f, lado / 2f, lado / 2f, tinta)
            contexto.getDrawable(glifo)?.run {
                setBounds(inicio, inicio, fim, fim)
                draw(tela)
            }
            if (!ligado) {
                tinta.color = Color.WHITE
                tinta.strokeWidth = lado / 16f
                tinta.strokeCap = Paint.Cap.ROUND
                tela.drawLine(inicio.toFloat(), inicio.toFloat(), fim.toFloat(), fim.toFloat(), tinta)
            }
            return Icon.createWithBitmap(bitmap)
        }
    }
}
