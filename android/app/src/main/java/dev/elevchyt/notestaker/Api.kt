package dev.elevchyt.notestaker

import android.net.Uri
import org.json.JSONObject

/** What the API needs from the screen it is called on. */
interface Host {
    fun withMicPermission(then: (granted: Boolean) -> Unit)
    fun openExternal(url: String)
    fun shareText(title: String, text: String)
    fun batteryExempt(): Boolean
    fun requestBatteryExemption()
    fun installUpdate()
    val updater: Updater
}

/**
 * The routes of notes_taker/server.py that the web UI uses, plus a few that only exist on a phone.
 * Called on a background thread; [reply] may come later, from any thread.
 */
class Api(private val host: Host) {
    fun handle(method: String, path: String, body: JSONObject, reply: (status: Int, body: JSONObject) -> Unit) {
        val uri = Uri.parse(path)
        val parts = uri.pathSegments.drop(1) // "api"
        fun ok(fill: JSONObject.() -> Unit = {}) = reply(200, JSONObject().put("ok", true).apply(fill))
        fun fail(status: Int, message: String) = reply(status, JSONObject().put("ok", false).put("error", message))

        when ("$method ${parts.joinToString("/")}") {
            "GET health" -> return ok { put("version", BuildConfig.VERSION_NAME) }
            "GET state" -> return reply(200, Backend.stateJson())
            "GET config" -> return reply(200, Backend.config.json())
            "PATCH config" -> {
                Backend.config.patch(body)
                Backend.emit("models_changed") // the setup status depends on the chosen models
                return reply(200, Backend.config.json())
            }
            "GET setup/status" -> return reply(200, Backend.setupJson())
            "GET models" -> return reply(200, Models.json(Backend.modelDir))
            "POST setup/install" -> return Backend.download(
                "setup", listOf(Backend.config.whisperModel, Backend.config.llmModel),
            ) { error -> reply(200, JSONObject().put("ok", error == null).put("error", error ?: JSONObject.NULL)) }
            "POST models/download" -> {
                val key = body.optString("key")
                return Backend.download("model:$key", listOf(key)) { error ->
                    reply(200, JSONObject().put("ok", error == null).put("error", error ?: JSONObject.NULL))
                }
            }
            "POST recording/start" -> {
                if (Backend.recording != null) return fail(409, "Already recording")
                if (!Models.has(Backend.modelDir, Backend.config.whisperModel)) return fail(412, "not_set_up")
                return host.withMicPermission { granted ->
                    if (!granted) {
                        fail(403, "Allow the microphone for NotesTaker in Android's settings")
                    } else {
                        try {
                            val session = Backend.start()
                            ok { put("session", session.name) }
                        } catch (e: Exception) {
                            fail(500, e.message ?: e.toString())
                        }
                    }
                }
            }
            "POST recording/stop" -> {
                val wasRunning = Backend.recording != null
                val session = Backend.stop()
                return ok {
                    put("session", session?.name ?: JSONObject.NULL)
                    put("discarded", wasRunning && session == null)
                }
            }
            "GET sessions" -> return reply(
                200,
                Backend.sessions.page(
                    uri.getQueryParameter("offset")?.toIntOrNull()?.coerceAtLeast(0) ?: 0,
                    uri.getQueryParameter("limit")?.toIntOrNull() ?: 0,
                ),
            )
            "POST open-external" -> {
                val url = body.optString("url")
                if (!url.startsWith("https://") && !url.startsWith("http://")) return fail(400, "invalid url")
                host.openExternal(url)
                return ok()
            }
            "GET battery" -> return ok { put("exempt", host.batteryExempt()) }
            "POST battery" -> {
                host.requestBatteryExemption()
                return ok()
            }
            "GET update" -> return reply(200, host.updater.json())
            "POST update/check" -> {
                host.updater.check()
                return reply(200, host.updater.json())
            }
            "POST update/download" -> {
                host.updater.download()
                return reply(200, host.updater.json())
            }
            "POST update/install" -> {
                host.installUpdate()
                return ok()
            }
        }

        val session = if (parts.size in 2..3 && parts[0] == "sessions") Backend.sessions.find(parts[1]) else null
        if (session == null) return fail(404, "not found")
        when ("$method ${parts.getOrElse(2) { "" }}") {
            "GET " -> reply(200, session.detail())
            "DELETE " -> {
                if (session.meta().optBoolean("pending")) return fail(409, "This session is still being worked on")
                session.dir.deleteRecursively()
                Backend.emit("sessions_changed")
                ok()
            }
            "POST summarize" -> {
                Backend.requestSummary(session)
                ok()
            }
            "POST share" -> {
                val text = session.summary().ifBlank { session.transcript() }
                if (text.isBlank()) return fail(400, "Nothing to share yet")
                host.shareText(session.meta().optString("title", session.name), text)
                ok()
            }
            else -> fail(404, "not found")
        }
    }
}
