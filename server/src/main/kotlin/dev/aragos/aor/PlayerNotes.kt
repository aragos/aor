package dev.aragos.aor

/**
 * One human seat's private text for this game. Version zero represents an unused notebook. Clearing
 * the text advances the version so a stale editor cannot resurrect cleared notes.
 */
data class PlayerNotes(val text: String = "", val version: Int = 0) {
    init {
        require(version > 0 || (version == 0 && text.isEmpty())) {
            "Saved notes require a positive version."
        }
        require(text.length <= 10_000) { "Notes cannot exceed 10,000 UTF-16 code units." }
        require('\u0000' !in text && Charsets.UTF_8.newEncoder().canEncode(text)) {
            "Notes must contain valid Unicode text without null characters."
        }
    }
}
