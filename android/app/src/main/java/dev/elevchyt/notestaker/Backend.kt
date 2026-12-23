package dev.elevchyt.notestaker

import android.Manifest
import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.Context
import android.content.pm.PackageManager
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.Executors
import kotlin.math.max

/**
 * The phone's stand-in for the desktop's Python server (engine.py + server.py): recording,
 * transcription, summaries and downloads. It belongs to the process, not to the activity, so work
 * carries on with the screen off or the app swiped away, for as long as [NoteService] runs.
 *
 * One worker thread owns the engines. While a recording runs it transcribes that; otherwise it
 * finishes stopped recordings from [queue], one at a time. Starting a recording interrupts a
 * summary, which goes back to the queue.
 */
@SuppressLint("StaticFieldLeak") // the application context
object Backend {
    private const val TAG = "NotesTaker"
    private const val MIN_RECORDING_MS = 6_000
    private const val LLM_CONTEXT = 8192
    private const val SUMMARY_TOKENS = 1400
    private const val PART_TOKENS = 700

    private class Job(val session: Session, val summarize: Boolean)
    private class Aborted : Exception()

    lateinit var context: Context private set
    lateinit var config: Config private set
    lateinit var sessions: SessionStore private set
    lateinit var modelDir: File private set

    private val lock = Object()
    private val queue = ArrayDeque<Job>()
    private var worker: Thread? = null
    private var recorder: Recorder? = null
    private var startedAt = 0L
    private var download: String? = null
    private var working: String? = null
    private val downloads = Executors.newSingleThreadExecutor()
    private val listeners = CopyOnWriteArraySet<(JSONObject) -> Unit>()

    @Volatile var recording: Session? = null
        private set

    // Touched by the worker thread only.
    private var whisper = 0L
    private var whisperKey = ""

    /** What the user should see happening besides recording, e.g. "Summarizing". */
    val busy: String? get() = working ?: download

    fun init(appContext: Context) {
        context = appContext
        val files = appContext.filesDir
        val memory = ActivityManager.MemoryInfo()
        appContext.getSystemService(ActivityManager::class.java).getMemoryInfo(memory)
        config = Config(File(files, "config.json"), Models.defaultLlm(memory.totalMem))
        sessions = SessionStore(File(files, "sessions").apply { mkdirs() })
        modelDir = File(files, "models").apply { mkdirs() }
    }

    // ---- events ---------------------------------------------------------------------------------

    fun listen(listener: (JSONObject) -> Unit) = listeners.add(listener)
    fun unlisten(listener: (JSONObject) -> Unit) = listeners.remove(listener)

    fun emit(type: String, fill: JSONObject.() -> Unit = {}) {
        emitRaw(JSONObject().put("type", type).apply(fill))
    }

    fun emitRaw(event: JSONObject) {
        for (l in listeners) l(event)
    }

    private fun log(level: String, message: String) {
        Log.println(if (level == "error") Log.ERROR else Log.INFO, TAG, message)
        emit("log") { put("level", level).put("msg", message) }
    }

    fun stateJson(): JSONObject = synchronized(lock) {
        JSONObject().put("type", "state").put("running", recording != null)
            .put("session", recording?.name ?: JSONObject.NULL)
            .put("sources", JSONArray(if (recording != null) listOf("mic") else emptyList<String>()))
            .put("elapsed", elapsedSeconds()).put("busy", busy ?: JSONObject.NULL)
    }

    fun elapsedSeconds(): Long = if (recording == null) 0 else (System.currentTimeMillis() - startedAt) / 1000

    /** The live transcript so far, for a page that was not there to hear it. */
    fun liveTranscript(): JSONArray = JSONArray(
        recording?.transcript()?.lines().orEmpty().filter { it.startsWith("[") && it.length > 11 }
            .map { JSONObject().put("ts", it.substring(1, 9)).put("text", it.substring(11)) },
    )

    fun setupJson(): JSONObject {
        fun have(models: List<Models.Model>) =
            JSONArray(models.filter { Models.path(modelDir, it).exists() }.map { it.key })
        return JSONObject().put("whisper_exe", "Built in").put("llama_server_exe", "Built in")
            .put("llama_cli_exe", JSONObject.NULL)
            .put("whisper_models", have(Models.WHISPER)).put("llm_models", have(Models.LLM))
            .put("ready", Models.has(modelDir, config.whisperModel))
            .put("llm_ready", Models.has(modelDir, config.llmModel))
    }

