package dev.elevchyt.notestaker

/** What the models are asked, and what is made of their answers. Mirrors notes_taker/summarize.py. */
object Prompts {
    private const val SYSTEM =
        "You are an expert meeting-notes assistant. You produce clear, accurate, " +
            "well-structured notes and never invent facts that are not in the transcript."

    private val LANGUAGES = mapOf(
        "en" to "English", "el" to "Greek", "es" to "Spanish", "fr" to "French", "de" to "German",
        "it" to "Italian", "pt" to "Portuguese", "ru" to "Russian", "zh" to "Chinese", "ja" to "Japanese",
        "nl" to "Dutch", "tr" to "Turkish",
    )

    private const val SECTIONS =
        "## Summary\nA 2-4 sentence overview of the meeting.\n\n" +
            "## Key Points\n- The main topics, facts, and information discussed.\n\n" +
            "## Decisions\n- Decisions that were made (write \"None recorded\" if none).\n\n" +
            "## Action Items\n- [ ] Task — owner (if mentioned) — due date (if mentioned)\n\n" +
            "## Open Questions\n- Unresolved questions or follow-ups (write \"None\" if none)."

    // Greek is asked for in Greek: given English instructions, small models answer with English
    // headings and miss decisions and tasks.
    private const val SYSTEM_EL =
        "Είσαι έμπειρος βοηθός που κρατά πρακτικά συναντήσεων. Γράφεις σαφείς, ακριβείς και " +
        "καλά οργανωμένες σημειώσεις και δεν επινοείς ποτέ στοιχεία που δεν υπάρχουν στο " +
        "κείμενο."
    private const val SUMMARY_EL =
        "Γράψε στα ελληνικά τις σημειώσεις της παρακάτω συνάντησης. Το κείμενο προέρχεται " +
        "από αυτόματη αναγνώριση ομιλίας και μπορεί να έχει λάθη· κατάλαβε τι εννοεί ο " +
        "ομιλητής όπου είναι λογικό, αλλά μην επινοείς λεπτομέρειες.\n\n" +
            "Χρησιμοποίησε Markdown με ακριβώς αυτές τις ενότητες, με αυτή τη σειρά:\n\n" +
            "## Περίληψη\nΕπισκόπηση της συνάντησης σε 2-4 προτάσεις.\n\n" +
            "## Κύρια σημεία\nΛίστα με τα θέματα, τα στοιχεία και τους αριθμούς που αναφέρθηκαν.\n\n" +
            "## Αποφάσεις\nΛίστα με όσα συμφωνήθηκαν ή αποφασίστηκαν. Αν δεν αποφασίστηκε τίποτα, " +
            "γράψε «Καμία».\n\n" +
            "## Ενέργειες\nΜία γραμμή «- [ ]» για κάθε εργασία που ανέλαβε κάποιος: τι θα κάνει, ποιος " +
            "και μέχρι πότε. Αν δεν υπάρχουν, γράψε «Καμία».\n\n" +
            "## Ανοιχτά ζητήματα\nΛίστα με όσα έμειναν αναπάντητα ή θα συζητηθούν αργότερα. Αν δεν " +
            "υπάρχουν, γράψε «Κανένα»."
    private const val PART_EL =
        "Κράτησε στα ελληνικά αναλυτικές σημειώσεις σε κουκκίδες: θέματα, στοιχεία, αριθμοί, ονόματα, " +
            "αποφάσεις, εργασίες με υπεύθυνο και προθεσμία, και ερωτήματα που έμειναν αναπάντητα. " +
            "Μην προσθέσεις τίποτα που δεν υπάρχει στο κείμενο."

    /**
     * The language to write the notes in. A transcript that is mostly in Greek letters is Greek,
     * whatever the setting says: with "auto", small models drift into English.
     */
    fun notesLanguage(transcript: String, setting: String): String {
        val letters = transcript.count { it.isLetter() }
        val greek = transcript.count { it in '\u0370'..'\u03FF' || it in '\u1F00'..'\u1FFF' }
        return if (letters > 0 && greek * 2 > letters) "el" else setting
    }

