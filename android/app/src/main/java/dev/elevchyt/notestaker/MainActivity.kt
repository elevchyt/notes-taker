package dev.elevchyt.notestaker

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.InputStream
import java.util.concurrent.Executors

/**
 * Shows the web UI (notes_taker/webui) and answers it. The page posts `{id, method, path, body}`
 * and gets `{id, status, body}` back; events arrive as `{event}` (webui/src/lib/native.ts).
 */
class MainActivity : ComponentActivity(), Host {
    private lateinit var web: WebView
    private val main = Handler(Looper.getMainLooper())
    private val pool = Executors.newCachedThreadPool()
    private val api = Api(this)
    private var page: JavaScriptReplyProxy? = null
    private val onEvent: (JSONObject) -> Unit = { event -> send(JSONObject().put("event", event)) }

    override val updater by lazy { sharedUpdater ?: Updater(applicationContext) { Backend.emitRaw(it) }.also { sharedUpdater = it } }

    private var micCallback: ((Boolean) -> Unit)? = null
    private val askMic = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        micCallback?.invoke(Backend.hasMicPermission())
        micCallback = null
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        val dark = SystemBarStyle.dark(Color.TRANSPARENT)
        enableEdgeToEdge(dark, dark)
        super.onCreate(savedInstanceState)

        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            setContentView(TextView(this).apply {
                text = "NotesTaker needs a newer Android System WebView. Update it in the Play Store, then open the app again."
                setTextColor(Color.WHITE)
                setPadding(64, 256, 64, 64)
            })
            return
        }

        val assets = WebViewAssetLoader.Builder()
            .addPathHandler("/", WebUi(this))
            .build()
        web = WebView(this).apply {
            setBackgroundColor(BACKGROUND)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.textZoom = 100
            overScrollMode = WebView.OVER_SCROLL_NEVER
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                    audioResponse(request) ?: assets.shouldInterceptRequest(request.url)

                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (request.url.host == WebViewAssetLoader.DEFAULT_DOMAIN) return false
                    openExternal(request.url.toString())
                    return true
                }
            }
        }
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
        WebViewCompat.addWebMessageListener(web, "NotesTakerAndroid", setOf(ORIGIN)) { _, message, _, isMainFrame, reply ->
            if (isMainFrame) message.data?.let { onMessage(JSONObject(it), reply) }
        }

        // The bars, the camera cutout and the keyboard push the page in.
        val frame = FrameLayout(this).apply {
            setBackgroundColor(BACKGROUND)
            addView(web)
        }
        ViewCompat.setOnApplyWindowInsetsListener(frame) { v, insets ->
            val i = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime(),
            )
            v.setPadding(i.left, i.top, i.right, i.bottom)
            WindowInsetsCompat.CONSUMED
        }
        setContentView(frame)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                web.evaluateJavascript("window.notesTakerBack ? window.notesTakerBack() : false") { handled ->
                    if (handled != "true") moveTaskToBack(true)
                }
            }
        })

        Backend.listen(onEvent)
        web.loadUrl("$ORIGIN/index.html")
        pool.execute {
            Backend.recover()
            updater.check()
        }
    }

    override fun onResume() {
        super.onResume()
        updater.resume(this)
        if (::web.isInitialized) pool.execute { sync() }
    }

    override fun onDestroy() {
        Backend.unlisten(onEvent)
        page = null
        if (::web.isInitialized) web.destroy()
        pool.shutdown()
        super.onDestroy()
    }

    // ---- the page -------------------------------------------------------------------------------

    private fun onMessage(message: JSONObject, reply: JavaScriptReplyProxy) {
        if (message.has("hello")) {
            page = reply
            pool.execute { sync() }
            return
        }
        val id = message.getInt("id")
        fun answer(status: Int, body: JSONObject) =
            send(JSONObject().put("id", id).put("status", status).put("body", body))
        pool.execute {
            try {
                api.handle(message.getString("method"), message.getString("path"), message.optJSONObject("body") ?: JSONObject(), ::answer)
            } catch (e: Exception) {
                answer(500, JSONObject().put("ok", false).put("error", e.message ?: e.toString()))
            }
        }
    }

    /** Everything a page that was away, or is new, may have missed. */
    private fun sync() {
        onEvent(Backend.stateJson())
        onEvent(JSONObject().put("type", "transcript_sync").put("lines", Backend.liveTranscript()))
        onEvent(Backend.setupJson().put("type", "setup"))
        onEvent(updater.json())
    }

    private fun send(message: JSONObject) {
        main.post { page?.postMessage(message.toString()) }
    }

    /** The session's recording, with the byte ranges the audio player needs to seek. */
    private fun audioResponse(request: WebResourceRequest): WebResourceResponse? {
        val parts = request.url.pathSegments
        if (request.url.host != WebViewAssetLoader.DEFAULT_DOMAIN || parts.size != 4 || parts[1] != "sessions" || parts[3] != "audio") return null
        val file = Backend.sessions.find(parts[2])?.recordingFile?.takeIf { it.exists() }
            ?: return WebResourceResponse("text/plain", "utf-8", 404, "Not Found", emptyMap(), "".byteInputStream())
        val size = file.length()
        val range = request.requestHeaders.entries.find { it.key.equals("Range", ignoreCase = true) }?.value
            ?.let { Regex("bytes=(\\d+)-(\\d*)").find(it) }
        val from = range?.groupValues?.get(1)?.toLongOrNull() ?: 0L
        val to = (range?.groupValues?.get(2)?.toLongOrNull() ?: (size - 1)).coerceAtMost(size - 1)
        if (from > to) {
            return WebResourceResponse("audio/mp4", null, 416, "Range Not Satisfiable", mapOf("Content-Range" to "bytes */$size"), "".byteInputStream())
        }
        val headers = mutableMapOf("Accept-Ranges" to "bytes", "Content-Length" to "${to - from + 1}")
        if (range != null) headers["Content-Range"] = "bytes $from-$to/$size"
        return WebResourceResponse(
            "audio/mp4", null, if (range != null) 206 else 200, if (range != null) "Partial Content" else "OK",
            headers, FileSlice(file, from, to - from + 1),
        )
    }

    // ---- Host -----------------------------------------------------------------------------------

    override fun withMicPermission(then: (Boolean) -> Unit) {
        if (Backend.hasMicPermission()) return then(true)
        main.post {
            micCallback = then
            val wanted = mutableListOf(Manifest.permission.RECORD_AUDIO)
            // For the recording notification and its Stop button; recording works without it.
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) wanted += Manifest.permission.POST_NOTIFICATIONS
            askMic.launch(wanted.toTypedArray())
        }
    }

    override fun openExternal(url: String) {
        main.post {
            try {
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            } catch (_: ActivityNotFoundException) {
            }
        }
    }

    override fun shareText(title: String, text: String) {
        main.post {
            val send = Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_SUBJECT, title).putExtra(Intent.EXTRA_TEXT, text)
            startActivity(Intent.createChooser(send, null))
        }
    }

    override fun batteryExempt() =
        getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)

    @SuppressLint("BatteryLife") // a recorder that must survive hours with the screen off
    override fun requestBatteryExemption() {
        main.post {
            try {
                startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
            } catch (_: ActivityNotFoundException) {
                startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            }
        }
    }

    override fun installUpdate() {
        main.post { updater.install(this) }
    }

    private companion object {
        const val ORIGIN = "https://${WebViewAssetLoader.DEFAULT_DOMAIN}"
        val BACKGROUND = Color.rgb(9, 9, 11)
        var sharedUpdater: Updater? = null // outlives the activity, like a download it is running
    }
}

/** Serves the built web UI out of the APK. */
private class WebUi(activity: MainActivity) : WebViewAssetLoader.PathHandler {
    private val assets = WebViewAssetLoader.AssetsPathHandler(activity)
    override fun handle(path: String): WebResourceResponse? = assets.handle("webui/$path")
}

private class FileSlice(file: File, from: Long, private var left: Long) : InputStream() {
    private val input = FileInputStream(file).apply { channel.position(from) }

    override fun read(): Int {
        val one = ByteArray(1)
        return if (read(one, 0, 1) < 0) -1 else one[0].toInt() and 0xFF
    }

    override fun read(b: ByteArray, off: Int, len: Int): Int {
        if (len == 0) return 0
        if (left <= 0) return -1
        val n = input.read(b, off, minOf(len.toLong(), left).toInt())
        if (n > 0) left -= n
        return n
    }

    override fun available(): Int = left.coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
    override fun close() = input.close()
}