    private fun changed() {
        emitRaw(stateJson())
        NoteService.sync(context)
    }

    // ---- recording ------------------------------------------------------------------------------

    fun hasMicPermission() =
        context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    /** Must be called with the app on screen: Android does not let a hidden app open the microphone. */
    fun start(): Session = synchronized(lock) {
        check(recording == null) { "Already recording" }
        check(hasMicPermission()) { "Allow the microphone for NotesTaker in Android's settings" }
        val session = sessions.create(config)
        val rec = try {
            Recorder(session.audioDir, config.chunkSeconds, onChunk = ::wake, onError = {
                log("error", "Recording problem: $it")
                Thread { stop() }.start()
            }).also { it.start() }
        } catch (e: Exception) {
            session.dir.deleteRecursively()
            throw e
        }
        recorder = rec
        startedAt = System.currentTimeMillis()
        recording = session
        working = null
        Native.llmAbort(true) // a running summary waits until this recording is done
        log("info", "Recording started: ${session.name}")
        ensureWorker()
        changed()
        session
    }

    /** Stops and queues the rest of the work. Null if it was too short to keep. */
    fun stop(): Session? {
        val (session, rec) = synchronized(lock) {
            val s = recording ?: return null
            val r = recorder ?: return null // another stop is under way
            recorder = null
            s to r
        }
        val length = System.currentTimeMillis() - startedAt
        rec.stop() // outside the lock: it writes the last chunk, which wakes the worker
        val kept = length >= MIN_RECORDING_MS
        synchronized(lock) {
            recording = null
            Native.llmAbort(false)
            if (kept) {
                session.update { put("ended_at", Session.stamp()) }
                queue.addFirst(Job(session, config.autoSummarize))
                working = "Transcribing"
            } else {
                session.dir.deleteRecursively()
            }
            lock.notifyAll()
        }
        log("info", if (kept) "Recording stopped: ${session.name}" else "Recording discarded (too short)")
        changed()
        emit("sessions_changed")
        return session.takeIf { kept }
    }

    // ---- the worker -----------------------------------------------------------------------------

    private fun wake() = synchronized(lock) { lock.notifyAll() }

    private fun ensureWorker() {
        if (worker?.isAlive == true) return
        worker = Thread(::work, "nt-worker").also { it.start() }
    }

    private fun work() {
        Native.init(context.applicationInfo.nativeLibraryDir.toByteArray())
        while (true) {
            val live = recording
            if (live != null) {
                if (!guarded(live) { transcribeNext(live) }) synchronized(lock) {
                    if (recording === live && live.chunks().size <= live.meta().optInt("transcribed")) lock.wait(2_000)
                }
                continue
            }
            val job = synchronized(lock) { queue.removeFirstOrNull() }
            if (job != null) {
                finish(job)
                continue
            }
            freeWhisper()
            synchronized(lock) {
                if (recording == null && queue.isEmpty()) {
                    if (working != null) {
                        working = null
                        changed()
                    }
                    lock.wait()
                }
            }
        }
    }

    /** Transcribes the session's next chunk, if there is one yet. */
    private fun transcribeNext(session: Session): Boolean {
        val meta = session.meta()
        val done = meta.optInt("transcribed")
        val chunk = session.chunks().getOrNull(done) ?: return false
        // If the app is killed meanwhile, the chunk is tried once more; after that it is skipped,
        // in case it was the chunk that brought the app down.
        val attempt = if (meta.optInt("trying", -1) == done) meta.optInt("attempt") + 1 else 1
        try {
            if (attempt <= 2) {
                session.update { put("trying", done).put("attempt", attempt) }
                transcribe(session, chunk)
            }
        } finally {
            session.update { put("transcribed", done + 1) }
        }
        return true
    }

    private fun transcribe(session: Session, chunk: File) {
        val pcm = Wav.read(chunk)
        if (isSilent(pcm)) return
        val language = session.meta().optJSONObject("config")?.optString("language") ?: config.language
        val samples = FloatArray(pcm.size) { pcm[it] / 32768f }
        val raw = Native.whisperTranscribe(whisper(), samples, language.toByteArray(), threads(), false)
        val text = Prompts.cleanTranscription(String(raw))
        if (text.isEmpty()) return
        val time = Session.clock(java.util.Date(chunk.lastModified()))
        session.appendTranscript(time, text)
        session.update { put("chunks", optInt("chunks") + 1) }
        if (recording?.name == session.name) emit("transcript") { put("text", text).put("ts", time) }
    }

