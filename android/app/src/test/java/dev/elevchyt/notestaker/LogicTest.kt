package dev.elevchyt.notestaker

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import kotlin.math.sin

class LogicTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun tone(count: Int, amplitude: Int) = ShortArray(count) { (sin(it * 0.3) * amplitude).toInt().toShort() }

    @Test fun greekTranscriptGetsGreekNotes() {
        val greek = "[10:00:01] Καλημέρα, ξεκινάμε το meeting για το budget."
        assertEquals("el", Prompts.notesLanguage(greek, "auto"))
        assertEquals("el", Prompts.notesLanguage(greek, "en"))
        assertEquals("auto", Prompts.notesLanguage("[10:00:01] Good morning, Γιώργο.", "auto"))
        val prompt = Prompts.summary(greek, "el", "")
        assertTrue("## Περίληψη" in prompt && greek in prompt && "## Summary" !in prompt)
    }

    @Test fun phantomTextIsDropped() {
        for (s in listOf("Υπότιτλοι AUTHORWAVE", " Υπότιτλοι AUTHORWAVE. ", "[Μουσική]", "(music)", "...", "Thanks for watching!")) {
            assertEquals("", Prompts.cleanTranscription(s))
        }
        for (s in listOf("Οι υπότιτλοι είναι έτοιμοι.", "Ευχαριστώ.", "Thank you.", "Ναι (γέλια) συμφωνώ")) {
            assertEquals(s, Prompts.cleanTranscription(s))
        }
    }

    @Test fun splitKeepsEveryLineWithinBudget() {
        val lines = (1..50).map { "[10:00:$it] line number $it" }
        val parts = Prompts.split(lines.joinToString("\n"), 200) { it.length }
        assertTrue(parts.all { it.length <= 200 })
        assertEquals(lines, parts.flatMap { it.trim().lines() })
    }

    @Test fun reasoningIsStripped() {
        assertEquals("## Notes", Prompts.stripReasoning("<think>hm</think>\n\n## Notes "))
        assertEquals("## Notes", Prompts.stripReasoning("## Notes"))
    }

    @Test fun chunksEndInAPauseOrAtTheLimit() {
        val block = SAMPLE_RATE / 20
        fun cutAt(quietFrom: Int, quietTo: Int): Int {
            val cutter = ChunkCutter(5)
            var samples = 0
            while (true) {
                val b = tone(block, if (samples in quietFrom until quietTo) 20 else 5000)
                samples += block
                if (cutter.shouldCut(b, block, samples)) return samples
            }
        }
        val s = SAMPLE_RATE
        assertEquals(6 * s + s / 4, cutAt(6 * s, 7 * s)) // the pause after the target
        assertEquals(9 * s, cutAt(2 * s, 3 * s)) // one before it does not count
    }

    @Test fun wavRoundTrip() {
        val pcm = tone(1234, 9000)
        val f = File(tmp.root, "a.wav")
        Wav.write(f, pcm, pcm.size)
        assertEquals(44L + 1234 * 2, f.length())
        assertTrue(pcm.contentEquals(Wav.read(f)))
    }

    @Test fun configMergesPatchesAndPersists() {
        val f = File(tmp.root, "config.json")
        Config(f).patch(JSONObject().put("language", "el").put("audio.chunk_seconds", 120))
        val c = Config(f)
        assertEquals("el", c.language)
        assertEquals(28, c.chunkSeconds)
        assertEquals(Models.SMALL_LLM, c.llmModel)
        assertEquals("el", Config.defaults("x", "el").getString("language"))
        assertEquals("auto", Config.defaults("x", "en").getString("language"))
    }

    @Test fun defaultModelsExist() {
        assertTrue(Models.find(Models.DEFAULT_WHISPER) != null && Models.find(Models.SMALL_LLM) != null && Models.find(Models.LARGE_LLM) != null)
        assertEquals(Models.LARGE_LLM, Models.defaultLlm(7_600_000_000))
        assertEquals(Models.SMALL_LLM, Models.defaultLlm(5_700_000_000))
    }

    @Test fun sessionNamesCannotEscapeTheFolder() {
        val root = tmp.newFolder("sessions")
        File(root, "20260101-100000").mkdirs()
        val store = SessionStore(root)
        assertTrue(store.find("20260101-100000") != null)
        for (bad in listOf("..", ".", "", "../sessions", "nope")) assertEquals(null, store.find(bad))
    }

    @Test fun sessionDuration() {
        assertEquals(
            65L,
            Session.duration(JSONObject().put("started_at", "20260101-100000").put("ended_at", "20260101-100105")),
        )
        assertEquals(null, Session.duration(JSONObject().put("started_at", "20260101-100000")))
    }

    @Test fun versions() {
        assertTrue(Updater.isNewer("1.10.0", "1.9.9"))
        assertTrue(Updater.isNewer("v1.4", "1.3.2"))
        assertFalse(Updater.isNewer("1.3", "1.3.0"))
        assertFalse(Updater.isNewer("1.2.9", "1.3.0"))
    }
}
