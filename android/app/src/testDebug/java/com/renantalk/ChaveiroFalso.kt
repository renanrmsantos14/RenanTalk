package com.renantalk

import java.io.InputStream
import java.io.OutputStream
import java.security.Key
import java.security.KeyStoreSpi
import java.security.Provider
import java.security.SecureRandom
import java.security.Security
import java.security.cert.Certificate
import java.security.spec.AlgorithmParameterSpec
import java.util.Collections
import java.util.Date
import javax.crypto.KeyGeneratorSpi
import javax.crypto.SecretKey
import javax.crypto.spec.SecretKeySpec

/** O Robolectric não tem o Android Keystore: provedor "AndroidKeyStore" em memória, só para os testes. */
object ChaveiroFalso {
    private val chaves = mutableMapOf<String, SecretKey>()
    private const val ALIAS = "renantalk-chave-groq" // o mesmo do Cofre

    fun instalar() {
        if (Security.getProvider("AndroidKeyStore") != null) return
        Security.addProvider(object : Provider("AndroidKeyStore", 1.0, "falso, só teste") {
            init {
                put("KeyStore.AndroidKeyStore", Chaveiro::class.java.name)
                put("KeyGenerator.AES", Gerador::class.java.name)
            }
        })
    }

    /** O que acontece quando o aparelho perde a chave: o texto cifrado fica, mas nada mais o abre. */
    fun esquecer() = chaves.clear()

    class Gerador : KeyGeneratorSpi() {
        override fun engineInit(aleatorio: SecureRandom?) = Unit
        override fun engineInit(spec: AlgorithmParameterSpec?, aleatorio: SecureRandom?) = Unit
        override fun engineInit(bits: Int, aleatorio: SecureRandom?) = Unit
        override fun engineGenerateKey(): SecretKey =
            SecretKeySpec(ByteArray(32) { 7 }, "AES").also { chaves[ALIAS] = it }
    }

    class Chaveiro : KeyStoreSpi() {
        override fun engineGetKey(alias: String, senha: CharArray?): Key? = chaves[alias]
        override fun engineLoad(entrada: InputStream?, senha: CharArray?) = Unit
        override fun engineStore(saida: OutputStream?, senha: CharArray?) = Unit
        override fun engineAliases() = Collections.enumeration(chaves.keys)
        override fun engineContainsAlias(alias: String) = alias in chaves
        override fun engineSize() = chaves.size
        override fun engineIsKeyEntry(alias: String) = alias in chaves
        override fun engineIsCertificateEntry(alias: String) = false
        override fun engineGetCertificateChain(alias: String): Array<Certificate>? = null
        override fun engineGetCertificate(alias: String): Certificate? = null
        override fun engineGetCertificateAlias(cert: Certificate?): String? = null
        override fun engineGetCreationDate(alias: String) = Date()
        override fun engineSetKeyEntry(a: String, chave: Key?, senha: CharArray?, cadeia: Array<out Certificate>?) = Unit
        override fun engineSetKeyEntry(alias: String, chave: ByteArray?, cadeia: Array<out Certificate>?) = Unit
        override fun engineSetCertificateEntry(alias: String, cert: Certificate?) = Unit
        override fun engineDeleteEntry(alias: String) { chaves.remove(alias) }
    }
}
