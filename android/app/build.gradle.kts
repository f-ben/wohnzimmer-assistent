import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "de.wohnzimmer.assistent"
    // Compose 1.13 verlangt API 37.1 (Minor-Version); AGP lädt die Plattform bei Bedarf selbst
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "de.wohnzimmer.assistent"
        minSdk = 26
        targetSdk = 37
        versionCode = 1
        versionName = "0.3"
    }

    // Eigener Schlüssel für die Release-APK: android/keystore.properties (nicht im Git, siehe docs/ANDROID_APP.md).
    // Fehlt die Datei, wird mit dem Debug-Schlüssel signiert – zum Ausprobieren reicht das.
    val schluesselDatei = rootProject.file("keystore.properties")
    signingConfigs {
        if (schluesselDatei.exists()) {
            val p = Properties().apply { schluesselDatei.inputStream().use { load(it) } }
            create("eigen") {
                storeFile = rootProject.file(p.getProperty("storeFile"))
                storePassword = p.getProperty("storePassword")
                keyAlias = p.getProperty("keyAlias")
                keyPassword = p.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("eigen") ?: signingConfigs.getByName("debug")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.datastore.preferences)
    implementation(libs.androidx.lifecycle.process)
    implementation(libs.androidx.work.runtime.ktx)
    implementation(libs.androidx.glance.appwidget)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.okhttp)
    implementation(libs.coil.compose)          // Bilder im Chat
    implementation(libs.coil.network.okhttp)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.play.services.code.scanner)
    // Der QR-Scanner bringt Fragment 1.0.0 mit; zu alt für die Ergebnis-API der Erlaubnis-Abfragen
    implementation(libs.androidx.fragment)
    debugImplementation(libs.compose.ui.tooling)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
}
