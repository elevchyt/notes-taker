package dev.elevchyt.notestaker

/** The JNI surface of src/main/cpp/engine.cpp. Nothing here is thread-safe except [llmAbort]. */
object Native {
    init {
        System.loadLibrary("notestaker")
    }

    /** Loads the CPU backends from the app's native library folder. Call once, first. */
    external fun init(libDir: ByteArray)

    external fun whisperLoad(path: ByteArray): Long
    external fun whisperFree(handle: Long)
    external fun whisperTranscribe(
        handle: Long, samples: FloatArray, language: ByteArray, threads: Int, translate: Boolean,
    ): ByteArray

    external fun llmLoad(path: ByteArray, contextSize: Int, threads: Int): Long
    external fun llmFree(handle: Long)
    external fun llmCountTokens(handle: Long, text: ByteArray): Int

    /** Null when [llmAbort] cut it short. */
    external fun llmGenerate(handle: Long, prompt: ByteArray, maxTokens: Int, temperature: Float): ByteArray?
    external fun llmAbort(abort: Boolean)
}
