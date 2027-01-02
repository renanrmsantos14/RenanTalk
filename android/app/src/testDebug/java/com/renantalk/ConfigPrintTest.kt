package com.renantalk

import android.Manifest
import android.app.NotificationManager
import android.content.ComponentName
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.provider.Settings
import android.view.View.MeasureSpec
import android.view.ViewGroup
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.time.Duration

/** A tela inteira do app, na altura do conteúdo (sem cortar no tamanho do celular). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = CELULAR)
open class ConfigPrintTest {
    private val app get() = RuntimeEnvironment.getApplication()

    @Test fun recemInstalado() {
        ChaveiroFalso.instalar()
        print("recem-instalado")
    }

    @Test fun tudoPronto() = tudoPronto("tudo-pronto")

    private fun tudoPronto(nome: String) {
        ChaveiroFalso.instalar()
        shadowOf(app).grantPermissions(Manifest.permission.RECORD_AUDIO)
        Settings.Secure.putString(app.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ComponentName(app, BolhaService::class.java).flattenToString())
        Cofre(app).salvar("gsk_teste_print_1234")
        // pareamento fictício: só para a seção aparecer como "pareado, desligado"
        Cofre(app).salvarMicrofone("renantalk://mic?teste")
        Vocabulario(app).run { adicionar("Betinhos"); adicionar("Dataverse"); adicionar("Guarulhos") }
        app.getSharedPreferences(BolhaService.PREFS, 0).edit()
            .putStringSet(BolhaService.ESCONDIDOS, setOf("com.banco.exemplo", "com.jogo.exemplo")).commit()
        print(nome)
    }

    /** PC pareado e notificação negada: o aviso entra nos passos, sem tirar o "Pronto.". */
    @Test fun semNotificacao() {
        shadowOf(app.getSystemService(NotificationManager::class.java)).setNotificationsEnabled(false)
        tudoPronto("sem-notificacao")
    }

    /** Microfone indo para o PC: interruptor aceso e a linha "Conectado". */
    @Test fun microfoneEmUso() {
        ChaveiroFalso.instalar()
        shadowOf(app).grantPermissions(Manifest.permission.RECORD_AUDIO)
        Cofre(app).salvar("gsk_teste_print_1234")
        Cofre(app).salvarMicrofone("renantalk://mic?h=10.255.255.1&k=AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8")
        val estado = MicService::class.java.getDeclaredField("estado").apply { isAccessible = true }
        try {
            check(Pedidos.pedir(app))
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(3500)) // sem resposta: transmite como PC antigo
            check(Pedidos.emUso && !Pedidos.aguardando)
            estado.set(null, MicProtocolo.Estado.CONECTADO)
            print("microfone-em-uso")
        } finally {
            estado.set(null, MicProtocolo.Estado.DESLIGADO)
            Pedidos.parar()
        }
    }

    private fun print(nome: String) {
        val tela = Robolectric.buildActivity(ConfigActivity::class.java).setup().get()
        val raiz = tela.findViewById<ViewGroup>(android.R.id.content).getChildAt(0)
        val largura = MeasureSpec.makeMeasureSpec(LARGURA, MeasureSpec.EXACTLY)
        raiz.measure(largura, MeasureSpec.UNSPECIFIED)
        val altura = maxOf(raiz.measuredHeight, app.resources.displayMetrics.heightPixels)
        raiz.dimensionar(LARGURA, altura)
        val imagem = Bitmap.createBitmap(LARGURA, altura, Bitmap.Config.ARGB_8888)
        val pintura = Canvas(imagem)
        pintura.drawColor(tela.getColor(R.color.fundo))
        raiz.draw(pintura)
        salvarPrint("tela-$nome", imagem)
    }
}

/** Os mesmos prints com o celular no tema claro (`-claro` no nome). */
@Config(qualifiers = CELULAR_CLARO)
class ConfigClaroPrintTest : ConfigPrintTest()
