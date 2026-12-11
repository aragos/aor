package dev.aragos.aor

import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Answers within [timeout] so platform health checks see an unreachable dependency as a quick
 * failure instead of a hung request. A probe that outlives the timeout keeps running in [scope] and
 * later checks share it, so an outage never stacks blocked connection attempts.
 */
internal class HealthCheck(
    private val scope: CoroutineScope,
    private val timeout: Duration = 2.seconds,
    private val probe: () -> Unit,
) {
    private var inFlight: Deferred<Boolean>? = null

    suspend fun healthy(): Boolean {
        val check =
            synchronized(this) {
                inFlight?.takeIf { it.isActive }
                    ?: scope
                        .async(Dispatchers.IO) {
                            try {
                                probe()
                                true
                            } catch (_: Exception) {
                                false
                            }
                        }
                        .also { inFlight = it }
            }
        return withTimeoutOrNull(timeout) { check.await() } ?: false
    }
}
