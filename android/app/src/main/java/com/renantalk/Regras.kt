package com.renantalk

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.abs
import kotlin.math.log10
import kotlin.math.sqrt

/** Regras do ditado, iguais às de app/ditado.pyw e app/comum.py (sem dependência de Android, para testar). */
object Regras {
    const val TAXA = 16000
    const val MINIMO_S = 0.4 // gravações mais curtas são ignoradas (toque acidental)
    const val SILENCIO = 800 // pico (de 32767) que conta como voz em qualquer ambiente
    const val SILENCIO_MIN = 60 // abaixo disso é o ruído do próprio microfone, mesmo em lugar quieto
    const val ACIMA_DO_FUNDO = 3 // voz baixa: tantas vezes o ruído de fundo da própria gravação
    const val FALA_MINIMA_MS = 200 // um estalo passa do limite, mas não dura isso
    private const val SEM_FALA = 0.8 // no_speech_prob acima disso: o segmento não entra
    private const val TEXTO_DUVIDOSO = -1.0 // avg_logprob abaixo disso: o Whisper não confia no próprio texto

    /**
     * O que o Whisper escreve quando quase não há fala (aprendeu com legendas de vídeo). O no_speech_prob não denuncia
     * essas frases, então elas só valem com o Whisper confiando no texto: falada de verdade fica acima de -0,4;
     * inventada, abaixo de -0,47.
     */
    private val INVENTADAS = Regex(
        "(muito )?obrigad[oa]( (por assistir|pela atenção|a todos))?|(tchau ?)+|e aí|hã|" +
            "legendas pela comunidade amara org|inscreva se no canal|" +
            "thank you( for watching)?|thanks for watching|bye( bye)?|you",
    )
    private const val FRASE_DUVIDOSA = -0.45
    private const val JANELA = TAXA / 50 // 20 ms em amostras
    const val LIMITE_BYTES = TAXA * 2 * 300 // 5 min de PCM; chegou aqui, envia sozinho
    const val LIMITE_VOCAB = 600 // caracteres; o Whisper só aproveita ~224 tokens de contexto

    val VOCAB_PADRAO = listOf(
        "Betinhos", "Betinhos Executive Service", "Dataverse", "Power Apps", "Power Automate", "Power BI",
        "SharePoint", "Microsoft 365", "RD Station", "WebResource", "Planner", "Teams", "WhatsApp",
    )

    enum class Decisao { CURTO, SILENCIO, ENVIAR }

    /** O Whisper devolve "." ou "…" quando só ouve ruído: sem letra nem número, não há fala. */
    fun semFala(texto: String) = texto.none { it.isLetterOrDigit() }

    /** pcm = PCM 16 bits little-endian mono. */
    fun decidir(pcm: ByteArray, duracaoS: Double): Decisao {
        if (duracaoS < MINIMO_S) return Decisao.CURTO
        return if (msComVoz(pcm) < FALA_MINIMA_MS) Decisao.SILENCIO else Decisao.ENVIAR // o Whisper inventa texto no silêncio
    }

    /** Pico de cada janela de 20 ms. */
    private fun picos(pcm: ByteArray): List<Int> {
        val b = ByteBuffer.wrap(pcm, 0, pcm.size - pcm.size % 2).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        return buildList {
            while (b.hasRemaining()) {
                var pico = 0
                repeat(minOf(JANELA, b.remaining())) { pico = maxOf(pico, abs(b.get().toInt())) }
                add(pico)
            }
        }
    }

    fun pico(pcm: ByteArray) = picos(pcm).maxOrNull() ?: 0

    /**
     * Soma das janelas com voz (não precisam ser seguidas: fala tem pausas). O limite acompanha o ruído de fundo da
     * gravação, medido nas janelas mais quietas: assim voz baixa em lugar quieto conta, e ruído constante não.
     */
    fun msComVoz(pcm: ByteArray): Int = msComVoz(picos(pcm))

