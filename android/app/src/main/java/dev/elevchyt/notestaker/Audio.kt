package dev.elevchyt.notestaker

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.media.MediaRecorder
import android.os.Process
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.max
import kotlin.math.sqrt

const val SAMPLE_RATE = 16_000

/** 16 kHz mono 16-bit WAV, which is what whisper takes. */
object Wav {
    private const val HEADER = 44

    fun write(file: File, pcm: ShortArray, count: Int) {
        val b = ByteBuffer.allocate(HEADER + count * 2).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt(36 + count * 2).put("WAVEfmt ".toByteArray())
        b.putInt(16).putShort(1).putShort(1).putInt(SAMPLE_RATE).putInt(SAMPLE_RATE * 2).putShort(2).putShort(16)
        b.put("data".toByteArray()).putInt(count * 2)
        for (i in 0 until count) b.putShort(pcm[i])
        // Written aside, synced and renamed, so a chunk on disk is always whole, even after the
        // battery dies.
        val tmp = File(file.path + ".tmp")
        FileOutputStream(tmp).use {
            it.write(b.array())
            it.fd.sync()
        }
        if (!tmp.renameTo(file)) throw IOException("Could not write ${file.name}")
    }

    fun read(file: File): ShortArray {
        val bytes = file.readBytes()
        val out = ShortArray(max(0, bytes.size - HEADER) / 2)
        val buf = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        buf.position(minOf(HEADER, bytes.size))
        buf.asShortBuffer().get(out)
        return out
    }
}

/**
 * Decides where one transcription chunk ends. Cutting mid-word costs the word, so past the target
 * length it waits for a short pause, up to [slackSeconds] more.
 */
class ChunkCutter(targetSeconds: Int, slackSeconds: Int = 4) {
    private val target = targetSeconds * SAMPLE_RATE
    val maxSamples = (targetSeconds + slackSeconds) * SAMPLE_RATE
    private var loudness = 0.0 // slow average of the block level
    private var quietSamples = 0

    /** Feed one captured block; true when the chunk should be closed after it. */
    fun shouldCut(block: ShortArray, count: Int, chunkSamples: Int): Boolean {
        val level = rms(block, 0, count)
        loudness = if (loudness == 0.0) level else loudness * 0.98 + level * 0.02
        quietSamples = if (level < max(loudness * 0.4, 60.0)) quietSamples + count else 0
        val cut = chunkSamples >= maxSamples || (chunkSamples >= target && quietSamples >= SAMPLE_RATE / 4)
        if (cut) quietSamples = 0
        return cut
    }
}

fun rms(pcm: ShortArray, from: Int, to: Int): Double {
    if (to <= from) return 0.0
    var sum = 0.0
    for (i in from until to) sum += pcm[i].toDouble() * pcm[i]
    return sqrt(sum / (to - from))
}

/** Records the microphone into numbered WAV chunks until [stop]. */
class Recorder(private val dir: File, chunkSeconds: Int, private val onChunk: () -> Unit, private val onError: (String) -> Unit) {
    @Volatile private var running = true
    private val cutter = ChunkCutter(chunkSeconds)
    private var record: AudioRecord = open()
    private val thread = Thread(::loop, "nt-record")

    fun start() {
        record.startRecording()
        if (record.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
            record.release()
            throw IOException("The microphone is in use by another app")
        }
        thread.start()
    }

    /** Returns once the last chunk is on disk. */
    fun stop() {
        running = false
        thread.join(5_000)
    }

    @SuppressLint("MissingPermission") // Backend.start checks it
    private fun open(): AudioRecord {
        val min = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val r = AudioRecord(
            MediaRecorder.AudioSource.MIC, SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
            max(min, SAMPLE_RATE * 2 * 4), // 4 s, to ride out a busy CPU
        )
        if (r.state != AudioRecord.STATE_INITIALIZED) {
            r.release()
            throw IOException("Could not open the microphone")
        }
        return r
    }

    private fun loop() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        val block = ShortArray(SAMPLE_RATE / 20) // 50 ms
        val chunk = ShortArray(cutter.maxSamples + block.size)
        var filled = 0
        var index = 0
        fun flush() {
            if (filled == 0) return
            Wav.write(File(dir, "chunk_%05d.wav".format(index++)), chunk, filled)
            filled = 0
            onChunk()
        }
        try {
            while (running) {
                val n = record.read(block, 0, block.size)
                if (n < 0) {
                    // The audio server restarted or the input went away (a headset unplugged).
                    record.release()
                    Thread.sleep(500)
                    record = open().also { it.startRecording() }
                    continue
                }
                System.arraycopy(block, 0, chunk, filled, n)
                filled += n
                if (cutter.shouldCut(block, n, filled)) flush()
            }
        } catch (e: Exception) {
            onError(e.message ?: e.toString())
        } finally {
            runCatching { flush() }.onFailure { onError(it.message ?: it.toString()) }
            runCatching { record.stop() }
            record.release()
        }
    }
}

/** Joins WAV chunks into one compact AAC file for playback (about 15 MB per hour). */
object AudioEncoder {
    private const val BIT_RATE = 32_000

    fun encode(chunks: List<File>, dest: File) {
        val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, SAMPLE_RATE, 1).apply {
            setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
            setInteger(MediaFormat.KEY_BIT_RATE, BIT_RATE)
            setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 16_384)
        }
        val tmp = File(dest.path + ".tmp")
        val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
        val muxer = MediaMuxer(tmp.path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        try {
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
            codec.start()
            run(codec, muxer, chunks)
            muxer.stop()
        } finally {
            codec.release()
            runCatching { muxer.release() }
        }
        if (!tmp.renameTo(dest)) throw IOException("Could not write ${dest.name}")
    }

    private fun run(codec: MediaCodec, muxer: MediaMuxer, chunks: List<File>) {
        val info = MediaCodec.BufferInfo()
        val files = chunks.iterator()
        var pcm = ShortArray(0)
        var at = 0
        var sent = 0L // samples
        var inputDone = false
        var track = -1
        while (true) {
            if (!inputDone) {
                val i = codec.dequeueInputBuffer(10_000)
                if (i >= 0) {
                    while (at >= pcm.size && files.hasNext()) {
                        pcm = Wav.read(files.next())
                        at = 0
                    }
                    val buf = codec.getInputBuffer(i)!!.order(ByteOrder.LITTLE_ENDIAN)
                    val n = minOf(pcm.size - at, buf.remaining() / 2)
                    buf.asShortBuffer().put(pcm, at, n)
                    inputDone = n == 0
                    codec.queueInputBuffer(
                        i, 0, n * 2, sent * 1_000_000 / SAMPLE_RATE,
                        if (inputDone) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0,
                    )
                    at += n
                    sent += n
                }
            }
            val o = codec.dequeueOutputBuffer(info, 10_000)
            if (o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                track = muxer.addTrack(codec.outputFormat)
                muxer.start()
            } else if (o >= 0) {
                val config = info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG != 0
                if (!config && info.size > 0) muxer.writeSampleData(track, codec.getOutputBuffer(o)!!, info)
                codec.releaseOutputBuffer(o, false)
                if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return
            }
        }
    }
}
