package com.renantalk

import android.text.method.PasswordTransformationMethod
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** O campo da chave Groq não mostra o que se digita: `setSingleLine()` depois do tipo senha desfaz a máscara. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = CELULAR)
class ConfigChaveTest {
    @Test fun chaveDigitadaFicaMascarada() {
        ChaveiroFalso.instalar()
        val tela = Robolectric.buildActivity(ConfigActivity::class.java).setup().get()
        val campos = tela.findViewById<View>(android.R.id.content).campos()
        val campo = campos.single { it.hint == "Cole a chave (gsk_…)" }
        campo.setText("gsk_segredo")
        assertTrue(campo.transformationMethod is PasswordTransformationMethod)
        assertFalse("gsk_" in campo.transformationMethod.getTransformation(campo.text, campo).toString())
    }

    private fun View.campos(): List<EditText> = when (this) {
        is EditText -> listOf(this)
        is ViewGroup -> (0 until childCount).flatMap { getChildAt(it).campos() }
        else -> emptyList()
    }
}
