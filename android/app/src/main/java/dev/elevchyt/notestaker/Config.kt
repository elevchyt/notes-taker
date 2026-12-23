package dev.elevchyt.notestaker

import org.json.JSONObject
import java.io.File
import java.util.Locale

/**
 * Settings, in the same shape as the desktop's config.json (notes_taker/config.py) so the web UI
 * reads both. Only the keys that mean something on a phone are present.
 */
class Config(private val file: File, defaultLlm: String = Models.SMALL_LLM) {
    private val data: JSONObject = defaults(defaultLlm)

    init {
        if (file.exists()) runCatching { merge(data, JSONObject(file.readText())) }
    }

    val language: String get() = data.getString("language")
    val whisperModel: String get() = data.getString("whisper_model")
    val llmModel: String get() = data.getJSONObject("summarizer").getString("local_model")
    val extraInstructions: String get() = data.getJSONObject("summarizer").optString("extra_instructions")
    val chunkSeconds: Int get() = data.getJSONObject("audio").getInt("chunk_seconds").coerceIn(5, 28)
    val keepAudio: Boolean get() = data.getJSONObject("storage").getBoolean("keep_audio")
    val autoSummarize: Boolean get() = data.getBoolean("auto_summarize_on_stop")

    @Synchronized
    fun json() = JSONObject(data.toString())

    /** Applies `{"dotted.key": value}` updates and saves. */
    @Synchronized
    fun patch(updates: JSONObject) {
        for (key in updates.keys()) {
            val parts = key.split(".")
            var node = data
            for (part in parts.dropLast(1)) {
                node = node.optJSONObject(part) ?: JSONObject().also { new -> node.put(part, new) }
            }
            node.put(parts.last(), updates.get(key))
        }
        file.writeAtomically(data.toString(2))
    }

    private fun merge(into: JSONObject, from: JSONObject) {
        for (key in from.keys()) {
            val value = from.get(key)
            val existing = into.opt(key)
            if (value is JSONObject && existing is JSONObject) merge(existing, value) else into.put(key, value)
        }
    }

    companion object {
        fun defaults(llm: String, deviceLanguage: String = Locale.getDefault().language): JSONObject = JSONObject(
            """
            {
              "language": "${if (deviceLanguage == "el") "el" else "auto"}",
              "whisper_model": "${Models.DEFAULT_WHISPER}",
              "summarizer": {
                "backend": "local",
                "local_model": "$llm",
                "extra_instructions": ""
              },
              "audio": { "capture_mic": true, "capture_system": false, "chunk_seconds": 15 },
              "storage": { "keep_audio": true },
              "sharing": { "pastebin_api_key": "" },
              "auto_summarize_on_stop": true,
              "start_on_login": false
            }
            """,
        )
    }
}

/** Replaces the file in one step, so a killed process never leaves half of it. */
fun File.writeAtomically(text: String) {
    parentFile?.mkdirs()
    val tmp = File(path + ".tmp")
    tmp.writeText(text)
    if (!tmp.renameTo(this)) throw java.io.IOException("Could not write $name")
}
