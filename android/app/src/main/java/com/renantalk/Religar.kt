package com.renantalk

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log

/**
 * A atualização pode tirar o RenanTalk das acessibilidades ativas (visto no HyperOS). Aqui fica anotado em que
 * instalação o serviço estava ligado; se a instalação mudou e ele saiu da lista, foi a atualização, não a pessoa.
 * Religa sozinho com WRITE_SECURE_SETTINGS (dada uma vez por cabo); sem ela, avisa.
 */
object Religar {
    enum class Acao { NADA, RELIGAR, AVISAR }

    /** [ligadaEm]: instalação em que o serviço conectou por último; 0 quando a pessoa desligou ou nunca ligou. */
    fun decidir(ligadaEm: Long, instaladaEm: Long, naLista: Boolean, podeGravar: Boolean): Acao = when {
        naLista || ligadaEm == 0L || ligadaEm == instaladaEm -> Acao.NADA
        podeGravar -> Acao.RELIGAR
        else -> Acao.AVISAR
    }

    /** Acrescenta o serviço sem mexer nas acessibilidades dos outros apps. */
    fun comServico(lista: String?, servico: String): String =
        (lista.orEmpty().split(':').filter { it.isNotBlank() } + servico).distinct().joinToString(":")

    fun naLista(c: Context): Boolean {
        val bolha = servico(c)
        return lista(c).orEmpty().split(':').any { ComponentName.unflattenFromString(it) == bolha }
    }

    fun pendente(c: Context): Boolean = acao(c) != Acao.NADA

    fun conferir(c: Context, avisar: Boolean) {
        when (acao(c)) {
            Acao.NADA -> Unit
            Acao.RELIGAR -> religar(c)
            Acao.AVISAR -> if (avisar) notificar(c)
        }
    }

    fun ligou(c: Context) {
        prefs(c).edit().putLong(LIGADA_EM, instaladaEm(c)).apply()
        c.getSystemService(NotificationManager::class.java).cancel(AVISO_ID)
    }

    /**
     * O serviço parou. Na atualização o processo morre junto e isto não chega a rodar; se daqui a pouco ele segue
     * vivo e fora da lista, foi a pessoa que desligou: esquece, para não religar contra a vontade dela.
     */
    fun parou(c: Context) {
        Handler(Looper.getMainLooper()).postDelayed({
            if (!naLista(c)) prefs(c).edit().remove(LIGADA_EM).apply()
        }, ESPERA_MS)
    }

    private fun acao(c: Context) = decidir(
        prefs(c).getLong(LIGADA_EM, 0L), instaladaEm(c), naLista(c),
        c.checkSelfPermission(Manifest.permission.WRITE_SECURE_SETTINGS) == PackageManager.PERMISSION_GRANTED)

    private fun religar(c: Context) {
        Settings.Secure.putString(c.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            comServico(lista(c), servico(c).flattenToString()))
        Settings.Secure.putInt(c.contentResolver, Settings.Secure.ACCESSIBILITY_ENABLED, 1)
        Log.i("RenanTalk", "acessibilidade religada depois da atualização")
    }

    private fun notificar(c: Context) {
        val avisos = c.getSystemService(NotificationManager::class.java)
        avisos.createNotificationChannel(
            NotificationChannel(CANAL, "Acessibilidade desligada", NotificationManager.IMPORTANCE_DEFAULT))
        avisos.notify(AVISO_ID, Notification.Builder(c, CANAL)
            .setSmallIcon(R.drawable.ic_acessibilidade)
            .setContentTitle("A aba do RenanTalk desligou")
            .setContentText("O Android desligou a acessibilidade na atualização. Toque para ligar.")
            .setContentIntent(PendingIntent.getActivity(c, AVISO_ID, ConfigActivity.explicar(c),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            .setAutoCancel(true)
            .build())
    }

    private fun servico(c: Context) = ComponentName(c, BolhaService::class.java)

    private fun lista(c: Context): String? =
        Settings.Secure.getString(c.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)

    private fun instaladaEm(c: Context) = c.packageManager.getPackageInfo(c.packageName, 0).lastUpdateTime

    internal fun prefs(c: Context) = c.getSharedPreferences("religar", Context.MODE_PRIVATE)

    internal const val LIGADA_EM = "ligada_em"
    private const val CANAL = "acessibilidade"
    private const val AVISO_ID = 3
    private const val ESPERA_MS = 5_000L
}

/** O Android avisa o app logo depois de atualizá-lo. */
class AtualizadoReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) Religar.conferir(c, avisar = true)
    }
}
