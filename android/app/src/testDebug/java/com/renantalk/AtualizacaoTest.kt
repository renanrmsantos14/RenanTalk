package com.renantalk

import android.Manifest
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.provider.Settings
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Atualizar o app não pode perder dados em silêncio nem deixar a aba desligada sem avisar. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class AtualizacaoTest {
    private val app get() = RuntimeEnvironment.getApplication()
    private val bolha get() = ComponentName(app, BolhaService::class.java).flattenToString()
    private val outro = "com.outro/com.outro.Servico"

    @Before fun preparar() {
        ChaveiroFalso.instalar()
        ChaveiroFalso.esquecer()
    }

    @Test fun cofreVazioNaoEIlegivel() {
        assertEquals("", Cofre(app).ler())
        assertEquals("", Cofre(app).lerOuNulo())
        assertEquals("", Cofre(app).lerMicrofoneOuNulo())
    }

    @Test fun cofreGuardaEAbre() {
        assertTrue(Cofre(app).salvar("gsk_teste"))
        assertTrue(Cofre(app).salvarMicrofone("renantalk://mic?teste"))
        assertEquals("gsk_teste", Cofre(app).ler())
        assertEquals("renantalk://mic?teste", Cofre(app).lerMicrofone())
    }

    @Test fun chavePerdidaApareceComoIlegivelESalvarDeNovoResolve() {
        Cofre(app).salvar("gsk_teste")
        Cofre(app).salvarMicrofone("renantalk://mic?teste")
        ChaveiroFalso.esquecer()
        assertEquals("", Cofre(app).ler())
        assertNull(Cofre(app).lerOuNulo())
        assertNull(Cofre(app).lerMicrofoneOuNulo())

        assertTrue(Cofre(app).salvar("gsk_nova"))
        assertEquals("gsk_nova", Cofre(app).ler())
    }

    @Test fun comPermissaoReligaEPreservaOsOutros() {
        anotarLigada(app)
        shadowOf(app).grantPermissions(Manifest.permission.WRITE_SECURE_SETTINGS)
        gravarLista(outro)
        atualizar()
        assertEquals("$outro:$bolha", lista())
        assertEquals(0, avisos())
    }

    @Test fun semPermissaoAvisaESoAvisa() {
        anotarLigada(app)
        gravarLista(outro)
        atualizar()
        assertEquals(outro, lista())
        assertEquals(1, avisos())
    }

    @Test fun quemNuncaLigouNaoRecebeAviso() {
        shadowOf(app).grantPermissions(Manifest.permission.WRITE_SECURE_SETTINGS)
        gravarLista(outro)
        atualizar()
        assertEquals(outro, lista())
        assertEquals(0, avisos())
    }

    private fun atualizar() = AtualizadoReceiver().onReceive(app, Intent(Intent.ACTION_MY_PACKAGE_REPLACED))

    private fun gravarLista(valor: String) = Settings.Secure.putString(
        app.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES, valor)

    private fun lista() = Settings.Secure.getString(
        app.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES)

    private fun avisos() = shadowOf(app.getSystemService(NotificationManager::class.java)).size()
}

/** Como se o serviço tivesse ligado numa instalação diferente da atual. */
internal fun anotarLigada(c: Context) {
    Religar.prefs(c).edit().putLong(Religar.LIGADA_EM, 1L).commit()
}
