package com.renantalk

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.Process
import android.os.SystemClock
import android.util.Log
import android.widget.Toast
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.SocketTimeoutException
import kotlin.concurrent.thread

/**
 * Envia o microfone ao PC pareado, em primeiro plano (continua com a tela apagada).
 * Uma thread grava, cifra e envia; outra recebe as confirmações e atualiza o estado.
 */
class MicService : Service() {
    private class Envio(val par: MicProtocolo.Pareamento, val sessao: Long) {
        @Volatile var ativo = true
        @Volatile var destino: InetSocketAddress? = null // quem confirmou primeiro
        val socket = DatagramSocket()
        val inicio = SystemClock.elapsedRealtime()
    }

    private val principal = Handler(Looper.getMainLooper())
    private var envio: Envio? = null // só a thread principal mexe
    private var cpu: PowerManager.WakeLock? = null
    private var wifi: List<WifiManager.WifiLock> = emptyList()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACAO_PARAR) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (envio != null) return START_NOT_STICKY
        try {
            // precisa vir antes de qualquer saída: o Android exige após startForegroundService
            primeiroPlano()
            val par = MicProtocolo.ler(Cofre(this).lerMicrofone()) ?: throw IllegalStateException("Leia o QR do PC com a câmera.")
            iniciar(par)
        } catch (e: Exception) {
            Log.w("RenanTalk", "microfone do PC não ligou", e)
            Toast.makeText(this, "Não consegui ligar o microfone do PC.", Toast.LENGTH_LONG).show()
            stopSelf()
        }
        return START_NOT_STICKY
    }

    private fun primeiroPlano() {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CANAL, "Microfone do PC", NotificationManager.IMPORTANCE_LOW)
        )
        val parar = PendingIntent.getService(this, 0, Intent(this, MicService::class.java).setAction(ACAO_PARAR),
            PendingIntent.FLAG_IMMUTABLE)
        val abrir = PendingIntent.getActivity(this, 0, Intent(this, ConfigActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val aviso = Notification.Builder(this, CANAL)
            .setSmallIcon(R.drawable.ic_mic)
            .setContentTitle("Microfone do PC ligado")
            .setContentText("A voz deste celular está indo para o PC.")
            .setContentIntent(abrir)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, "Parar", parar).build())
            .apply { if (Build.VERSION.SDK_INT >= 31) setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE) }
            .build()
        if (Build.VERSION.SDK_INT >= 30) startForeground(AVISO_ID, aviso, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        else startForeground(AVISO_ID, aviso)
    }

    @SuppressLint("WakelockTimeout") // fica ligado até o usuário desligar
    @Suppress("DEPRECATION") // HIGH_PERF é o único modo que vale com a tela apagada antes do Android 14
    private fun iniciar(par: MicProtocolo.Pareamento) {
        val prefs = getSharedPreferences("microfone", Context.MODE_PRIVATE)
        val sessao = MicProtocolo.novaSessao(System.currentTimeMillis() / 1000, prefs.getLong(SESSAO, 0))
        // commit antes de enviar: a sessão nunca pode voltar, mesmo se o app morrer
        check(prefs.edit().putLong(SESSAO, sessao).commit()) { "sessão não salva" }
        val e = Envio(par, sessao)
        envio = e
        cpu = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "renantalk:microfone").apply { acquire() }
        val gerente = applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
        val modos = buildList {
            add(WifiManager.WIFI_MODE_FULL_HIGH_PERF)
            if (Build.VERSION.SDK_INT >= 29) add(WifiManager.WIFI_MODE_FULL_LOW_LATENCY)
        }
        wifi = modos.map { gerente.createWifiLock(it, "renantalk:microfone").apply { acquire() } }
        ligado = true
        AtalhoActivity.publicar(this)
        mudar(MicProtocolo.Estado.CONECTANDO)
        thread(name = "mic-envio") { enviar(e) }
        thread(name = "mic-retorno") { receber(e) }
    }

    @SuppressLint("MissingPermission") // a tela só liga o serviço com RECORD_AUDIO concedida
    private fun enviar(e: Envio) {
        var rec: AudioRecord? = null
        // com a tela apagada, a prioridade comum atrasa o envio e a voz chega picotada
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        try {
            // marca os pacotes como voz: o Wi-Fi os passa na frente (WMM)
            runCatching { e.socket.trafficClass = VOZ_DSCP }
            val minimo = AudioRecord.getMinBufferSize(MicProtocolo.TAXA, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            val r = AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION, MicProtocolo.TAXA,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(minimo, MicProtocolo.BYTES_BLOCO * 20), // 200 ms de folga: não atrasa, só evita perder fala
            )
            rec = r
            check(r.state == AudioRecord.STATE_INITIALIZED) { "Microfone indisponível." }
            r.startRecording()
            check(r.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "Microfone ocupado por outro app." }
            val todos = e.par.hosts.map { InetSocketAddress(InetAddress.getByName(it), e.par.porta) }
            val pcm = ByteArray(MicProtocolo.BYTES_BLOCO) // PCM 16 bits do Android já é little-endian
            var cheio = 0
            var seq = 0
            while (e.ativo) {
                val n = r.read(pcm, cheio, pcm.size - cheio)
                check(n >= 0) { "O microfone parou." }
                cheio += n
                if (cheio < pcm.size) continue
                cheio = 0
                val dados = MicProtocolo.pacote(e.par.chave, e.sessao, seq++, pcm)
                for (destino in e.destino?.let { listOf(it) } ?: todos) {
                    // sem rota ou Wi-Fi fora por um instante: segue tentando, o estado avisa
                    try { e.socket.send(DatagramPacket(dados, dados.size, destino)) } catch (_: IOException) {}
                }
            }
        } catch (erro: Exception) {
            Log.w("RenanTalk", "envio do microfone falhou", erro)
            principal.post {
                if (envio === e) {
                    Toast.makeText(this, (erro as? IllegalStateException)?.message ?: "Microfone do PC parou.", Toast.LENGTH_LONG).show()
                    stopSelf()
                }
            }
        } finally {
            rec?.let { runCatching { it.stop() }; it.release() }
        }
    }

    private fun receber(e: Envio) {
        val pacote = DatagramPacket(ByteArray(64), 64)
        var ultima = 0L
        runCatching { e.socket.soTimeout = 500 }
        while (e.ativo) {
            try {
                pacote.length = 64
                e.socket.receive(pacote)
                if (MicProtocolo.confirmacao(e.par.chave, e.sessao, pacote.data, pacote.length) != null) {
                    ultima = SystemClock.elapsedRealtime()
                    if (e.destino == null) e.destino = InetSocketAddress(pacote.address, pacote.port)
                }
            } catch (_: SocketTimeoutException) {
            } catch (_: IOException) {
                if (e.socket.isClosed) return
                SystemClock.sleep(100)
            }
            val novo = MicProtocolo.estado(SystemClock.elapsedRealtime(), e.inicio, ultima)
            // o PC pode ter trocado de IP: sem resposta, volta a tentar todos
            if (ultima != 0L && SystemClock.elapsedRealtime() - ultima > 3000) e.destino = null
            principal.post { if (envio === e) mudar(novo) }
        }
    }

    override fun onDestroy() {
        envio?.let { it.ativo = false; it.socket.close() }
        envio = null
        wifi.forEach { if (it.isHeld) it.release() }
        cpu?.let { if (it.isHeld) it.release() }
        ligado = false
        AtalhoActivity.publicar(this)
        mudar(MicProtocolo.Estado.DESLIGADO)
        super.onDestroy()
    }

    companion object {
        private const val ACAO_PARAR = "com.renantalk.PARAR_MICROFONE"
        private const val CANAL = "microfone-pc"
        private const val AVISO_ID = 2
        private const val SESSAO = "sessao"
        private const val VOZ_DSCP = 0xB8 // EF

        /** Lidos e escritos só na thread principal (tela e bolha). */
        var ligado = false
            private set
        var estado = MicProtocolo.Estado.DESLIGADO
            private set
        var aoMudar: (() -> Unit)? = null

        private fun mudar(novo: MicProtocolo.Estado) {
            if (estado == novo) return
            estado = novo
            aoMudar?.invoke()
        }

        /** Chamar com o app na frente e RECORD_AUDIO concedida. */
        fun ligar(contexto: Context) {
            contexto.startForegroundService(Intent(contexto, MicService::class.java))
        }

        fun desligar(contexto: Context) {
            contexto.stopService(Intent(contexto, MicService::class.java))
        }
    }
}