    private fun msComVoz(picos: List<Int>): Int {
        if (picos.isEmpty()) return 0
        val fundo = picos.sorted()[picos.size / 10]
        val limite = (fundo * ACIMA_DO_FUNDO).coerceIn(SILENCIO_MIN, SILENCIO)
        return picos.count { it >= limite } * 20
    }

    /** Procura fala enquanto grava, com a mesma conta do fim, para avisar antes de a pessoa soltar o botão. */
    class Escuta {
        private val picos = ArrayList<Int>()
        private var achou = false

        /**
         * [amostras] = os próximos 20 ms. Devolve se a gravação está sem voz: true a cada meio segundo enquanto só houver
         * ruído há 2,5 s ou mais; false uma vez, quando acha fala (daí em diante não procura mais: pausa não vira
         * aviso); null quando não há nada a dizer. Antes de 2,5 s não conclui nada: com poucas janelas, os zeros que o
         * microfone entrega ao abrir passam por fundo, e o ruído que vem depois passaria por voz.
         */
        fun ouvir(amostras: ShortArray, n: Int): Boolean? {
            if (achou) return null
            picos.add((0 until n).maxOfOrNull { abs(amostras[it].toInt()) } ?: 0)
            if (picos.size < 125 || picos.size % 25 != 0) return null
            achou = msComVoz(picos) >= FALA_MINIMA_MS
            return !achou
        }
    }

    class Segmento(val texto: String, val semFala: Double, val confianca: Double)

    /**
     * O texto sem os segmentos que o Whisper marca como provável silêncio (é onde ele inventa frases). Na reanálise a
     * pessoa garante que falou: só sai o segmento em que ele também não confia no texto.
     */
    fun textoOuvido(texto: String, segmentos: List<Segmento>, reanalise: Boolean): String {
        val ficam = segmentos.filter {
            (it.semFala <= SEM_FALA || (reanalise && it.confianca > TEXTO_DUVIDOSO)) && !inventada(it)
        }
        return (if (ficam.size == segmentos.size) texto else ficam.joinToString("") { it.texto }).trim()
    }

    private fun inventada(s: Segmento): Boolean {
        val frase = s.texto.lowercase(Locale.ROOT).split(Regex("[^\\p{L}\\p{N}]+")).filter { it.isNotEmpty() }.joinToString(" ")
        return frase.isEmpty() || (s.confianca < FRASE_DUVIDOSA && INVENTADAS.matches(frase))
    }

    fun rms(amostras: ShortArray, n: Int): Float {
        if (n <= 0) return 0f
        var soma = 0.0
        for (i in 0 until n) soma += amostras[i].toDouble() * amostras[i]
        return sqrt(soma / n).toFloat()
    }

    /** Brilho da luz (0..1) a partir do RMS das amostras. */
    fun nivel(rms: Float): Float {
        if (rms < 1) return 0f
        // escala em dB, como o ouvido: ruído (~-55 dBFS) = 0, voz alta (~-17 dBFS) = 1
        val db = 20 * log10(rms / 32768)
        return ((db + 55) / 38).coerceIn(0f, 1f)
    }

    /** Termos separados por vírgula, cortando no limite sem quebrar um termo ao meio. */
    fun promptVocabulario(termos: List<String>): String {
        val texto = StringBuilder()
        for (termo in termos) {
            if (texto.length + termo.length + 2 > LIMITE_VOCAB) break
            if (texto.isNotEmpty()) texto.append(", ")
            texto.append(termo)
        }
        return if (texto.isEmpty()) "" else "$texto."
    }

    /** Quantos termos (do início) cabem no prompt; os demais ficam de fora. */
    fun termosQueCabem(termos: List<String>): Int {
        var tamanho = 0
        termos.forEachIndexed { i, termo ->
            if (tamanho + termo.length + 2 > LIMITE_VOCAB) return i
            tamanho += termo.length + if (i == 0) 0 else 2
        }
        return termos.size
    }

