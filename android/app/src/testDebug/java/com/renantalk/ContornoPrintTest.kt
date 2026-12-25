package com.renantalk

import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** SDK 30: sem janela não há raio de canto do aparelho, e abaixo do 31 a View usa os 28 dp. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [30], qualifiers = CELULAR)
open class ContornoPrintTest {
    private val altura = 2340

    private fun print(nome: String, estado: ContornoView.Estado, ms: Int, voz: Float = 0f) {
        val luz = ContornoView(RuntimeEnvironment.getApplication()).apply {
            dimensionar(LARGURA, altura)
            // FIM só existe depois de uma gravação
            if (estado == ContornoView.Estado.FIM) {
                definir(ContornoView.Estado.PROC)
                rodar(480)
            }
            definir(estado)
            audio(voz)
            rodar(ms)
        }
        salvarSobreApps("contorno-$nome", altura) { luz.draw(it) }
    }

    @Test fun gravandoSilencio() = print("gravando-silencio", ContornoView.Estado.REC, 640)

    @Test fun gravandoVoz() = print("gravando-voz", ContornoView.Estado.REC, 640, voz = 0.9f)

    @Test fun abrindo() = print("abrindo", ContornoView.Estado.REC, 112, voz = 0.4f)

    @Test fun escrevendo() = print("escrevendo", ContornoView.Estado.PROC, 1328)

    @Test fun fim() = print("fim", ContornoView.Estado.FIM, 192)

    @Test fun erro() = print("erro", ContornoView.Estado.ERRO, 320)
}

/** Os mesmos prints com o celular no tema claro (`-claro` no nome). */
@Config(qualifiers = CELULAR_CLARO)
class ContornoClaroPrintTest : ContornoPrintTest()