    private fun isSilent(pcm: ShortArray): Boolean {
        val window = SAMPLE_RATE / 10
        return (pcm.indices step window).none { rms(pcm, it, minOf(it + window, pcm.size)) > 60 }
    }

    /** Runs one step for a session; a failure is reported and does not stop the ones after it. */
    private fun guarded(session: Session, step: () -> Boolean): Boolean = try {
        step()
    } catch (e: Exception) {
        if (session.dir.isDirectory) log("error", "Transcription failed: ${e.message}")
        true
    }

    /** Everything after Stop: the transcript's tail, the audio file, the notes. */
    private fun finish(job: Job) {
        val session = job.session
        if (!session.dir.isDirectory) return
        try {
            show("Transcribing")
            while (guarded(session) { transcribeNext(session) }) if (recording != null) throw Aborted()
            val chunks = session.chunks()
            if (chunks.isNotEmpty()) {
                try {
                    if (config.keepAudio) AudioEncoder.encode(chunks, session.recordingFile)
                    // Moved aside first: a half-deleted folder would be taken for a short recording.
                    val old = File(session.dir, "audio.old")
                    session.audioDir.renameTo(old)
                    old.deleteRecursively()
                } catch (e: Exception) {
                    log("error", "Could not save the audio file: ${e.message}")
                }
            }
            if (job.summarize && session.transcript().isNotBlank()) {
                if (Models.has(modelDir, config.llmModel)) {
                    show("Summarizing")
                    summarize(session)
                } else {
                    log("warning", "No summary: the language model is not downloaded")
                }
            }
            session.update { put("pending", false) }
            emit("sessions_changed")
            if (recording == null) emit("open_session") { put("name", session.name) }
        } catch (_: Aborted) {
            synchronized(lock) { queue.addFirst(job) }
        } catch (e: Exception) {
            runCatching { session.update { put("pending", false) } }
            log("error", "Could not finish ${session.name}: ${e.message}")
            emit("sessions_changed")
        }
    }

    private fun show(what: String) = synchronized(lock) {
        if (recording == null && working != what) {
            working = what
            changed()
        }
    }

    /** Queues notes for a stored session (the Summarize button). */
    fun requestSummary(session: Session) = synchronized(lock) {
        check(Models.has(modelDir, config.llmModel)) { "Download the language model first, in Setup" }
        check(session.transcript().isNotBlank() || session.chunks().isNotEmpty()) { "The transcript is empty" }
        if (queue.none { it.session.name == session.name && it.summarize }) queue.addLast(Job(session, true))
        session.update { put("pending", true) }
        if (recording == null) working = working ?: "Summarizing"
        ensureWorker()
        wake()
        changed()
    }

    private fun summarize(session: Session) {
        freeWhisper() // the two models may not fit in memory together
        val transcript = session.transcript().trim()
        val language = Prompts.notesLanguage(
            transcript, session.meta().optJSONObject("config")?.optString("language") ?: config.language,
        )
        val extra = config.extraInstructions
        val model = Models.path(modelDir, Models.find(config.llmModel)!!)
        val llm = Native.llmLoad(model.path.toByteArray(), LLM_CONTEXT, threads())
        check(llm != 0L) { "The language model could not be loaded; the phone may be out of memory" }
        try {
            fun size(text: String) = Native.llmCountTokens(llm, text.toByteArray())
            fun ask(prompt: String, maxTokens: Int): String {
                if (recording != null) throw Aborted()
                val out = Native.llmGenerate(llm, Prompts.chat(prompt, language).toByteArray(), maxTokens, 0.3f) ?: throw Aborted()
                return Prompts.stripReasoning(String(out))
            }

            var text = transcript
            val room = LLM_CONTEXT - SUMMARY_TOKENS - size(Prompts.chat(Prompts.summary("", language, extra), language)) - 16
            while (size(text) > room) {
                val parts = Prompts.split(text, room, ::size)
                if (parts.size < 2) break
                text = parts.mapIndexed { i, part ->
                    show("Summarizing part ${i + 1} of ${parts.size}")
                    ask(Prompts.partNotes(part, i + 1, parts.size, language, extra), PART_TOKENS)
                }.joinToString("\n\n")
                show("Summarizing")
            }
            val notes = ask(Prompts.summary(text, language, extra), SUMMARY_TOKENS)
            check(notes.isNotBlank()) { "The language model returned nothing" }
            val title = if (language == "el") "Σημειώσεις συνάντησης" else "Meeting Notes"
            session.summaryFile.writeAtomically("# $title\n\n$notes\n")
            session.update { put("summarized", true) }
        } finally {
            Native.llmFree(llm)
        }
    }

