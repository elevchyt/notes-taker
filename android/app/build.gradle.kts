import java.util.Properties
import java.util.zip.ZipFile

plugins {
    id("com.android.application")
}

// The version lives in notes_taker/__init__.py, shared with the desktop app. The updater compares
// versionName with the GitHub release tag, and Android refuses an update whose versionCode is not
// higher than the installed one, so versionCode is the same numbers packed: 1.3.0 -> 1003000.
val appVersion: String =
    Regex("__version__ = \"([0-9.]+)\"")
        .find(rootProject.file("../notes_taker/__init__.py").readText())!!.groupValues[1]
val appVersionCode: Int = appVersion.split(".").map { it.toInt() }
    .let { (major, minor, patch) -> major * 1_000_000 + minor * 1_000 + patch }

// Every release must be signed with the SAME key, or Android refuses to install the update. The key
// is never committed: android/keystore.properties (gitignored) or the NT_* environment names it.
val keystore = Properties().apply {
    rootProject.file("keystore.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) }
}
fun signing(name: String, env: String): String? = keystore.getProperty(name) ?: System.getenv(env)
val releaseStore = signing("storeFile", "NT_KEYSTORE_FILE")

// Phones are arm64. `-Pabi=x86_64` builds for the emulator instead.
val abi = (findProperty("abi") as String?) ?: "arm64-v8a"
val cpuBackends =
    if (abi == "arm64-v8a") {
        listOf("8.0_1", "8.2_1", "8.2_2", "8.6_1", "9.0_1", "9.2_1", "9.2_2").map { "android_armv$it" }
    } else {
        listOf("x64", "sse42", "haswell")
    }

android {
    namespace = "dev.elevchyt.notestaker"
    compileSdk = 37
    ndkVersion = "29.0.14206865"

    defaultConfig {
        applicationId = "dev.elevchyt.notestaker"
        minSdk = 26
        targetSdk = 36
        versionCode = appVersionCode
        versionName = appVersion
        ndk { abiFilters += abi }
        externalNativeBuild {
            cmake {
                // Always optimized: an unoptimized whisper/llama is unusably slow, even to debug.
                arguments += listOf(
                    "-DCMAKE_BUILD_TYPE=Release",
                    "-DANDROID_STL=c++_shared",
                    "-DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON",
                )
                // Only what is named here is packaged; the CPU backends are found at run time.
                targets += listOf("notestaker") + cpuBackends.map { "ggml-cpu-$it" }
            }
        }
    }

    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.31.6"
        }
    }

    // The web UI is the desktop app's committed build.
    sourceSets["main"].assets.directories.add(layout.buildDirectory.dir("webui").get().asFile.path)

    buildFeatures { buildConfig = true }

    signingConfigs {
        if (releaseStore != null) {
            create("release") {
                storeFile = file(releaseStore)
                storePassword = signing("storePassword", "NT_KEYSTORE_PASSWORD")
                keyAlias = signing("keyAlias", "NT_KEY_ALIAS") ?: "notestaker"
                keyPassword = signing("keyPassword", "NT_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (releaseStore != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    // ggml picks the CPU backend that suits the phone by looking for its .so files on disk, so they
    // have to be extracted at install time.
    packaging { jniLibs { useLegacyPackaging = true } }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint { checkReleaseBuilds = false }
}

val copyWebUi = tasks.register<Sync>("copyWebUi") {
    from(rootProject.file("../notes_taker/webui/dist"))
    into(layout.buildDirectory.dir("webui/webui"))
}
tasks.named("preBuild") { dependsOn(copyWebUi) }

dependencies {
    implementation("androidx.activity:activity:1.13.0")
    implementation("androidx.core:core:1.19.1")
    implementation("androidx.webkit:webkit:1.17.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517")
}

// Without its CPU backends the app installs fine and then cannot load a model, so make sure.
tasks.register("checkNativeLibs") {
    val apk = layout.buildDirectory.file("outputs/apk/release/app-release.apk")
    val expected = (listOf("notestaker", "llama", "whisper", "ggml", "ggml-base") + cpuBackends.map { "ggml-cpu-$it" })
        .map { "lib/$abi/lib$it.so" }
    dependsOn("assembleRelease")
    doLast {
        val names = ZipFile(apk.get().asFile).use { zip -> zip.entries().toList().map { it.name } }
        val missing = expected - names.toSet()
        check(missing.isEmpty()) { "Missing from the APK: $missing" }
    }
}
