package dev.aragos.aor

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.time.Instant
import java.util.Base64
import java.util.zip.CRC32
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import javax.imageio.ImageIO
import javax.imageio.stream.MemoryCacheImageInputStream

private const val MAX_IMAGE_BYTES = 2 * 1024 * 1024
private val pngSignature = byteArrayOf(-119, 80, 78, 71, 13, 10, 26, 10)
private val pixelChunks = setOf("IHDR", "PLTE", "tRNS", "IDAT", "IEND")

/** A static PNG crop. Discard ancillary metadata before decoding or attaching player input. */
internal fun feedbackImage(encoded: String): ByteArray {
    if (encoded.length > 4 * ((MAX_IMAGE_BYTES + 2) / 3)) invalidImage()
    val bytes =
        try {
            Base64.getDecoder().decode(encoded)
        } catch (_: IllegalArgumentException) {
            invalidImage()
        }
    if (
        bytes.size > MAX_IMAGE_BYTES ||
            bytes.size < 8 ||
            !bytes.copyOfRange(0, 8).contentEquals(pngSignature)
    ) {
        invalidImage()
    }

    val input = ByteBuffer.wrap(bytes).position(pngSignature.size)
    val stripped = ByteArrayOutputStream(bytes.size)
    stripped.write(pngSignature)
    var ended = false
    while (input.hasRemaining()) {
        val offset = input.position()
        if (ended || input.remaining() < 12) invalidImage()
        val length = input.int
        if (length !in 0..input.remaining() - 8) invalidImage()
        val type = String(bytes, offset + 4, 4, Charsets.US_ASCII)
        if (offset == 8 && (type != "IHDR" || length != 13)) invalidImage()
        val crc = CRC32().apply { update(bytes, offset + 4, length + 4) }
        input.position(offset + 8 + length)
        if (input.int != crc.value.toInt()) invalidImage()
        if (type in pixelChunks) {
            stripped.write(bytes, offset, length + 12)
        } else if (!type.first().isLowerCase()) {
            invalidImage()
        }
        ended = type == "IEND" && length == 0
    }
    if (!ended) invalidImage()
    val image = stripped.toByteArray()
    val reader = ImageIO.getImageReadersByFormatName("PNG").next()
    try {
        MemoryCacheImageInputStream(ByteArrayInputStream(image)).use { stream ->
            reader.setInput(stream, true, true)
            val width = reader.getWidth(0)
            val height = reader.getHeight(0)
            if (width !in 1..4096 || height !in 1..4096 || width * height > 4 * 1024 * 1024) {
                invalidImage()
            }
            reader.read(0).flush()
        }
    } catch (_: IOException) {
        invalidImage()
    } catch (_: RuntimeException) {
        invalidImage()
    } finally {
        reader.dispose()
    }
    return image
}

private fun invalidImage(): Nothing = throw ServiceFailure(400, "INVALID_FEEDBACK_IMAGE")

/** An offline report containing the submitted message, frozen viewer-safe log and optional crop. */
internal fun feedbackArchive(report: FeedbackReport): ByteArray {
    val summary = report.summary
    val markdown = buildString {
        appendLine("# Player feedback")
        appendLine()
        appendLine("Game: ${summary.gameName} (${summary.gameId})")
        appendLine("Player: ${summary.playerName} (${summary.playerId})")
        summary.capital?.let { appendLine("Capital: $it") }
        summary.turnNumber?.let { appendLine("Turn: $it") }
        appendLine("Stage: ${summary.stage}")
        appendLine("Revision: ${summary.revision}")
        appendLine("Submitted: ${Instant.ofEpochMilli(summary.createdAt)}")
        appendLine("Report: ${summary.id}")
        appendLine()
        appendLine(summary.message)
    }
    val output = ByteArrayOutputStream()
    ZipOutputStream(output).use { zip ->
        fun entry(name: String, bytes: ByteArray) {
            zip.putNextEntry(ZipEntry(name))
            zip.write(bytes)
            zip.closeEntry()
        }
        entry("report.md", markdown.toByteArray())
        entry(
            "game-log.json",
            json.writerWithDefaultPrettyPrinter().writeValueAsBytes(report.gameLog),
        )
        report.image?.let { entry("selected-area.png", it) }
    }
    return output.toByteArray()
}
