package dev.aragos.aor

internal object AgreementService {
    /** Changes on public proposals and responses, including automatic declines. */
    fun publicVersion(game: StoredGame): Int =
        publicVersion(game.agreements.offers, AgreementOffer::responses)

    fun publicVersion(view: AgreementsView): Int =
        publicVersion(view.offers, AgreementOfferView::responses)

    private inline fun <T> publicVersion(
        offers: List<T>,
        responses: (T) -> List<AgreementResponse>,
    ): Int = offers.size + offers.sumOf { responses(it).size }

    fun botWrite(
        service: GameService,
        id: String,
        access: GameAccess,
        seat: PlayerId,
        runnerId: String,
        epoch: Int,
        request: AgreementRequest,
    ): BotWork {
        val stored =
            service.store.update(id) { current ->
                BotAutomation.requireCreator(service, current, access)
                BotAutomation.requireLease(current, runnerId, epoch, System.currentTimeMillis())
                if (seat !in current.bots) throw ServiceFailure(403, "BOT_CONTROL_FORBIDDEN")
                if (
                    request.operation == AgreementOperation.PREFERENCE ||
                        request.expectedAgreementVersion == null
                )
                    throw ServiceFailure(400, "INVALID_REQUEST")
                Agreements.apply(current, seat, request)
            }
        return BotAutomation.work(stored, System.currentTimeMillis())
    }
}
