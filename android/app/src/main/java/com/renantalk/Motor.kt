package com.renantalk

/** O TinyASR em Rust (android/motor). Use por [Offline], que cuida do arquivo, da memória e da linha de execução. */
internal object Motor {
    /** false se este APK não traz o motor para o processador do celular. */
    val disponivel: Boolean by lazy { runCatching { System.loadLibrary("renantalk_motor") }.isSuccess }

    /** Devolve o motor carregado; lança RuntimeException com o motivo. Prende a linha atual aos núcleos rápidos. */
    @JvmStatic external fun carregar(modelo: String, vad: String): Long

    /** pcm = PCM 16 bits little-endian mono, 16 kHz; termos = um por linha. Vazio quando não há fala. */
    @JvmStatic external fun transcrever(motor: Long, pcm: ByteArray, termos: String): String

    /** true interrompe a transcrição em andamento (ela devolve o que já ouviu); de qualquer linha. */
    @JvmStatic external fun parar(sim: Boolean)

    @JvmStatic external fun soltar(motor: Long)
}
