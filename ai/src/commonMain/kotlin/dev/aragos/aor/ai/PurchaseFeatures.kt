package dev.aragos.aor.ai

import dev.aragos.aor.AdvanceQuote

/**
 * Frozen purchase-v1 inputs. A null [quote] represents stopping, with [pass] set to one. Prices,
 * credits, income and gaps use dollars. Misery is the change in printed track value. Follow-ups,
 * routes and rivals are counts. [earlyRoutes] weights funded routes by turn priority.
 */
internal class PurchaseFeatures(
    val quote: AdvanceQuote?,
    val cashShare: Double = 0.0,
    val earlyRoutes: Double = 0.0,
    val followups: Int = 0,
    val fundedRoutes: Int = 0,
    val futureCredit: Double = 0.0,
    val handExposure: Double = 0.0,
    val income: Double = 0.0,
    val lateSpend: Double = 0.0,
    val leaderCredit: Int = 0,
    val military: Double = 0.0,
    val misery: Int = 0,
    val reliefRating: Int = 0,
    val reliefTier: Double = 0.0,
    val reserveGap: Double = 0.0,
    val rivals: Int = 0,
    val routeValue: Double = 0.0,
    val routes: Int = 0,
    val savings: Int = 0,
    val unlocked: Int = 0,
) {
    val cashCost: Double = quote?.price?.toDouble() ?: 0.0
    val discount: Double = quote?.effectiveDiscount?.toDouble() ?: 0.0
    val pass: Double = if (quote == null) 1.0 else 0.0

    /** Stable input names used by the strategy campaign in addition to its forecast features. */
    fun asMap(): Map<String, Double> =
        mapOf(
            "cashCost" to cashCost,
            "cashShare" to cashShare,
            "discount" to discount,
            "earlyRoutes" to earlyRoutes,
            "followups" to followups.toDouble(),
            "fundedRoutes" to fundedRoutes.toDouble(),
            "futureCredit" to futureCredit,
            "handExposure" to handExposure,
            "income" to income,
            "lateSpend" to lateSpend,
            "leaderCredit" to leaderCredit.toDouble(),
            "military" to military,
            "misery" to misery.toDouble(),
            "pass" to pass,
            "reliefRating" to reliefRating.toDouble(),
            "reliefTier" to reliefTier,
            "reserveGap" to reserveGap,
            "rivals" to rivals.toDouble(),
            "routeValue" to routeValue,
            "routes" to routes.toDouble(),
            "savings" to savings.toDouble(),
            "unlocked" to unlocked.toDouble(),
        )

    /**
     * Sum weighted differences in the same lexicographic order as the independent study. Subtract
     * before multiplying so close decisions and exact ties agree with the frozen model.
     */
    fun gainOver(hard: PurchaseFeatures): Double {
        var gain = 0.0001938914416491766 * (cashCost - hard.cashCost)
        gain += 0.011491474736406061 * (cashShare - hard.cashShare)
        gain += 0.0005800861353123205 * (discount - hard.discount)
        gain += -0.009861779281707539 * (earlyRoutes - hard.earlyRoutes)
        gain += -3.981032274051374e-06 * (followups - hard.followups)
        gain += 0.00733305520379345 * (fundedRoutes - hard.fundedRoutes)
        gain += 0.0006105224292707417 * (futureCredit - hard.futureCredit)
        gain += -0.002496571083187615 * (handExposure - hard.handExposure)
        gain += 0.0004291542294916921 * (income - hard.income)
        gain += 0.0005479804858042314 * (lateSpend - hard.lateSpend)
        gain += 0.00044091892919896386 * (leaderCredit - hard.leaderCredit)
        gain += 0.007916093921608218 * (military - hard.military)
        gain += -6.373781303747569e-05 * (misery - hard.misery)
        gain += 0.029692947318592004 * (pass - hard.pass)
        gain += -0.0006874658413526242 * (reliefRating - hard.reliefRating)
        gain += 0.012491640385746799 * (reliefTier - hard.reliefTier)
        gain += -0.0012120425627233679 * (reserveGap - hard.reserveGap)
        gain += 0.0036814531826701072 * (rivals - hard.rivals)
        gain += -0.005012784664267232 * (routeValue - hard.routeValue)
        gain += 0.00612131474670663 * (routes - hard.routes)
        gain += 0.001326063217053729 * (savings - hard.savings)
        gain += 0.0009832868070454184 * (unlocked - hard.unlocked)
        return gain
    }
}
