package com.renantalk

import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * Áudios em que o app disse "não ouvi", como app/nao_ouvidos.py: ficam só neste celular, para conferir a detecção.
 * Cada um é o áudio e um JSON (duração, volume, motivo e no que deu a reanálise; nunca o texto).
 */
object NaoOuvidos {
    const val MAXIMO = 50
    const val DIAS = 30

    private fun pasta(ctx: Context) = File(ctx.filesDir, "nao-ouvidos")
    private fun dados(ctx: Context) = pasta(ctx).listFiles { f -> f.extension == "json" }.orEmpty().sortedBy { it.name }

    fun quantos(ctx: Context) = dados(ctx).size

    /** Devolve o JSON gravado, para `anotar`; null se não deu (disco cheio não pode atrapalhar o ditado). */
    @Synchronized
    fun guardar(ctx: Context, pcm: ByteArray, motivo: String): File? = runCatching {
        val nome = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss-SSS", Locale.US).format(Date())
        val flac = Flac.codificar(pcm)
        pasta(ctx).mkdirs()
        File(pasta(ctx), nome + if (flac != null) ".flac" else ".wav").writeBytes(flac ?: Regras.wav(pcm))
        val json = File(pasta(ctx), "$nome.json")
        json.writeText(JSONObject().put("motivo", motivo).put("duracao_s", pcm.size / 2.0 / Regras.TAXA)
            .put("pico", Regras.pico(pcm)).put("ms_com_voz", Regras.msComVoz(pcm)).toString())
        limpar(ctx)
        json
    }.onFailure { Log.w("RenanTalk", "áudio do não ouvi não foi guardado: ${it.javaClass.simpleName}") }.getOrNull()

    /** "virou texto" quer dizer que a detecção errou. */
    @Synchronized
    fun anotar(json: File?, reanalise: String) {
        if (json?.exists() != true) return
        runCatching { json.writeText(JSONObject(json.readText()).put("reanalise", reanalise).toString()) }
    }

    private fun zip(ctx: Context) = File(ctx.cacheDir, "compartilhar/renantalk-nao-ouvidos.zip")

    /** Fica com os últimos MAXIMO, de até DIAS dias pela data do nome. A cópia compartilhada dura um dia. */
    @Synchronized
    fun limpar(ctx: Context) {
        val agora = System.currentTimeMillis()
        val limite = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date(agora - DIAS * 86_400_000L))
        if (zip(ctx).lastModified() < agora - 86_400_000L) zip(ctx).delete()
        val todos = dados(ctx)
        todos.filterIndexed { i, f -> todos.size - i > MAXIMO || f.name.take(10) < limite }.forEach { json ->
            for (ext in listOf("flac", "wav", "json")) File(json.parentFile, "${json.nameWithoutExtension}.$ext").delete()
        }
    }

    @Synchronized
    fun apagar(ctx: Context) { pasta(ctx).deleteRecursively(); zip(ctx).delete() }

    /** Um zip com tudo, para a folha de compartilhar do Android. Chame fora da thread da tela. */
    @Synchronized
    fun compartilhar(ctx: Context): Intent {
        limpar(ctx)
        val zip = zip(ctx).apply { parentFile!!.mkdirs() }
        ZipOutputStream(zip.outputStream().buffered()).use { saida ->
            pasta(ctx).listFiles().orEmpty().sortedBy { it.name }.forEach { f ->
                saida.putNextEntry(ZipEntry(f.name))
                f.inputStream().use { it.copyTo(saida) }
                saida.closeEntry()
            }
        }
        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.arquivos", zip)
        val envio = Intent(Intent.ACTION_SEND).setType("application/zip").putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        envio.clipData = android.content.ClipData.newRawUri(null, uri) // a permissão de leitura segue pelo seletor
        return Intent.createChooser(envio, "Enviar áudios não ouvidos")
    }
}
