// Maestro TV uygulamasi (com.ubden.maestro.tv). Yerli kitaplik yok (saf Kotlin/Java): 32 bit armeabi-v7a
// televizyonda ABI'den bagimsiz calisir.
//
// Yayin APK'sinin imzasi (v2 + v3) sessizce secilmez; uc yoldan biri acikca istenir:
//   MAESTRO_TV_KEYSTORE (dosya) + MAESTRO_TV_KEYSTORE_PAROLA, MAESTRO_TV_TAKMA_AD, MAESTRO_TV_ANAHTAR_PAROLA: gercek anahtar
//   -Pimza=deneme  hata ayiklama anahtari; yalniz DENEME: gercek anahtarla imzali surum bunun uzerine kurulamaz
//   -Pimza=yok     imzasiz (app-release-unsigned.apk); ayri bir adim apksigner ile imzalar
// Hicbiri yoksa yayin APK'si uretilmez (hata). Birim sinamalari bunlarin hicbirini istemez.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val surumAdi = "0.5.0"
val surumKodu = 12

// Kod ekraninda hazir gelen merkez adresi (bos: kullanici yazar). -Pmerkez=... ya da MAESTRO_TV_MERKEZ.
val merkez = (providers.gradleProperty("merkez").orNull ?: System.getenv("MAESTRO_TV_MERKEZ") ?: "").trim()
require(merkez.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._/-]*)?").matches(merkez)) {
    "merkez https adresi olmali (or. https://maestro.example.com/pwa/ajan)"
}

val imzaDosyasi: String? = System.getenv("MAESTRO_TV_KEYSTORE")?.takeIf { it.isNotBlank() }
val imzaKipi: String = providers.gradleProperty("imza").orNull?.trim() ?: ""
require(imzaKipi in setOf("", "deneme", "yok")) { "-Pimza yalniz 'deneme' ya da 'yok' olabilir (verilen: '$imzaKipi')" }
require(imzaDosyasi == null || imzaKipi.isEmpty()) { "MAESTRO_TV_KEYSTORE ile -Pimza=$imzaKipi birlikte verilmez" }
gradle.taskGraph.whenReady {
    val yayinPaketi = setOf("packageRelease", "assembleRelease", "bundleRelease", "installRelease").map { ":app:$it" }
    if (imzaDosyasi == null && imzaKipi.isEmpty() && allTasks.any { it.path in yayinPaketi }) {
        throw GradleException("Yayin APK'si icin imza anahtari yok (MAESTRO_TV_KEYSTORE). " +
            "Deneme icin -Pimza=deneme, imzasiz cikti icin -Pimza=yok verin.")
    }
}

android {
    namespace = "com.ubden.maestro.tv"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.ubden.maestro.tv"
        // Hedef Fire OS 8 = Android 11 (SDK 30); 31+ davranis degisiklikleri bilerek alinmadi. Fire OS 7 (SDK 28) icin
        // dusurulecekse AudioFocusRequest (26+) disinda engel yok.
        minSdk = 30
        targetSdk = 30
        versionCode = surumKodu
        versionName = surumAdi
        buildConfigField("String", "VARSAYILAN_MERKEZ", "\"$merkez\"")
    }

    signingConfigs {
        create("yayin") {
            if (imzaDosyasi != null) {
                storeFile = file(imzaDosyasi)
                storePassword = System.getenv("MAESTRO_TV_KEYSTORE_PAROLA")
                keyAlias = System.getenv("MAESTRO_TV_TAKMA_AD")
                keyPassword = System.getenv("MAESTRO_TV_ANAHTAR_PAROLA")
            }
            enableV1Signing = false
            enableV2Signing = true
            enableV3Signing = true
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            signingConfig = when {
                imzaDosyasi != null -> signingConfigs.getByName("yayin")
                imzaKipi == "deneme" -> signingConfigs.getByName("debug")
                else -> null
            }
            buildConfigField("boolean", "WEBVIEW_HATA_AYIKLAMA", "false")
            buildConfigField("boolean", "DENEME_IMZASI", if (imzaKipi == "deneme") "true" else "false")
        }
        getByName("debug") {
            buildConfigField("boolean", "WEBVIEW_HATA_AYIKLAMA", "true")
            buildConfigField("boolean", "DENEME_IMZASI", "true")
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    lint {
        // targetSdk 30 bilerek (Fire OS 8); Play'in hedef SDK kurali bu uygulamaya uygulanmaz.
        disable += setOf("ExpiredTargetSdkVersion", "OldTargetApi")
        checkReleaseBuilds = false
        abortOnError = false
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }

    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}", "/META-INF/*.kotlin_module")
    }
}

dependencies {
    // OkHttp (Apache-2.0): merkez WebSocket'i ve vekilin merkeze giden HTTP/WebSocket baglantilari.
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    testImplementation("junit:junit:4.13.2")
    // Android'in org.json'u birim sinamasinda bos (stub); gercegi yalniz sinamada.
    testImplementation("org.json:json:20240303")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}
