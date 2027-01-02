package com.renantalk

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

class RegrasTest {
    private fun pcm(vararg amostras: Int) = ByteArray(amostras.size * 2).also { b ->
        amostras.forEachIndexed { i, v -> b[2 * i] = (v and 0xFF).toByte(); b[2 * i + 1] = (v shr 8).toByte() }
    }

    @Test fun pontuacaoSozinhaNaoEhFala() {
        assertTrue(Regras.semFala("."))
        assertTrue(Regras.semFala(" … "))
        assertTrue(Regras.semFala(""))
        assertFalse(Regras.semFala("Ok."))
        assertFalse(Regras.semFala("2"))
    }

    @Test fun toqueCurtoEhIgnorado() =
        assertEquals(Regras.Decisao.CURTO, Regras.decidir(pcm(20000), 0.39))

    @Test fun silencioEhIgnorado() =
        assertEquals(Regras.Decisao.SILENCIO, Regras.decidir(pcm(100, -799, 500), 2.0))

    /** 1 s de PCM mudo com `ms` de voz no nível `v` a partir do começo. */
    private fun fala(ms: Int, v: Int = 800) = pcm(*IntArray(Regras.TAXA) { if (it < Regras.TAXA / 1000 * ms) v else 0 })

    @Test fun estaloCurtoEhSilencio() =
        assertEquals(Regras.Decisao.SILENCIO, Regras.decidir(fala(40, 30000), 1.0))

    @Test fun vozEhEnviada() {
        assertEquals(Regras.Decisao.ENVIAR, Regras.decidir(fala(300), 1.0))
        assertEquals(Regras.Decisao.ENVIAR, Regras.decidir(fala(200, -32768), 1.0))
        assertEquals(Regras.Decisao.SILENCIO, Regras.decidir(fala(180), 1.0))
    }

    private fun ruido(volume: Int) = IntArray(Regras.TAXA * 2) { (it * 7919 % (2 * volume + 1)) - volume }

    @Test fun vozBaixaEmLugarQuietoEhEnviada() {
        val som = ruido(20)
        for (i in Regras.TAXA / 2 until Regras.TAXA) som[i] += if (i % 40 < 20) 250 else -250
        assertEquals(Regras.Decisao.ENVIAR, Regras.decidir(pcm(*som), 2.0))
    }

    @Test fun ruidoConstanteEhSilencio() {
        for (volume in listOf(5, 30, 300)) assertEquals(Regras.Decisao.SILENCIO, Regras.decidir(pcm(*ruido(volume)), 2.0))
    }

    @Test fun reanaliseSoDescartaOSegmentoEmQueOWhisperNaoConfia() {
        val segmentos = listOf(Regras.Segmento("voz", 0.9, -0.3), Regras.Segmento(" eco", 0.9, -1.5))
        assertEquals("", Regras.textoOuvido("voz eco", segmentos, false))
        assertEquals("voz", Regras.textoOuvido("voz eco", segmentos, true))
        assertEquals("oi", Regras.textoOuvido(" oi ", listOf(Regras.Segmento("oi", 0.1, -0.2)), false))
    }

    @Test
    fun `frase que o Whisper inventa so vale quando ele confia nela`() {
        fun ouvido(texto: String, confianca: Double, reanalise: Boolean) =
            Regras.textoOuvido(texto, listOf(Regras.Segmento(texto, 0.1, confianca)), reanalise)
        for (reanalise in listOf(false, true)) {
            assertEquals("", ouvido("Obrigado.", -0.52, reanalise))
            assertEquals("", ouvido("Tchau.", -0.74, reanalise))
            assertEquals("", ouvido(".", -0.37, reanalise))
            assertEquals("Obrigada.", ouvido("Obrigada.", -0.35, reanalise))
            assertEquals("Sim?", ouvido("Sim?", -0.55, reanalise))
            assertEquals("Obrigado pela carona.", ouvido("Obrigado pela carona.", -0.9, reanalise))
        }
    }