    private fun languageClause(language: String) =
        if (language == "auto" || language.isEmpty()) "the same language as the transcript"
        else LANGUAGES[language] ?: "the language with ISO code '$language'"

    private fun steering(extra: String, language: String) = if (extra.isBlank()) "" else if (language == "el")
        "\n\nΣΗΜΑΝΤΙΚΟ: ο χρήστης έδωσε τις παρακάτω οδηγίες. Ακολούθησέ τις πιστά, " +
            "καλύπτοντας όμως όλες τις ενότητες:\n${extra.trim()}"
    else
        "\n\nIMPORTANT — the user provided the following steering instructions. " +
            "Follow them closely and emphasize the themes they call out (while still " +
            "covering every required section):\n${extra.trim()}"

    fun summary(transcript: String, language: String, extra: String): String =
        (if (language == "el") SUMMARY_EL else summaryRequest(language)) +
            steering(extra, language) + "\n\n--- TRANSCRIPT ---\n${transcript.trim()}\n"

    private fun summaryRequest(language: String) =
        "Summarize the following meeting transcript. It was produced by automatic " +
            "speech recognition and may contain recognition errors; infer the intended " +
            "meaning where reasonable but do not fabricate details.\n\n" +
            "Write the notes in ${languageClause(language)}. Use Markdown with exactly these sections:\n\n" +
            SECTIONS

    /** For one piece of a transcript too long to read at once. */
    fun partNotes(part: String, index: Int, count: Int, language: String, extra: String): String =
        (if (language == "el") "Παρακάτω είναι το μέρος $index από $count του κειμένου μιας συνάντησης. $PART_EL" else
            "Below is part $index of $count of a meeting transcript, produced by automatic speech recognition. " +
            "Write detailed bullet-point notes of this part in ${languageClause(language)}: topics, facts, numbers, " +
            "names, decisions, tasks with owner and due date, and unanswered questions. Do not add anything " +
            "that is not in the text.") + steering(extra, language) + "\n\n--- TRANSCRIPT ---\n${part.trim()}\n"

    /** The ChatML every offered model speaks. The empty think block turns Qwen3.5's reasoning off. */
    fun chat(user: String, language: String): String =
        "<|im_start|>system\n${if (language == "el") SYSTEM_EL else SYSTEM}<|im_end|>\n<|im_start|>user\n$user<|im_end|>\n" +
            "<|im_start|>assistant\n<think>\n\n</think>\n\n"

    fun stripReasoning(text: String): String = text.substringAfterLast("</think>").trim()

    /** Splits on line ends into pieces of at most [budget], measured by [size]. */
    fun split(text: String, budget: Int, size: (String) -> Int): List<String> {
        val parts = mutableListOf<String>()
        val current = StringBuilder()
        var used = 0
        for (line in text.lines().filter { it.isNotBlank() }) {
            val n = size(line + "\n")
            if (used > 0 && used + n > budget) {
                parts += current.toString()
                current.clear()
                used = 0
            }
            current.append(line).append('\n')
            used += n
        }
        if (current.isNotEmpty()) parts += current.toString()
        return parts
    }

    // What whisper writes for music, noise and silence: credits it saw in subtitled video.
    private val PHANTOM = Regex(
        "υπότιτλοι authorwave|υπότιτλοι|ευχαριστώ που παρακολουθήσατε|ευχαριστούμε που παρακολουθήσατε|" +
            "thanks? (you )?for watching|thanks for watching|subtitles by the amara\\.org community|you",
        RegexOption.IGNORE_CASE,
    )
    private val ANNOTATION = Regex("\\[[^\\]]*]|\\([^)]*\\)|\\*[^*]*\\*|♪")

    /** Whisper's text for a chunk, or "" if there was no speech in it. */
    fun cleanTranscription(raw: String): String {
        val text = raw.trim()
        val spoken = ANNOTATION.replace(text, "").trim(' ', '.', ',', '!', '-', '…', '\n')
        return if (spoken.isEmpty() || PHANTOM.matches(spoken)) "" else text
    }
}
