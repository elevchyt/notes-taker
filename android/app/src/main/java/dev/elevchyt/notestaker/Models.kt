package dev.elevchyt.notestaker

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** The models offered on phones: quantized, and all multilingual, so Greek always works. */
object Models {
    class Model(val key: String, val file: String, val url: String, val sizeMb: Int, val desc: String = "")

    private const val HF = "https://huggingface.co"
    private fun whisper(key: String, sizeMb: Int) =
        Model(key, "ggml-$key.bin", "$HF/ggerganov/whisper.cpp/resolve/main/ggml-$key.bin", sizeMb)

    val WHISPER = listOf(
        whisper("base-q5_1", 60),
        whisper("small-q5_1", 190),
        whisper("medium-q5_0", 539),
        whisper("large-v3-turbo-q5_0", 574),
    )
    val LLM = listOf(
        Model(
            "qwen3.5-2b", "Qwen3.5-2B-Q4_K_M.gguf",
            "$HF/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf", 1281,
            "Qwen3.5 2B (201 languages incl. Greek)",
        ),
        Model(
            "qwen3.5-4b", "Qwen3.5-4B-Q4_K_M.gguf",
            "$HF/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf", 2741,
            "Qwen3.5 4B (better notes; needs 8 GB of RAM or more)",
        ),
    )
    const val DEFAULT_WHISPER = "small-q5_1"
    const val SMALL_LLM = "qwen3.5-2b"
    const val LARGE_LLM = "qwen3.5-4b"

    /** The larger model writes clearly better notes, but only fits phones sold with 8 GB (7.3+ reported). */
    fun defaultLlm(totalMemory: Long) = if (totalMemory > 7_000_000_000) LARGE_LLM else SMALL_LLM

    fun find(key: String): Model? = (WHISPER + LLM).find { it.key == key }

    fun path(dir: File, model: Model) = File(dir, model.file)

    fun has(dir: File, key: String): Boolean = find(key)?.let { path(dir, it).exists() } ?: false

    fun json(dir: File): JSONObject {
        fun list(models: List<Model>) = JSONArray(models.map {
            JSONObject().put("key", it.key).put("size_mb", it.sizeMb).put("desc", it.desc)
                .put("multilingual", true).put("downloaded", path(dir, it).exists())
        })
        return JSONObject().put("whisper", list(WHISPER)).put("llm", list(LLM))
            .put("default_whisper", DEFAULT_WHISPER).put("default_llm", SMALL_LLM)
    }
}

object Http {
    fun open(url: String): HttpURLConnection = (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 15_000
        readTimeout = 30_000
        setRequestProperty("User-Agent", "NotesTaker-Android")
    }

    fun getText(url: String): String {
        val c = open(url)
        try {
            if (c.responseCode != 200) throw IOException("The server answered ${c.responseCode}")
            return c.inputStream.bufferedReader().use { it.readText() }
        } finally {
            c.disconnect()
        }
    }

    /**
     * Downloads to `<dest>.part` and renames when complete. A dropped connection is resumed where it
     * stopped, both within this call and the next time it is made.
     */
    fun download(url: String, dest: File, onProgress: (read: Long, total: Long) -> Unit) {
        dest.parentFile?.mkdirs()
        val part = File(dest.path + ".part")
        var failures = 0
        while (true) {
            val before = part.length()
            try {
                fetch(url, part, onProgress)
                break
            } catch (e: IOException) {
                // Only count attempts that got nowhere: a slow, flaky link still finishes.
                failures = if (part.length() > before) 0 else failures + 1
                if (failures >= 4) throw e
                Thread.sleep(2_000L * (failures + 1))
            }
        }
        if (!part.renameTo(dest)) throw IOException("Could not save ${dest.name}")
    }

    private fun fetch(url: String, part: File, onProgress: (Long, Long) -> Unit) {
        val have = part.length()
        val c = open(url)
        try {
            if (have > 0) c.setRequestProperty("Range", "bytes=$have-")
            val code = c.responseCode
            if (code == 416) {
                part.delete()
                throw IOException("The partial download was no longer valid")
            }
            if (code != 200 && code != 206) throw IOException("The download server answered $code")
            var read = if (code == 206) have else 0L
            val total = c.contentLengthLong.let { if (it < 0) 0 else it + read }
            val free = part.parentFile!!.usableSpace
            if (total > 0 && total - read > free) {
                throw OutOfSpace("Not enough free space: ${(total - read) / 1_000_000} MB needed, ${free / 1_000_000} MB free")
            }
            FileOutputStream(part, code == 206).use { out ->
                c.inputStream.use { input ->
                    val buf = ByteArray(256 * 1024)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        read += n
                        onProgress(read, total)
                    }
                }
                out.fd.sync()
            }
            if (total > 0 && read != total) throw IOException("The connection dropped")
        } finally {
            c.disconnect()
        }
    }

    /** Not an IOException: retrying does not help. */
    class OutOfSpace(message: String) : RuntimeException(message)
}