    /** Groq simulada: falha com os erros dados, na ordem, e depois responde. Devolve o que foi pedido. */
    private fun groq(vararg erros: IOException, comFlac: Boolean = true): Pair<Result<String>, List<Boolean>> {
        val pedidos = mutableListOf<Boolean>()
        val r = runCatching {
            Regras.comTentativas(comFlac) { flac ->
                pedidos.add(flac)
                erros.getOrNull(pedidos.size - 1)?.let { throw it }
                "texto"
            }
        }
        return r to pedidos
    }

    @Test fun umaFalhaDeRedeAindaEntregaOTexto() {
        val (r, pedidos) = groq(IOException())
        assertEquals("texto", r.getOrNull())
        assertEquals(listOf(true, true), pedidos)
    }

    @Test fun duasFalhasDeRedeSobemOErro() {
        val (r, pedidos) = groq(IOException(), IOException())
        assertTrue(r.isFailure)
        assertEquals(2, pedidos.size)
    }

    @Test fun erro5xxTentaDeNovoMasChaveErradaNao() {
        assertEquals("texto", groq(Groq.Erro(503, "x")).first.getOrNull())
        assertEquals(1, groq(Groq.Erro(401, "x")).second.size)
    }

    @Test fun flacRecusadoVoltaEmWav() {
        val (r, pedidos) = groq(Groq.Erro(415, "x"))
        assertEquals("texto", r.getOrNull())
        assertEquals(listOf(true, false), pedidos)
        assertEquals(1, groq(Groq.Erro(400, "x"), comFlac = false).second.size)
    }

    @Test fun canceladoNaoTentaDeNovo() {
        var pedidos = 0
        val r = runCatching {
            Regras.comTentativas<String>(true, cancelado = { true }) { pedidos++; throw IOException() }
        }
        assertTrue(r.isFailure)
        assertEquals(1, pedidos)
    }

    @Test fun semRedeNaoRepeteQuandoHaModeloOffline() {
        var pedidos = 0
        runCatching {
            Regras.comTentativas<String>(true, desistir = { Regras.semRede(it) }) { pedidos++; throw java.net.UnknownHostException() }
        }
        assertEquals(1, pedidos)
        // conexão antiga que caiu não é falta de rede: vale repetir na Groq
        pedidos = 0
        runCatching {
            Regras.comTentativas<String>(true, desistir = { Regras.semRede(it) }) { pedidos++; throw IOException() }
        }
        assertEquals(2, pedidos)
    }

    @Test fun reservaCobreRedeECotaMasNaoChave() {
        fun tentar(erro: Throwable, pronto: Boolean = true, texto: () -> String = { "oi" }) =
            runCatching { Regras.reserva(erro, pronto, texto) }
        assertEquals("oi", tentar(IOException()).getOrNull())
        assertEquals("oi", tentar(Groq.Erro(429, "cota")).getOrNull())
        assertEquals("oi", tentar(Groq.Erro(503, "fora")).getOrNull())
        val chave = Groq.Erro(401, "chave")
        assertEquals(chave, tentar(chave).exceptionOrNull())
        val rede = IOException("rede")
        assertEquals(rede, tentar(rede, pronto = false).exceptionOrNull())
        assertEquals(rede, tentar(rede) { "" }.exceptionOrNull())
        assertEquals(rede, tentar(rede) { error("motor quebrou") }.exceptionOrNull())
    }

    @Test fun promptIgualAoDesktop() =
        assertEquals("Betinhos, Dataverse.", Regras.promptVocabulario(listOf("Betinhos", "Dataverse")))

    @Test fun promptVazio() = assertEquals("", Regras.promptVocabulario(emptyList()))

    @Test fun promptCortaSemQuebrarTermo() {
        val termos = List(100) { "termo$it" } // 6-7 caracteres cada
        val prompt = Regras.promptVocabulario(termos)
        assertTrue(prompt.length <= Regras.LIMITE_VOCAB + 1)
        val cabem = Regras.termosQueCabem(termos)
        assertEquals(termos.take(cabem).joinToString(", ") + ".", prompt)
        assertTrue(cabem < termos.size)
    }

    @Test fun padraoCabeInteiro() =
        assertEquals(Regras.VOCAB_PADRAO.size, Regras.termosQueCabem(Regras.VOCAB_PADRAO))

