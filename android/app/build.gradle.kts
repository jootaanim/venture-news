// 서명키는 GitHub Actions 비밀값(KEYSTORE_B64, KEYSTORE_PASS)에서 받는다. 키 파일은 저장소에 두지 않는다.
plugins { id("com.android.application") }

val ksFile = System.getenv("KEYSTORE_FILE")?.let { file(it) }

android {
    namespace = "io.github.jootaanim.venturenews"
    compileSdk = 35
    defaultConfig {
        applicationId = "io.github.jootaanim.venturenews"
        minSdk = 24
        targetSdk = 35
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "1.0." + (System.getenv("GITHUB_RUN_NUMBER") ?: "0")
    }
    signingConfigs {
        if (ksFile != null && ksFile.exists()) {
            create("release") {
                storeFile = ksFile
                storeType = "pkcs12"
                storePassword = System.getenv("KEYSTORE_PASS")
                keyAlias = "venture"
                keyPassword = System.getenv("KEYSTORE_PASS")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            // 비밀값이 없으면 빌드 서버의 임시 디버그 키로 서명(빌드마다 키가 달라 새 버전은 지우고 다시 설치해야 함)
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.core:core:1.13.1")
}