    fun wav(pcm: ByteArray, taxa: Int = TAXA): ByteArray {
        val cab = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        cab.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVE".toByteArray())
        cab.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(taxa).putInt(taxa * 2)
            .putShort(2).putShort(16)
        cab.put("data".toByteArray()).putInt(pcm.size)
        return ByteArrayOutputStream(44 + pcm.size).apply { write(cab.array()); write(pcm) }.toByteArray()
    }

    /** Milissegundos em segundos com 2 casas e ponto decimal ("1.23"), independente do idioma do aparelho. */
    fun segundos(ms: Long): String = String.format(Locale.US, "%.2f", ms / 1000.0)

    /** Linha do Logcat com os tempos de cada etapa do ditado; total = soma das etapas. */
    fun linhaTempos(gravarMs: Long, codificarMs: Long, envioMs: Long, colarMs: Long, bytes: Int, formato: String, erro: String? = null): String =
        "tempos: gravar=${segundos(gravarMs)}s codificar=${segundos(codificarMs)}s " +
            "envio+whisper=${segundos(envioMs)}s colar=${segundos(colarMs)}s " +
            "total=${segundos(gravarMs + codificarMs + envioMs + colarMs)}s bytes=$bytes formato=$formato" + (if (erro != null) " erro=$erro" else "")

    /** A Groq recusou o FLAC (400/415): vale reenviar uma vez em WAV. */
    fun reenviarEmWav(eraFlac: Boolean, codigoHttp: Int): Boolean = eraFlac && (codigoHttp == 400 || codigoHttp == 415)

    /** Falha que pode passar sozinha: rede (IOException) ou erro 5xx da Groq. */
    fun tentarDeNovo(erro: IOException): Boolean = erro !is Groq.Erro || erro.codigo >= 500

    /** Sem caminho até a Groq: com o modelo offline pronto, repetir só atrasaria. */
    fun semRede(erro: IOException): Boolean = erro is UnknownHostException || erro is ConnectException ||
        erro is NoRouteToHostException || erro is SocketTimeoutException

    /** O modelo do celular cobre falta de rede, de cota (429) e a Groq fora do ar; chave recusada, não: esconderia o problema. */
    fun valeOffline(erro: Throwable): Boolean =
        erro is IOException && (erro !is Groq.Erro || erro.codigo == 429 || erro.codigo >= 500)

    /**
     * O texto do modelo do celular quando a Groq falhou. Se ele não cobre a falha, quebrou ou não ouviu nada (erra em
     * fala muito curta), vale o erro da Groq: o áudio fica guardado para reenviar.
     */
    fun reserva(erro: Throwable, pronto: Boolean, transcrever: () -> String): String {
        if (!pronto || !valeOffline(erro)) throw erro
        val texto = runCatching(transcrever).getOrElse { erro.addSuppressed(it); throw erro }
        return if (semFala(texto)) throw erro else texto
    }

    /**
     * Envia com até uma nova tentativa em falha passageira; FLAC recusado (400/415) volta em WAV.
     * enviar recebe true para mandar FLAC. Cancelado, não tenta mais nada. `desistir`: falha que não vale repetir.
     */
    fun <T> comTentativas(
        comFlac: Boolean,
        cancelado: () -> Boolean = { false },
        esperar: () -> Unit = {},
        desistir: (IOException) -> Boolean = { false },
        enviar: (Boolean) -> T,
    ): T {
        var flac = comFlac
        var repetiu = false
        while (true) {
            try {
                return enviar(flac)
            } catch (e: IOException) {
                if (cancelado()) throw e
                if (e is Groq.Erro && reenviarEmWav(flac, e.codigo)) flac = false
                else if (!repetiu && tentarDeNovo(e) && !desistir(e)) { repetiu = true; esperar() }
                else throw e
            }
        }
    }