    @Test fun cabecalhoWav() {
        val wav = Regras.wav(pcm(1, 2, 3))
        assertEquals(44 + 6, wav.size)
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals("WAVE", String(wav, 8, 4))
        assertEquals("data", String(wav, 36, 4))
        assertEquals(16000, (wav[24].toInt() and 0xFF) or ((wav[25].toInt() and 0xFF) shl 8))
    }

    @Test fun comparaVersoes() {
        assertTrue(Regras.versaoMaior("0.0.10", "0.0.9"))
        assertTrue(Regras.versaoMaior("v0.1.0", "0.0.99"))
        assertFalse(Regras.versaoMaior("0.0.8", "0.0.8"))
        assertFalse(Regras.versaoMaior("0.0.7", "0.0.8"))
    }

    @Test fun versaoDoRelease() {
        val base = "https://github.com/renanrmsantos14/RenanTalk/releases"
        assertEquals("0.0.63", Regras.versaoDoRelease("$base/tag/v0.0.63"))
        assertEquals(null, Regras.versaoDoRelease("$base/latest"))
        assertEquals(null, Regras.versaoDoRelease(base)) // repositório sem release
        assertEquals(null, Regras.versaoDoRelease("$base/tag/v0.0.63-beta"))
    }

    @Test fun inserirNoCursor() {
        assertEquals("oi" to 2, Regras.inserir("", -1, -1, "oi"))
        assertEquals("Olá mundo" to 9, Regras.inserir("Olá", 3, 3, "mundo"))
        assertEquals("Olá mundo!" to 9, Regras.inserir("Olá!", 3, 3, "mundo"))
        assertEquals("a b" to 3, Regras.inserir("a ", 2, 2, "b"))
        assertEquals("Olá Renan" to 9, Regras.inserir("Olá XYZ", 4, 7, "Renan")) // troca a seleção
    }

    @Test fun nivelDaLuz() {
        assertEquals(1000f, Regras.rms(shortArrayOf(1000, -1000), 2))
        assertEquals(0f, Regras.nivel(0f))
        assertEquals(1f, Regras.nivel(5000f))
        assertEquals(0f, Regras.nivel(30f)) // ruído de fundo não acende
        assertEquals(0.65f, Regras.nivel(1000f), 0.03f) // voz normal já acende bem
    }

    /** Respostas da escuta para [ms] de janelas com o pico dado por [pico] (recebe o ms). */
    private fun escutar(ms: Int, pico: (Int) -> Int): List<Boolean> {
        val escuta = Regras.Escuta()
        return (0 until ms step 20).mapNotNull { t -> escuta.ouvir(ShortArray(320) { pico(t).toShort() }, 320) }
    }

    @Test fun soRuidoAvisaDepoisDeDoisSegundosEMeio() {
        assertEquals(emptyList<Boolean>(), escutar(2480) { 200 })
        assertEquals(listOf(true), escutar(2500) { 200 })
        assertEquals(listOf(true), escutar(2500) { if (it == 1000) 9000 else 200 }) // um estalo não é fala
        assertEquals(listOf(true), escutar(2500) { if (it < 60) 0 else 100 }) // zeros do microfone abrindo não são o fundo
    }

    @Test fun achouFalaNaoAvisaNaPausa() {
        assertEquals(listOf(false), escutar(10_000) { if (it in 600..1400) 3000 else 40 })
        assertEquals(listOf(true, true, false), escutar(6000) { if (it > 3000) 3000 else 40 }) // demorou a falar: o aviso sai
    }

    @Test fun dicaDoCampoNaoEntraNoTexto() {
        assertEquals("", Regras.textoDoCampo("Message", "Message", mostrandoDica = false))
        assertEquals("", Regras.textoDoCampo("Mensagem", "Mensagem", mostrandoDica = true))
        assertEquals("", Regras.textoDoCampo(null, "Message", mostrandoDica = false))
        assertEquals("oi", Regras.textoDoCampo("oi", "Message", mostrandoDica = false))
        assertEquals("oi", Regras.textoDoCampo("oi", null, mostrandoDica = false))
        assertEquals("ok" to 2, Regras.inserir(Regras.textoDoCampo("Message", "Message", false), 7, 7, "ok"))
    }

