package com.renantalk

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.io.File
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.zip.GZIPInputStream

/** Ditado no próprio celular (TinyASR, só português): a reserva para quando faltar internet ou cota da Groq. */
object Offline {
    /** Arquivo do modelo: endereço fixado numa versão e conferido, já descompactado, pelo hash. */
    private class Arquivo(val nome: String, val baixa: Long, val hash: String) {
        fun em(contexto: Context) = File(pasta(contexto), "${hash.take(8)}-$nome") // modelo novo = arquivo novo
    }

    private const val ORIGEM =
        "https://huggingface.co/TelegramMessenger/TinyASR/resolve/92e3cd22052e233b2eec70f91f5fafb6ceda338b/models"
    private val MODELO = Arquivo("en-es-it-pt.tzf", 32_201_841,
        "93d31b5893148bc52012611ad0075fd84d1b51eee5b32bac8fca39fa1c8afdf3")
    private val VAD = Arquivo("silero_vad.onnx", 1_936_861,
        "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31")
    private val ARQUIVOS = listOf(MODELO, VAD)
    private const val OCIOSO_MIN = 5L // sem uso, sai da memória (~120 MB)
    const val BAIXA_MB = 34
    const val DISCO_MB = 39

    private val principal = Handler(Looper.getMainLooper())

    /** Uma linha só: o motor não é dividido entre linhas, e ela fica presa aos núcleos rápidos. */
    private val linha = Executors.newSingleThreadScheduledExecutor { Thread(it, "offline").apply { isDaemon = true } }
    private var motor = 0L // só na `linha`
    private var folga: ScheduledFuture<*>? = null // só na `linha`

    /** Porcentagem do download em andamento; null quando não há. */
    @Volatile var progresso: Int? = null
        private set
    @Volatile private var cancelado = false

    /** A tela acompanha por aqui, na linha principal. Recebe o erro quando o download falha. */
    var aoMudar: ((erro: String?) -> Unit)? = null

    private fun pasta(contexto: Context) = File(contexto.noBackupFilesDir, "offline")

    fun baixado(contexto: Context) = ARQUIVOS.all { it.em(contexto).exists() }

    fun pronto(contexto: Context) = baixado(contexto) && Motor.disponivel

    // ---------- download ----------

    /** Chamar da linha principal. */
    fun baixar(contexto: Context) {
        if (progresso != null) return
        if (!Motor.disponivel) return avisar("Este celular não roda o modelo offline.")
        val app = contexto.applicationContext
        cancelado = false
        progresso = 0
        avisar()
        Thread {
            val resultado = runCatching { baixarTudo(app) }
            progresso = null
            val erro = resultado.exceptionOrNull()
            if (erro != null) Log.w("RenanTalk", "modelo offline: $erro")
            avisar(if (erro == null || cancelado) null else "Não consegui baixar o modelo. Confira a internet e o espaço livre.")
        }.start()
    }

    fun cancelar() { cancelado = true }

    private fun avisar(erro: String? = null) { principal.post { aoMudar?.invoke(erro) } }

    private fun baixarTudo(contexto: Context) {
        val pasta = pasta(contexto).apply { mkdirs() }
        val ficam = ARQUIVOS.map { it.em(contexto) }
        var antes = 0L
        val total = ARQUIVOS.sumOf { it.baixa }
        for (arquivo in ARQUIVOS) {
            val destino = arquivo.em(contexto)
            if (!destino.exists()) {
                val parcial = File(pasta, "parcial")
                try {
                    baixarUm(arquivo, parcial) { lidos -> andar(((antes + lidos) * 100 / total).toInt().coerceAtMost(99)) }
                    if (!parcial.renameTo(destino)) throw IOException("não gravei ${destino.name}")
                } finally {
                    parcial.delete()
                }
            }
            antes += arquivo.baixa
        }
        pasta.listFiles()?.filter { it !in ficam }?.forEach { it.delete() } // modelo de versão antiga do app
    }

    private fun andar(porcento: Int) {
        if (porcento == progresso) return
        progresso = porcento
        avisar()
    }

    private fun baixarUm(arquivo: Arquivo, parcial: File, aoLer: (Long) -> Unit) {
        val con = (URL("$ORIGEM/${arquivo.nome}.gz").openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000
            readTimeout = 30_000
            setRequestProperty("Accept-Encoding", "identity") // o arquivo já vem compactado
            setRequestProperty("User-Agent", "renantalk-android/${BuildConfig.VERSION_NAME}")
        }
        try {
            if (con.responseCode != 200) throw IOException("o servidor do modelo respondeu ${con.responseCode}")
            extrair(Contada(con.inputStream) { lidos ->
                if (cancelado) throw IOException("cancelado")
                aoLer(lidos)
            }, parcial, arquivo.hash)
        } finally {
            con.disconnect()
        }
    }

    /** Descompacta e confere: arquivo cortado ou trocado não passa do hash. */
    internal fun extrair(compactado: InputStream, destino: File, hash: String) {
        val conta = MessageDigest.getInstance("SHA-256")
        GZIPInputStream(compactado, 1 shl 16).use { entrada ->
            destino.outputStream().use { saida ->
                val bloco = ByteArray(1 shl 16)
                while (true) {
                    val n = entrada.read(bloco)
                    if (n < 0) break
                    conta.update(bloco, 0, n)
                    saida.write(bloco, 0, n)
                }
                saida.fd.sync()
            }
        }
        val veio = conta.digest().joinToString("") { "%02x".format(it) }
        if (veio != hash) throw IOException("arquivo diferente do esperado ($veio)")
    }

    private class Contada(de: InputStream, val aoLer: (Long) -> Unit) : FilterInputStream(de) {
        private var lidos = 0L
        override fun read() = super.read().also { if (it >= 0) aoLer(++lidos) }
        override fun read(b: ByteArray, ini: Int, n: Int) = super.read(b, ini, n).also {
            if (it > 0) { lidos += it; aoLer(lidos) }
        }
    }

    fun apagar(contexto: Context) {
        val app = contexto.applicationContext
        linha.execute {
            soltar()
            pasta(app).deleteRecursively()
            avisar()
        }
    }

    // ---------- ditado ----------

    /** Transcreve aqui mesmo; bloqueia, então chame de uma linha de fundo. O primeiro uso carrega o modelo. */
    fun transcrever(contexto: Context, pcm: ByteArray, termos: List<String>): String {
        val app = contexto.applicationContext
        val tarefa = linha.submit(Callable {
            folga?.cancel(false)
            try {
                if (motor == 0L) motor = carregar(app)
                Motor.transcrever(motor, pcm, termos.joinToString("\n"))
            } finally {
                folga = linha.schedule(Runnable { soltar() }, OCIOSO_MIN, TimeUnit.MINUTES)
            }
        })
        try {
            return tarefa.get()
        } catch (e: ExecutionException) {
            throw e.cause ?: e
        }
    }

    private fun carregar(contexto: Context): Long = try {
        Motor.carregar(MODELO.em(contexto).path, VAD.em(contexto).path)
    } catch (e: RuntimeException) {
        pasta(contexto).deleteRecursively() // estragou no celular: a tela volta a oferecer o download
        avisar()
        throw e
    }

    private fun soltar() {
        if (motor != 0L) Motor.soltar(motor)
        motor = 0L
    }
}
