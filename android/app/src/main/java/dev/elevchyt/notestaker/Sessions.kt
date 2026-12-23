package dev.elevchyt.notestaker

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** One recording on disk, laid out like the desktop's data/sessions/<timestamp>/ (storage.py). */
class Session(val dir: File) {
    val name: String get() = dir.name
    val audioDir = File(dir, "audio")
    val transcriptFile = File(dir, "transcript.txt")
    val summaryFile = File(dir, "summary.md")
    val recordingFile = File(dir, "recording.m4a")
    private val metaFile = File(dir, "metadata.json")

    fun meta(): JSONObject = runCatching { JSONObject(metaFile.readText()) }.getOrDefault(JSONObject())

    @Synchronized
    fun update(change: JSONObject.() -> Unit) {
        if (!dir.isDirectory) return // discarded meanwhile
        metaFile.writeAtomically(meta().apply(change).toString(2))
    }

    fun chunks(): List<File> =
        audioDir.listFiles { f -> f.name.endsWith(".wav") }?.sortedBy { it.name } ?: emptyList()

    fun appendTranscript(time: String, text: String) {
        if (dir.isDirectory) transcriptFile.appendText("[$time] $text\n")
    }

    fun transcript(): String = if (transcriptFile.exists()) transcriptFile.readText() else ""
    fun summary(): String = if (summaryFile.exists()) summaryFile.readText() else ""

    fun detail(): JSONObject = JSONObject().put("name", name).put("meta", meta())
        .put("transcript", transcript()).put("summary", summary())
        .put("has_audio", recordingFile.exists())

    fun listItem(): JSONObject {
        val m = meta()
        return JSONObject().put("name", name).put("title", m.optString("title", name))
            .put("started_at", m.opt("started_at") ?: JSONObject.NULL)
            .put("duration", duration(m) ?: JSONObject.NULL)
            .put("chunks", m.optInt("chunks")).put("summarized", m.optBoolean("summarized"))
    }

    companion object {
        fun stamp(date: Date = Date()): String = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(date)
        fun clock(date: Date = Date()): String = SimpleDateFormat("HH:mm:ss", Locale.US).format(date)

        fun duration(meta: JSONObject): Long? = runCatching {
            val f = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US)
            ((f.parse(meta.getString("ended_at"))!!.time - f.parse(meta.getString("started_at"))!!.time) / 1000)
                .coerceAtLeast(0)
        }.getOrNull()
    }
}

class SessionStore(private val root: File) {
    fun create(config: Config): Session {
        val started = Session.stamp()
        var dir = File(root, started)
        var n = 2
        while (dir.exists()) dir = File(root, "$started-${n++}")
        val s = Session(dir)
        s.audioDir.mkdirs()
        s.update {
            put("title", "Meeting $started")
            put("started_at", started)
            put("ended_at", JSONObject.NULL)
            put("config", JSONObject().put("language", config.language).put("whisper_model", config.whisperModel))
            put("chunks", 0)
            put("summarized", false)
            put("pending", true)
        }
        return s
    }

    fun list(): List<Session> =
        root.listFiles { f -> f.isDirectory }?.sortedByDescending { it.name }?.map { Session(it) } ?: emptyList()

    /** Names come from the web page, so only a direct child of the folder will do. */
    fun find(name: String): Session? =
        File(root, name).takeIf { it.isDirectory && it.canonicalFile.parentFile == root.canonicalFile }?.let { Session(it) }

    fun page(offset: Int, limit: Int): JSONObject {
        val all = list()
        val items = all.drop(offset).let { if (limit > 0) it.take(limit) else it }
        return JSONObject().put("items", JSONArray(items.map { it.listItem() })).put("total", all.size)
            .put("offset", offset).put("limit", limit).put("has_more", offset + items.size < all.size)
    }
}