    @Test fun bolhaSomeSoNoAppEscondido() {
        val escondidos = setOf("com.banco")
        assertFalse(Regras.bolhaAparece("com.banco", escondidos, "com.renantalk"))
        assertTrue(Regras.bolhaAparece("com.notas", escondidos, "com.renantalk"))
        assertTrue(Regras.bolhaAparece(null, escondidos, "com.renantalk"))
        assertTrue(Regras.bolhaAparece("", escondidos, "com.renantalk"))
    }

    @Test fun bolhaNuncaSomeNoProprioApp() {
        assertTrue(Regras.bolhaAparece("com.renantalk", setOf("com.renantalk"), "com.renantalk"))
        assertFalse(Regras.podeEsconder("com.renantalk", "com.renantalk"))
    }

    @Test fun soEscondeEmAppConhecido() {
        assertTrue(Regras.podeEsconder("com.banco", "com.renantalk"))
        assertFalse(Regras.podeEsconder(null, "com.renantalk"))
        assertFalse(Regras.podeEsconder("", "com.renantalk"))
    }

    @Test fun dedoSobreOAlvoContaAFolga() {
        // alvo em x 100..300, y 500..600, folga 20
        assertTrue(Regras.sobreAlvo(200f, 550f, 100, 500, 200, 100, 20))
        assertTrue(Regras.sobreAlvo(81f, 481f, 100, 500, 200, 100, 20))
        assertTrue(Regras.sobreAlvo(320f, 620f, 100, 500, 200, 100, 20))
        assertFalse(Regras.sobreAlvo(79f, 550f, 100, 500, 200, 100, 20))
        assertFalse(Regras.sobreAlvo(200f, 621f, 100, 500, 200, 100, 20))
    }
}

class TemposEMultipartTest {
    @Test fun segundosUsaPontoEDuasCasas() {
        assertEquals("0.00", Regras.segundos(0))
        assertEquals("1.23", Regras.segundos(1234))
        assertEquals("12.50", Regras.segundos(12_500))
    }

    @Test fun linhaDeTemposSomaOTotal() {
        assertEquals(
            "tempos: gravar=3.00s codificar=0.10s envio+whisper=0.80s colar=0.05s total=3.95s bytes=1234 formato=flac",
            Regras.linhaTempos(3000, 100, 800, 50, 1234, "flac"),
        )
    }

    @Test fun nomeEMimeEscolheFlacOuWav() {
        assertEquals("audio.flac" to "audio/flac", Regras.nomeEMime(true))
        assertEquals("audio.wav" to "audio/wav", Regras.nomeEMime(false))
    }

    @Test fun cabecaDoArquivoUsaNomeEMime() {
        assertEquals(
            "--X\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.flac\"\r\nContent-Type: audio/flac\r\n\r\n",
            Regras.cabecaArquivo("X", "audio.flac", "audio/flac"),
        )
    }

    @Test fun cabecalhoFlacAceitaFormasConhecidasDoCsd() {
        val info = ByteArray(34) { 1 }
        val comMarca = "fLaC".toByteArray() + byteArrayOf(0x80.toByte(), 0, 0, 34) + info
        assertEquals(42, Flac.cabecalho(comMarca)!!.size)
        assertEquals(42, Flac.cabecalho(comMarca.copyOfRange(4, 42))!!.size)
        val cru = Flac.cabecalho(info)!!
        assertEquals(42, cru.size)
        assertEquals("fLaC", String(cru, 0, 4))
        assertEquals(34, cru[7].toInt())
        assertEquals(null, Flac.cabecalho(ByteArray(10)))
    }

    @Test fun reenviaEmWavSoSeFlacRecusado() {
        assertTrue(Regras.reenviarEmWav(true, 400))
        assertTrue(Regras.reenviarEmWav(true, 415))
        assertFalse(Regras.reenviarEmWav(true, 401))
        assertFalse(Regras.reenviarEmWav(true, 429))
        assertFalse(Regras.reenviarEmWav(false, 400))
    }

    @Test fun linhaDeTemposComErro() {
        assertTrue(Regras.linhaTempos(1, 1, 1, 1, 5, "wav", erro = "Erro").endsWith("formato=wav erro=Erro"))
    }
}
