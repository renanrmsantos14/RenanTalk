package com.renantalk

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import java.util.zip.GZIPOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class OfflineTest {
    @get:Rule val pasta = TemporaryFolder()
    private val conteudo = ByteArray(200_000) { (it * 31).toByte() }
    private val hash = MessageDigest.getInstance("SHA-256").digest(conteudo).joinToString("") { "%02x".format(it) }
    private val compactado = ByteArrayOutputStream().also { s -> GZIPOutputStream(s).use { it.write(conteudo) } }.toByteArray()

    @Test fun extraiOArquivoCerto() {
        val destino = pasta.newFile()
        Offline.extrair(compactado.inputStream(), destino, hash)
        assertTrue(conteudo.contentEquals(destino.readBytes()))
    }

    @Test fun recusaArquivoTrocadoOuCortado() {
        val trocado = runCatching { Offline.extrair(compactado.inputStream(), pasta.newFile(), "0".repeat(64)) }
        assertTrue(trocado.isFailure)
        val cortado = runCatching {
            Offline.extrair(compactado.copyOf(compactado.size / 2).inputStream(), pasta.newFile(), hash)
        }
        assertTrue(cortado.isFailure)
        assertEquals(64, hash.length)
    }
}
