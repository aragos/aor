package dev.aragos.aor

import com.fasterxml.jackson.databind.node.ObjectNode
import com.google.common.truth.Truth.assertThat
import java.nio.file.Files
import java.nio.file.Path
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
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
        val countered = Agreements.apply(offer, partner, reply(offer))
        source.create(countered)

        val recovered = FileGameStore(directory).read(before.id)

        assertThat(recovered.agreements).isEqualTo(countered.agreements)
        assertThat(recovered.effectiveEntries()).isEqualTo(before.effectiveEntries())
        assertThat(recovered.state()).isEqualTo(before.state())
        assertThat(recovered.revision).isEqualTo(before.revision)
    }

    @Test
    fun anOldSaveWithAJoinedFavorKeepsItsAgreementAndContinuesPlay() {
        val offered = proposal(cardPlayGame())
        val countered = Agreements.apply(offered, partner, reply(offered))
        source.create(countered)
        val old = json.readTree(source.document(offered.id))
        val oldAgreements = old.field("agreements")
        val oldOffer = oldAgreements.field("offers").single()
        (oldOffer.field("scale") as ObjectNode).remove("ranges")
        val response = oldOffer.field("responses").single() as ObjectNode
        response.put("operation", "JOIN")
        response.remove("size")
        val receipt = oldAgreements.field("receipts").field(partner.value).single() as ObjectNode
        receipt.put("operation", "JOIN")
        receipt.remove("size")

        val restored = GameDocuments.read(offered.id, old)
        val continued = GameDriver(FixedRandom()).submit(restored, proposer, "pass")

        val view = Agreements.view(continued, proposer).offers.single()
        assertThat(view.agreed).isTrue()
        assertThat(view.signatories).containsExactly(proposer, partner)
        assertThat(view.returnSize).isNull()
        assertThat(view.scale?.ranges).isNull()
        assertThat(view.scale?.sizeOf(1000)).isEqualTo(PayoutSize.HIGH)
        assertThat(view.responses.single().operation).isEqualTo(AgreementOperation.JOIN)
        assertThat(continued.revision).isGreaterThan(offered.revision)
    }

    @Test
    fun racingToAcceptAndDeclineRecordsOnlyOneDecisionOnAReloadedCounteroffer() {
        val offered = proposal(cardPlayGame())
        source.create(Agreements.apply(offered, partner, reply(offered)))
        val store = FileGameStore(directory)
        val executor = Executors.newFixedThreadPool(2)
        val start = CountDownLatch(1)
        try {
            val attempts =
                listOf(AgreementOperation.ACCEPT, AgreementOperation.DECLINE).map { operation ->
                    executor.submit<String> {
                        start.await()
                        try {
                            store.update(offered.id) { game ->
                                Agreements.apply(
                                    game,
                                    proposer,
                                    AgreementRequest(
                                        UUID.randomUUID(),
                                        offered.revision,
                                        operation,
                                        offerId = game.agreements.offers.single().id,
                                    ),
                                )
                            }
                            "committed"
                        } catch (failure: ServiceFailure) {
                            failure.code
                        }
                    }
                }

            start.countDown()
            val results = attempts.map { it.get(10, TimeUnit.SECONDS) }

            assertThat(results).containsExactly("committed", "AGREEMENT_RESPONSE_UNAVAILABLE")
            val offer = store.read(offered.id).agreements.offers.single()
            assertThat(offer.responses.map(AgreementResponse::player))
                .containsExactly(partner, proposer)
                .inOrder()
            assertThat(offer.responses.first().size).isEqualTo(PayoutSize.LOW)
        } finally {
            executor.shutdownNow()
        }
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
    fun aRegisteredPlayerCanOptOutOnAPreAgreementSaveWithAPendingBid() =
        PostgresFixture().use { database ->
            val accounts =
                listOf("alice", "bobby", "carol").map { handle ->
                    database.accounts.register(AccountId(handle), handle)
                }
            val service = database.service()
            val owner = GameAccess.Account(accounts.first().id)
            val id =
                service
                    .createRegistered(
                        accounts,
                        owner.id,
                        RuleOptions(),
                        UndoPolicy.FRIENDLY_GAME,
                    )
                    .gameId
            val bid =
                service.submit(
                    id,
                    owner,
                    service.get(id, owner).revision,
                    "bid-capital 7",
                    operationId = UUID.randomUUID().toString(),
                )
            val before = database.store.read(id)
            // Released PostgreSQL game rows have no agreements field.
            database.database.write { connection ->
                connection
                    .prepareStatement(
                        "UPDATE games SET document = document - 'agreements' WHERE id = ?"
                    )
                    .use {
                        it.setObject(1, UUID.fromString(id))
                        it.executeUpdate()
                    }
            }
            val reopened = database.reopened()

            val response =
                reopened.writeAgreement(
                    id,
                    owner,
                    AgreementRequest(
                        operationId = UUID.randomUUID(),
                        expectedRevision = bid.revision,
                        operation = AgreementOperation.PREFERENCE,
                        alwaysDecline = true,
                    ),
                )

            assertThat(response.agreements.alwaysDecline).isTrue()
            assertThat(response.pendingBid).isEqualTo(7)
            val restored = database.reopened().store.read(id)
            assertThat(restored.agreements.alwaysDecline).containsExactly(proposer)
            assertThat(restored.copy(agreements = before.agreements)).isEqualTo(before)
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
            operation = AgreementOperation.COUNTER,
            size = PayoutSize.LOW,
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
