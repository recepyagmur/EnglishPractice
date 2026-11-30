import java.util.Properties

plugins {
    id("com.android.application")
}

// The signing key stays outside the repository: dev/tools/build_android.py passes -PepSigning=<signing.properties>
// (storeFile, storePassword, keyAlias, keyPassword). Without it the release APK is not signed.
val signingFile = (findProperty("epSigning") as String?)?.let { file(it) }
val signing = Properties().apply { signingFile?.takeIf { it.exists() }?.inputStream()?.use { load(it) } }

android {
    namespace = "io.github.recepyagmur.englishpractice"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.recepyagmur.englishpractice"
        minSdk = 26
        targetSdk = 35
        versionCode = (findProperty("epVersionCode") as String?)?.toInt() ?: 1
        versionName = (findProperty("epVersionName") as String?) ?: "1.0.0"
    }

    signingConfigs {
        if (signing.isNotEmpty()) {
            create("release") {
                storeFile = file(signing.getProperty("storeFile"))
                storePassword = signing.getProperty("storePassword")
                keyAlias = signing.getProperty("keyAlias")
                keyPassword = signing.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (signing.isNotEmpty()) signingConfig = signingConfigs.getByName("release")
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    androidResources {
        // Pyodide's files are read as they are (the WebView streams them): no need to unpack on the phone.
        noCompress += listOf("wasm", "whl", "zip")
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("com.google.android.gms:play-services-auth:21.3.0")
}
