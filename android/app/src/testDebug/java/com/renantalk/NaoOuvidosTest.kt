package com.renantalk

import android.content.Intent
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File
import java.util.zip.ZipFile

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NaoOuvidosTest {
    private val app get() = RuntimeEnvironment.getApplication()
    private val pcm = ByteArray(Regras.TAXA * 2) { (it % 5).toByte() }

    @Test fun guardaOAudioComOsDadosEAnotaAReanalise() {
        val json = NaoOuvidos.guardar(app, pcm, "a detecção não achou voz")!!
        NaoOuvidos.anotar(json, "virou texto")
        val dados = JSONObject(json.readText())
        assertEquals("a detecção não achou voz", dados.getString("motivo"))
        assertEquals("virou texto", dados.getString("reanalise"))
        assertEquals(1.0, dados.getDouble("duracao_s"), 0.01)
        assertEquals(2, json.parentFile!!.list()!!.size)
    }

    @Test fun ficaComOsUltimosEApagaOsVelhos() {
        val novo = NaoOuvidos.guardar(app, pcm, "x")!!
        val velho = File(novo.parentFile, "2020-01-01_00-00-00-000.json").apply { writeText("{}") }
        NaoOuvidos.limpar(app)
        assertTrue(!velho.exists() && novo.exists())
        repeat(NaoOuvidos.MAXIMO + 1) { NaoOuvidos.guardar(app, pcm, "x"); Thread.sleep(2) }
        assertEquals(NaoOuvidos.MAXIMO, NaoOuvidos.quantos(app))
        NaoOuvidos.apagar(app)
        assertEquals(0, NaoOuvidos.quantos(app))
    }

    @Test fun compartilhaUmZipComTudo() {
        NaoOuvidos.guardar(app, pcm, "x")
        assertEquals(Intent.ACTION_CHOOSER, NaoOuvidos.compartilhar(app).action)
        ZipFile(File(app.cacheDir, "compartilhar/renantalk-nao-ouvidos.zip")).use { assertEquals(2, it.size()) }
    }
}
