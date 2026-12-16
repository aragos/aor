package dev.aragos.aor

import com.fasterxml.jackson.databind.JsonNode

/** Agreement metadata travels with a game document, including SQL metadata and archives. */
internal object AgreementDocuments {
    fun read(node: JsonNode): AgreementState =
        AgreementState(
            offers = node.field("offers").array().map(::readOffer),
            alwaysDecline =
                node.field("alwaysDecline").array().map { PlayerId(it.string()) }.toSet(),
            receipts =
                node.field("receipts").let { receipts ->
                    require(receipts.isObject) { "Agreement receipts must be keyed by seat." }
                    receipts.properties().associate { (seat, requests) ->
                        PlayerId(seat) to requests.array().map(::readRequest)
                    }
                },
        )

    private fun readOffer(node: JsonNode): AgreementOffer =
        AgreementOffer(
            id = GameDocuments.canonicalUuid(node.field("id").string()),
            revision = node.field("revision").integer(),
            windowId = node.field("windowId").string(),
            turn = node.field("turn").integer(),
            proposer = PlayerId(node.field("proposer").string()),
            kind = AgreementKind.valueOf(node.field("kind").string()),
            target = PlayerId(node.field("target").string()),
            size = node.optionalField("size")?.string()?.let(PayoutSize::valueOf),
            allies = node.field("allies").integer(),
            scale =
                node.optionalField("scale")?.let { scale ->
                    PayoutScale(
                        mediumFrom = scale.field("mediumFrom").integer(),
                        highFrom = scale.field("highFrom").integer(),
                        ranges = scale.optionalField("ranges")?.let(::readRanges),
                    )
                },
            responses =
                node.field("responses").array().map { response ->
                    AgreementResponse(
                        player = PlayerId(response.field("player").string()),
                        operation =
                            AgreementOperation.valueOf(response.field("operation").string()),
                        revision = response.field("revision").integer(),
                        size = response.optionalField("size")?.string()?.let(PayoutSize::valueOf),
                    )
                },
        )

    private fun readRanges(node: JsonNode): Map<PayoutSize, PayoutRange> {
        require(node.isObject) { "Payout ranges must be keyed by size." }
        return node.properties().associate { (size, range) ->
            PayoutSize.valueOf(size) to
                PayoutRange(min = range.field("min").integer(), max = range.field("max").integer())
        }
    }

    private fun readRequest(node: JsonNode): AgreementRequest =
        AgreementRequest(
            operationId = GameDocuments.canonicalUuid(node.field("operationId").string()),
            expectedRevision = node.field("expectedRevision").integer(),
            operation = AgreementOperation.valueOf(node.field("operation").string()),
            target = node.optionalField("target")?.string()?.let(::PlayerId),
            size = node.optionalField("size")?.string()?.let(PayoutSize::valueOf),
            allies = node.optionalField("allies")?.integer(),
            offerId = node.optionalField("offerId")?.string()?.let(GameDocuments::canonicalUuid),
            alwaysDecline = node.optionalField("alwaysDecline")?.boolean(),
            expectedAgreementVersion = node.optionalField("expectedAgreementVersion")?.integer(),
        )

    private fun JsonNode.optionalField(name: String): JsonNode? =
        this[name]?.takeUnless(JsonNode::isNull)

    /** Document boundary checks that require seat registration and the committed revision. */
    fun validate(game: StoredGame) {
        val seats = game.header.players.map(Player::id).toSet()
        val agreements = game.agreements
        require(agreements.alwaysDecline.all { it in seats && it !in game.bots }) {
            "Only registered human seats can enable automatic agreement declines."
        }
        require(agreements.receipts.keys.all { it in seats }) {
            "Agreement receipts must belong to registered seats."
        }
        for (requests in agreements.receipts.values) {
            require(
                requests.size <= Agreements.RECEIPT_LIMIT &&
                    requests.distinctBy(AgreementRequest::operationId).size == requests.size
            ) {
                "Agreement receipts require at most 64 distinct operation IDs per seat."
            }
            require(
                requests.all {
                    it.expectedRevision in 1..game.revision &&
                        (it.target == null || it.target in seats)
                }
            ) {
                "Agreement receipts must refer to known seats and committed revisions."
            }
        }
        require(agreements.offers.distinctBy(AgreementOffer::id).size == agreements.offers.size) {
            "Agreement offers require distinct IDs."
        }
        for (offer in agreements.offers) {
            require(
                offer.revision in 1..game.revision &&
                    offer.proposer in seats &&
                    offer.target in seats
            ) {
                "Agreement offers must refer to registered seats and a committed revision."
            }
            require(
                offer.responses.all {
                    it.player in seats && it.revision in offer.revision..game.revision
                }
            ) {
                "Agreement responses require registered seats and committed revisions after the offer."
            }
        }
    }
}
