package dev.aragos.aor

import java.nio.ByteBuffer
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.PosixFileAttributeView
import java.nio.file.attribute.PosixFilePermissions
import java.util.UUID

/** Operator-only access to a stopped file backend, using filesystem permissions as authority. */
fun main(args: Array<String>) {
    require(args.size >= 2) { "Provide the data directory followed by list, export or review." }
    val directory = Path.of(args[0]).toAbsolutePath()
    require(Files.isDirectory(directory)) { "The data directory must already exist." }
    val store = FileFeedbackStore(directory)
    when (args[1]) {
        "list" -> {
            require(args.size == 2) { "List accepts the data directory only." }
            var cursor: UUID? = null
            do {
                val page = store.list(before = cursor, limit = 100)
                page.forEach { report -> println(json.writeValueAsString(report)) }
                cursor = page.lastOrNull()?.id
            } while (page.size == 100)
        }
        "export" -> {
            require(args.size == 4) { "Export requires a report UUID and a new ZIP file path." }
            val report = store.read(UUID.fromString(args[2]))
            val archive = feedbackArchive(report)
            val target = Path.of(args[3]).toAbsolutePath()
            val attributes =
                if (
                    Files.getFileStore(target.parent)
                        .supportsFileAttributeView(PosixFileAttributeView::class.java)
                ) {
                    arrayOf(
                        PosixFilePermissions.asFileAttribute(
                            PosixFilePermissions.fromString("rw-------")
                        )
                    )
                } else {
                    emptyArray()
                }
            Files.newByteChannel(
                    target,
                    setOf(StandardOpenOption.WRITE, StandardOpenOption.CREATE_NEW),
                    *attributes,
                )
                .use { channel ->
                    val bytes = ByteBuffer.wrap(archive)
                    while (bytes.hasRemaining()) {
                        channel.write(bytes)
                    }
                }
        }
        "review" -> {
            require(args.size == 3) { "Review requires a report UUID." }
            store.markReviewed(UUID.fromString(args[2]))
        }
        else -> throw IllegalArgumentException("Choose list, export or review.")
    }
}