    /** Nome e MIME do arquivo no multipart: FLAC quando o codificador funcionou, senão WAV. */
    fun nomeEMime(flac: Boolean): Pair<String, String> =
        if (flac) "audio.flac" to "audio/flac" else "audio.wav" to "audio/wav"

    /** Cabeçalho da parte "file" do multipart (termina na linha em branco; o áudio vem logo depois). */
    fun cabecaArquivo(limite: String, nome: String, mime: String): String =
        "--$limite\r\nContent-Disposition: form-data; name=\"file\"; filename=\"$nome\"\r\n" +
            "Content-Type: $mime\r\n\r\n"

    /** Versão no endereço para onde releases/latest redireciona (".../releases/tag/v0.0.12"); null se for outro. */
    fun versaoDoRelease(url: String): String? = Regex("/releases/tag/v(\\d+\\.\\d+\\.\\d+)$").find(url)?.groupValues?.get(1)

    /** "0.0.12" > "0.0.9"; aceita prefixo "v". */
    fun versaoMaior(nova: String, atual: String): Boolean {
        fun partes(v: String) = v.removePrefix("v").split(".").map { it.toIntOrNull() ?: 0 }
        val a = partes(nova)
        val b = partes(atual)
        for (i in 0 until maxOf(a.size, b.size)) {
            val x = a.getOrElse(i) { 0 }
            val y = b.getOrElse(i) { 0 }
            if (x != y) return x > y
        }
        return false
    }

    /**
     * Texto que o usuário digitou no campo. Campo vazio costuma devolver a dica ("Message" no
     * WhatsApp) em text sem marcar isShowingHintText; sem esse filtro a dica ia junto no ditado.
     */
    fun textoDoCampo(texto: String?, dica: String?, mostrandoDica: Boolean): String {
        if (mostrandoDica || texto == null) return ""
        return if (!dica.isNullOrEmpty() && texto == dica) "" else texto
    }

    /**
     * Texto do campo depois de inserir o ditado no cursor (ou no lugar da seleção), com espaço
     * antes quando o caractere anterior não for espaço. Devolve o texto novo e a posição do cursor.
     */
    fun inserir(atual: String, ini: Int, fim: Int, ditado: String): Pair<String, Int> {
        val a = if (ini in 0..atual.length) ini else atual.length
        val b = if (fim in a..atual.length) fim else a
        val antes = atual.substring(0, a)
        val espaco = if (antes.isNotEmpty() && !antes.last().isWhitespace()) " " else ""
        val novo = antes + espaco + ditado + atual.substring(b)
        return novo to (a + espaco.length + ditado.length)
    }

    /**
     * A bolha aparece no app do campo em foco? Some só nos apps que o usuário escondeu. Sem pacote
     * conhecido ela aparece (melhor sobrar que faltar), e no próprio RenanTalk sempre: é lá que
     * fica o campo de teste e a lista para trazer a bolha de volta.
     */
    fun bolhaAparece(pacote: String?, escondidos: Set<String>, proprio: String): Boolean =
        pacote.isNullOrEmpty() || pacote == proprio || pacote !in escondidos

    /** Dá para esconder a bolha neste app? Precisa saber qual é, e nunca no próprio RenanTalk. */
    fun podeEsconder(pacote: String?, proprio: String): Boolean =
        !pacote.isNullOrEmpty() && pacote != proprio

    /**
     * O dedo está sobre o alvo "Esconder aqui"? O alvo é o retângulo (esquerda, topo, largura,
     * altura) em pixels de tela; a folga aumenta a área para o dedo não precisar acertar a borda.
     */
    fun sobreAlvo(x: Float, y: Float, esquerda: Int, topo: Int, largura: Int, altura: Int, folga: Int): Boolean =
        x >= esquerda - folga && x <= esquerda + largura + folga &&
            y >= topo - folga && y <= topo + altura + folga
}
