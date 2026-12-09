package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import java.nio.file.Path
import java.util.UUID
import kotlin.test.AfterTest
import kotlin.test.Test

class AgreementStorageTest {
    private val directory: Path = Files.createTempDirectory("aor-agreements-")
    private val source = FileGameStore(directory)
    private val proposer = PlayerId("p1")
    private val partner = PlayerId("p2")

    @AfterTest
    fun clean() {
        directory.toFile().deleteRecursively()
    }

    @Test
    fun restartingRestoresAReciprocalOfferAndItsPublicReplyWithoutChangingPlay() {
        val before = cardPlayGame()
        val offer = proposal(before)
        val agreed = Agreements.apply(offer, partner, reply(offer))
        source.create(agreed)

        val recovered = FileGameStore(directory).read(before.id)

        assertThat(recovered.agreements).isEqualTo(agreed.agreements)
        assertThat(recovered.effectiveEntries()).isEqualTo(before.effectiveEntries())
        assertThat(recovered.state()).isEqualTo(before.state())
        assertThat(recovered.revision).isEqualTo(before.revision)
    }

    @Test
    fun aSqlWriterPreservesAnImportedOfferAndSeesAnotherWritersReply() =
        PostgresFixture().use { database ->
            val offered = proposal(cardPlayGame())
            source.create(offered)
            importFileStorage(directory, database.database)
            val reader = database.reopened().store
            assertThat(reader.read(offered.id).agreements).isEqualTo(offered.agreements)
            val joined =
                database.store.update(offered.id) { current ->
                    Agreements.apply(current, partner, reply(current))
                }

            val recovered = reader.read(offered.id)

            assertThat(recovered.revision).isEqualTo(offered.revision)
            assertThat(recovered.agreements).isEqualTo(joined.agreements)
            assertThat(recovered.agreements.offers.single().responses.single().player)
                .isEqualTo(partner)
        }

    @Test
    fun anAdministrativeCheckpointRetainsAgreementHistoryAndOwnerPreferences() =
        PostgresFixture().use { database ->
            val offered = proposal(cardPlayGame())
            val saved =
                Agreements.apply(
                    offered,
                    partner,
                    AgreementRequest(
                        operationId = UUID.randomUUID(),
                        expectedRevision = offered.revision,
                        operation = AgreementOperation.PREFERENCE,
                        alwaysDecline = true,
                    ),
                )
            database.store.create(saved)
            val original = database.store.document(saved.id)

            database.administration.replaceLog(
                saved.id,
                AccountId("admin"),
                saved.revision,
                saved.effectiveEntries().map(RecordedEntry::text),
            )

            val recovered = database.reopened().store.read(saved.id)
            assertThat(recovered.agreements).isEqualTo(saved.agreements)
            assertThat(
                    database.store.archivedDocument(
                        saved.id,
                        requireNotNull(recovered.previousArchive) {
                            "Replacing a game log must archive the original."
                        },
                    )
                )
                .isEqualTo(original)
        }

    private fun proposal(game: StoredGame): StoredGame =
        Agreements.apply(
            game,
            proposer,
            AgreementRequest(
                operationId = UUID.randomUUID(),
                expectedRevision = game.revision,
                operation = AgreementOperation.PROPOSE_PAYOUT,
                target = partner,
                size = PayoutSize.MEDIUM,
            ),
        )

    private fun reply(game: StoredGame): AgreementRequest =
        AgreementRequest(
            operationId = UUID.randomUUID(),
            expectedRevision = game.revision,
            operation = AgreementOperation.JOIN,
            offerId = game.agreements.offers.single().id,
        )

    private fun cardPlayGame(): StoredGame {
        val driver = GameDriver(FixedRandom())
        val third = PlayerId("p3")
        val seats = listOf(proposer, partner, third)
        val header = GameHeader(seats.map { Player(it, it.value) }, creatorId = proposer)
        val created =
            driver.create(
                id = UUID.randomUUID().toString(),
                header = header,
                credentials = seats.associateWith { it.value.last().toString().repeat(64) },
            )
        return listOf(
                proposer to "bid-capital 3",
                partner to "bid-capital 2",
                third to "bid-capital 1",
                proposer to "choose-capital venice",
                partner to "choose-capital genoa",
                third to "choose-capital barcelona",
                proposer to "buy-tokens -2",
                partner to "buy-tokens -1",
                third to "buy-tokens 0",
            )
            .fold(created) { game, (seat, command) -> driver.submit(game, seat, command) }
    }
}
