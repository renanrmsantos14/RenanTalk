package com.renantalk

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Guarda a chave Groq e o pareamento do microfone do PC cifrados (AES-GCM). A chave AES fica no Android Keystore e nunca sai do aparelho;
 * em SharedPreferences só vai o texto cifrado. allowBackup=false no manifesto: nada vai para backup.
 */
class Cofre(contexto: Context) {
    private val prefs = contexto.getSharedPreferences("cofre", Context.MODE_PRIVATE)

    fun ler(): String = lerOuNulo().orEmpty()

    /** null: há chave guardada, mas o aparelho não conseguiu abrir; diferente de nunca ter cadastrado (""). */
    fun lerOuNulo(): String? = abrir(CAMPO)

    /** false: não ficou guardada. */
    fun salvar(chave: String): Boolean = guardar(CAMPO, chave)

    /** Pareamento do "Microfone do PC": o link lido do QR, que carrega a chave. */
    fun lerMicrofone(): String = lerMicrofoneOuNulo().orEmpty()

    fun lerMicrofoneOuNulo(): String? = abrir(MICROFONE)

    fun salvarMicrofone(pareamento: String): Boolean = guardar(MICROFONE, pareamento)

    /** "" quando nada foi guardado; null quando o que está guardado não abre. */
    private fun abrir(campo: String): String? {
        val salvo = prefs.getString(campo, null) ?: return ""
        return try {
            val bytes = Base64.decode(salvo, Base64.NO_WRAP)
            val cifra = Cipher.getInstance(TRANSFORMACAO)
            cifra.init(Cipher.DECRYPT_MODE, checkNotNull(chaveGuardada()) { "chave do Keystore perdida" }, GCMParameterSpec(128, bytes, 0, IV))
            String(cifra.doFinal(bytes, IV, bytes.size - IV), Charsets.UTF_8)
        } catch (e: Exception) {
            Log.w("RenanTalk", "cofre: \"$campo\" não abriu", e)
            null
        }
    }

    private fun guardar(campo: String, valor: String): Boolean = try {
        val cifra = Cipher.getInstance(TRANSFORMACAO)
        cifra.init(Cipher.ENCRYPT_MODE, chaveGuardada() ?: novaChave())
        val dados = cifra.iv + cifra.doFinal(valor.toByteArray(Charsets.UTF_8))
        // commit: só diz "salvo" depois de estar no disco
        prefs.edit().putString(campo, Base64.encodeToString(dados, Base64.NO_WRAP)).commit()
    } catch (e: Exception) {
        Log.w("RenanTalk", "cofre: \"$campo\" não foi guardado", e)
        false
    }

    private fun chaveGuardada(): SecretKey? =
        KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.getKey(ALIAS, null) as SecretKey?

    private fun novaChave(): SecretKey {
        val gerador = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gerador.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return gerador.generateKey()
    }

    private companion object {
        const val ALIAS = "renantalk-chave-groq"
        const val CAMPO = "groq"
        const val MICROFONE = "microfone-pc"
        const val TRANSFORMACAO = "AES/GCM/NoPadding"
        const val IV = 12
    }
}
