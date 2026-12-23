package dev.elevchyt.notestaker

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/**
 * Updates from the project's GitHub releases. The latest release is checked when the app opens;
 * nothing is downloaded until the user asks. Android then has the user confirm the install, and
 * refuses an APK that is not signed with the same key as the installed one.
 */
class Updater(private val context: Context, private val onChange: (JSONObject) -> Unit) {
    private class Release(val version: String, val url: String, val sha256: String?)

    private var phase = "idle" // idle, checking, none, available, downloading, ready, error
    private var percent = 0
    private var error: String? = null
    private var release: Release? = null
    private var installWanted = false

    private val apk get() = File(context.cacheDir, "updates/$ASSET")

    @Synchronized
    fun json(): JSONObject = JSONObject().put("type", "update").put("phase", phase)
        .put("current", BuildConfig.VERSION_NAME).put("version", release?.version ?: JSONObject.NULL)
        .put("percent", percent).put("error", error ?: JSONObject.NULL)

    private fun set(newPhase: String, message: String? = null) {
        synchronized(this) {
            phase = newPhase
            error = message
        }
        onChange(json())
    }

    /** Blocks on the network. */
    fun check() {
        synchronized(this) { if (phase in listOf("checking", "downloading", "ready")) return }
        set("checking")
        try {
            val latest = JSONObject(Http.getText(LATEST))
            val version = latest.getString("tag_name").removePrefix("v")
            val assets = latest.getJSONArray("assets")
            val asset = (0 until assets.length()).map { assets.getJSONObject(it) }.find { it.getString("name") == ASSET }
            if (asset != null && isNewer(version, BuildConfig.VERSION_NAME)) {
                release = Release(
                    version, asset.getString("browser_download_url"),
                    asset.optString("digest").takeIf { it.startsWith("sha256:") }?.removePrefix("sha256:"),
                )
                set("available")
            } else {
                set("none")
            }
        } catch (e: Exception) {
            set("error", "Could not check for updates: ${e.message}")
        }
    }

    /** Blocks until downloaded. */
    fun download() {
        val r = synchronized(this) {
            val r = release ?: return
            if (phase == "downloading" || phase == "ready") return
            percent = 0
            phase = "downloading"
            r
        }
        onChange(json())
        try {
            // Never resume a part left by some other version.
            apk.parentFile?.deleteRecursively()
            Http.download(r.url, apk) { read, total ->
                val pct = if (total > 0) (read * 100 / total).toInt() else 0
                if (pct != percent) {
                    percent = pct
                    onChange(json())
                }
            }
            if (r.sha256 != null && !sha256(apk).equals(r.sha256, ignoreCase = true)) {
                apk.delete()
                throw IOException("the file was damaged on the way")
            }
            set("ready")
        } catch (e: Exception) {
            set("error", "Could not download the update: ${e.message}")
        }
    }

    /** Main thread. The first time, Android wants the user to allow installs from this app. */
    fun install(activity: Activity) {
        if (phase != "ready") return
        if (!context.packageManager.canRequestPackageInstalls()) {
            installWanted = true
            activity.startActivity(
                Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")),
            )
            return
        }
        installWanted = false
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", apk)
        activity.startActivity(
            Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION),
        )
    }

    /** Back in the app: carry on if the user was away allowing installs. */
    fun resume(activity: Activity) {
        if (installWanted && context.packageManager.canRequestPackageInstalls()) install(activity)
        installWanted = false
    }

    companion object {
        private const val LATEST = "https://api.github.com/repos/elevchyt/notes-taker/releases/latest"
        private const val ASSET = "NotesTaker-android.apk"

        fun isNewer(a: String, b: String): Boolean {
            fun parts(v: String) = v.removePrefix("v").split(".", "-").map { it.toIntOrNull() ?: 0 }
            val x = parts(a)
            val y = parts(b)
            for (i in 0 until maxOf(x.size, y.size)) {
                val d = x.getOrElse(i) { 0 } - y.getOrElse(i) { 0 }
                if (d != 0) return d > 0
            }
            return false
        }

        private fun sha256(file: File): String {
            val md = MessageDigest.getInstance("SHA-256")
            file.inputStream().use { input ->
                val buf = ByteArray(256 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    md.update(buf, 0, n)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) }
        }
    }
}
