package dev.aragos.aor.training

import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.nio.file.StandardOpenOption.CREATE
import java.nio.file.StandardOpenOption.WRITE
import java.nio.file.attribute.PosixFilePermissions
import java.util.zip.GZIPOutputStream

/** Ordered gzip segments of the standalone trainer's JSONL game history. */
internal class GameJournal private constructor(private val artifacts: TrainingArtifacts) {
    private val tail = artifacts.directory.resolve("games.jsonl")
    private val directory = Files.createDirectories(artifacts.directory.resolve("games"))
    private var next = 0L

    fun append(game: SimulatedGame) {
        artifacts.append("games.jsonl", game)
        if (Files.size(tail) >= 4L * 1024 * 1024) {
            seal()
        }
    }

    private fun recover() {
        val filenames =
            Files.list(directory).use { paths -> paths.map { it.fileName.toString() }.toList() }
        next =
            (filenames
                .mapNotNull { SEGMENT.matchEntire(it)?.groupValues?.get(1)?.toLong() }
                .maxOrNull() ?: -1) + 1
        // A numbered plain file owns that segment until its complete gzip copy is published.
        for (name in filenames.sorted()) {
            if (PLAIN.matches(name)) {
                compress(directory.resolve(name))
            }
        }
        seal()
    }

    private fun seal() {
        if (!Files.exists(tail) || Files.size(tail) == 0L) return
        val segment = directory.resolve(next.toString().padStart(12, '0') + ".jsonl")
        Files.move(tail, segment, ATOMIC_MOVE)
        FileChannel.open(directory).use { it.force(true) }
        FileChannel.open(artifacts.directory).use { it.force(true) }
        next++
        compress(segment)
    }

    private fun compress(source: Path) {
        val archive = directory.resolve("${source.fileName}.gz")
        // A crash can leave both names. Regenerating from the same source is idempotent.
        val temporary = directory.resolve("segment.gz.tmp")
        Files.deleteIfExists(temporary)
        Files.createFile(
            temporary,
            PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")),
        )
        Files.newOutputStream(temporary).use { output ->
            GZIPOutputStream(output.buffered()).use { gzip ->
                Files.newInputStream(source).use { input -> input.copyTo(gzip) }
            }
        }
        FileChannel.open(temporary, WRITE).use { channel ->
            Files.setPosixFilePermissions(temporary, Files.getPosixFilePermissions(source))
            channel.force(true)
        }
        Files.move(temporary, archive, ATOMIC_MOVE, REPLACE_EXISTING)
        FileChannel.open(directory).use { it.force(true) }
        Files.delete(source)
    }

    companion object {
        private val SEGMENT = Regex("""(\d{12})\.jsonl(?:\.gz)?""")
        private val PLAIN = Regex("""\d{12}\.jsonl""")

        /** Serialize rotation and recover unfinished segments before adding any new games. */
        fun record(artifacts: TrainingArtifacts, play: (GameJournal) -> Unit) {
            FileChannel.open(artifacts.directory.resolve(".games.lock"), CREATE, WRITE).use {
                channel ->
                checkNotNull(channel.tryLock()) { "Another trainer owns this game journal." }
                    .use {
                        val journal = GameJournal(artifacts)
                        journal.recover()
                        play(journal)
                        journal.seal()
                    }
            }
        }
    }
}
