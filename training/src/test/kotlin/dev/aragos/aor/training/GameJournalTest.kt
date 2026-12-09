package dev.aragos.aor.training

import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import java.nio.file.Path
import java.util.zip.GZIPInputStream
import kotlin.test.Test
import org.junit.Rule
import org.junit.rules.TemporaryFolder

class GameJournalTest {
    @get:Rule val temporary = TemporaryFolder()
    private val output: Path
        get() = temporary.root.toPath()

    @Test
    fun restartPreservesTheLegacyPrefixBeforeNewGames() {
        val old = "{\"seed\":1}\n{\"seed\":2}\n"
        Files.writeString(output.resolve("games.jsonl"), old)
        val game = game("resumed")
        GameJournal.record(TrainingArtifacts(output)) { it.append(game) }
        assertThat(unzip(0)).isEqualTo(old)
        assertThat(unzip(1)).contains("\"configuration\":\"resumed\"")
    }

    @Test
    fun interruptedPublicationRecoversItsSegmentExactlyOnce() {
        val directory = Files.createDirectory(output.resolve("games"))
        Files.writeString(directory.resolve("000000000000.jsonl"), "old record\n")
        Files.writeString(directory.resolve("000000000000.jsonl.gz"), "unfinished")
        Files.writeString(directory.resolve("segment.gz.tmp"), "partial")
        main(arrayOf("--compress-journal", output.toString()))
        assertThat(unzip(0)).isEqualTo("old record\n")
        assertThat(directory.toFile().list()?.toList()).containsExactly("000000000000.jsonl.gz")
    }

    @Test
    fun longRunningWriterSealsLargeSegmentsDuringPlay() {
        GameJournal.record(TrainingArtifacts(output)) { journal ->
            journal.append(game("x".repeat(4 * 1024 * 1024)))
            assertThat(Files.isRegularFile(output.resolve("games/000000000000.jsonl.gz"))).isTrue()
            assertThat(Files.exists(output.resolve("games.jsonl"))).isFalse()
        }
    }

    private fun unzip(index: Int): String {
        val path = output.resolve("games/${index.toString().padStart(12, '0')}.jsonl.gz")
        return GZIPInputStream(Files.newInputStream(path)).bufferedReader().use { it.readText() }
    }

    private fun game(configuration: String) =
        SimulatedGame(
            configuration,
            7,
            0,
            emptyList(),
            GameCoverage(
                emptyMap(),
                emptyMap(),
                emptyMap(),
                emptySet(),
                emptySet(),
                emptySet(),
                emptySet(),
            ),
            discussionDigest = "",
            elapsedMillis = 1,
        )
}