    private fun whisper(): Long {
        val key = config.whisperModel
        if (whisper != 0L && whisperKey == key) return whisper
        freeWhisper()
        val model = Models.find(key)?.takeIf { Models.path(modelDir, it).exists() }
        checkNotNull(model) { "The speech model is not downloaded" }
        whisper = Native.whisperLoad(Models.path(modelDir, model).path.toByteArray())
        check(whisper != 0L) { "The speech model could not be loaded" }
        whisperKey = key
        return whisper
    }

    private fun freeWhisper() {
        if (whisper != 0L) Native.whisperFree(whisper)
        whisper = 0L
    }

    /**
     * The fast cores, up to 4. The threads wait for each other at every step, so one of them on a
     * slow core, or on a core the screen or the microphone needs, holds up all the rest.
     */
    private fun threads(): Int {
        val cores = Runtime.getRuntime().availableProcessors()
        val speeds = (0 until cores).mapNotNull {
            runCatching { File("/sys/devices/system/cpu/cpu$it/cpufreq/cpuinfo_max_freq").readText().trim().toLong() }.getOrNull()
        }
        val fast = if (speeds.size == cores) speeds.count { it > speeds.min() }.takeIf { it > 0 } ?: cores else cores / 2
        return minOf(fast, cores - 2).coerceIn(2, 4)
    }

    // ---- recovery -------------------------------------------------------------------------------

    /**
     * Finishes recordings a previous run left behind (battery died, process killed). Only the
     * transcript and audio: if it was the summary that ran out of memory, repeating it here would
     * crash the app at every start. A session that keeps failing is given up on after two tries.
     */
    fun recover() = synchronized(lock) {
        if (recording != null || working != null) return
        for (session in sessions.list()) {
            val meta = session.meta()
            if (!meta.optBoolean("pending")) continue
            val tries = meta.optInt("recoveries") + 1
            val last = session.chunks().lastOrNull()?.lastModified()
            if (meta.isNull("ended_at") && last == null && session.transcript().isBlank()) {
                session.dir.deleteRecursively()
                continue
            }
            session.update {
                put("recoveries", tries)
                if (isNull("ended_at")) put("ended_at", Session.stamp(java.util.Date(last ?: System.currentTimeMillis())))
                if (tries > 2) put("pending", false)
            }
            if (tries > 2) continue
            log("info", "Recovering an interrupted recording: ${session.name}")
            queue.addLast(Job(session, false))
        }
        if (queue.isNotEmpty()) {
            working = "Transcribing"
            ensureWorker()
            wake()
            changed()
        }
    }

    // ---- downloads ------------------------------------------------------------------------------

    /** Downloads the missing ones among [keys] in turn, reporting them as one [task]. */
    fun download(task: String, keys: List<String>, done: (error: String?) -> Unit) {
        val models = keys.map { Models.find(it) ?: return done("Unknown model $it") }
        downloads.execute {
            synchronized(lock) { download = "Downloading" }
            changed()
            fun progress(read: Long, total: Long, pct: Int, fill: JSONObject.() -> Unit = {}) = emit("progress") {
                put("task", task).put("pct", pct).put("read", read).put("total", total).apply(fill)
            }
            var error: String? = null
            try {
                for (m in models) {
                    val dest = Models.path(modelDir, m)
                    if (dest.exists()) continue
                    log("info", "Downloading ${m.key} (${m.sizeMb} MB)")
                    var last = -1
                    progress(0, 0, 0)
                    Http.download(m.url, dest) { read, total ->
                        val pct = if (total > 0) (read * 100 / total).toInt() else -1
                        if (pct != last) progress(read, total, pct)
                        last = pct
                    }
                }
            } catch (e: Exception) {
                error = e.message ?: e.toString()
                log("warning", "Download failed: $error")
            }
            synchronized(lock) { download = null }
            progress(0, 0, if (error == null) 100 else -1) { put("done", true).put("error", error ?: JSONObject.NULL) }
            emitRaw(setupJson().put("type", "setup"))
            emit("models_changed")
            changed()
            done(error)
        }
    }
}
