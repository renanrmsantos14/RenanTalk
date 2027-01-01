// Versão vem do workflow de release (-PversaoNome=0.0.N -PversaoData="dd/mm/aaaa HH:mm"); local = "dev".
val versaoNome = (findProperty("versaoNome") as String?) ?: "0.0.0"
val versaoData = (findProperty("versaoData") as String?) ?: "dev"
val (maior, menor, patch) = versaoNome.split(".").map { it.toInt() }

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.renantalk"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.renantalk"
        minSdk = 26
        targetSdk = 35
        versionCode = maxOf(1, maior * 10000 + menor * 100 + patch)
        versionName = versaoNome
        buildConfigField("String", "VERSAO_DATA", "\"$versaoData\"")
    }

    // Keystore só existe no CI (secret) e na máquina do Renan; sem ele o release sai sem assinatura.
    val keystore = System.getenv("ANDROID_KEYSTORE")
    signingConfigs {
        if (keystore != null) {
            create("release") {
                storeFile = file(keystore)
                storePassword = System.getenv("ANDROID_KEYSTORE_SENHA")
                keyAlias = System.getenv("ANDROID_CHAVE_ALIAS")
                keyPassword = System.getenv("ANDROID_CHAVE_SENHA")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            if (keystore != null) signingConfig = signingConfigs.getByName("release")
        }
        debug {
            applicationIdSuffix = ".dev"
        }
    }

    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }

    // Prints das telas sem emulador (src/testDebug/…/*PrintTest.kt): saem em app/build/prints.
    testOptions {
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            it.systemProperty("roborazzi.test.record", "true") // grava o PNG em vez de comparar
            it.maxHeapSize = "2g"
            // só onde o Maven Central recusa o download (VM): aponta um espelho por variável de ambiente
            System.getenv("ROBOLECTRIC_DEPENDENCY_REPO_URL")?.let { url ->
                it.systemProperty("robolectric.dependency.repo.url", url)
            }
        }
    }
}

dependencies {
    implementation("com.google.android.gms:play-services-code-scanner:16.1.0")
    implementation("androidx.core:core:1.13.1") // FileProvider, para compartilhar os áudios não ouvidos
    testImplementation("junit:junit:4.13.2")
    // só no teste debug: o release (testReleaseUnitTest assembleRelease) não depende deles
    testDebugImplementation("org.robolectric:robolectric:4.14.1")
    testDebugImplementation("io.github.takahirom.roborazzi:roborazzi:1.26.0")
}
