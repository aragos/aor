package dev.aragos.aor

import com.google.common.truth.Truth.assertThat
import io.ktor.client.request.get
import io.ktor.client.statement.bodyAsText
import io.ktor.http.HttpStatusCode
import io.ktor.server.testing.testApplication
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.Test
import kotlin.time.Duration.Companion.milliseconds
import kotlin.time.TimeSource
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking

class HealthCheckTest {
    @Test
    fun reachableProbeIsHealthy() = withScope { scope ->
        assertThat(HealthCheck(scope) {}.healthy()).isTrue()
    }

    @Test
    fun failingProbeIsUnhealthy() = withScope { scope ->
        assertThat(
                HealthCheck(scope) { throw ServiceFailure(503, "STORAGE_UNAVAILABLE") }.healthy()
            )
            .isFalse()
    }

    @Test
    fun hangingProbeFailsAtTheTimeoutAndIsShared() = withScope { scope ->
        val release = CountDownLatch(1)
        val started = AtomicInteger()
        val check =
            HealthCheck(scope, timeout = 100.milliseconds) {
                started.incrementAndGet()
                release.await(10, TimeUnit.SECONDS)
            }
        val clock = TimeSource.Monotonic.markNow()

        assertThat(check.healthy()).isFalse()
        assertThat(check.healthy()).isFalse()

        assertThat(clock.elapsedNow()).isLessThan(2000.milliseconds)
        assertThat(started.get()).isEqualTo(1)
        release.countDown()
    }

    @Test
    fun healthRouteReportsAnUnreachableDatabaseAsUnavailable() {
        PostgresFixture().use { fixture ->
            val service = fixture.service()
            testApplication {
                application { module(service, hosted = null) }
                assertThat(client.get("/api/health").status).isEqualTo(HttpStatusCode.OK)

                fixture.database.close()
                val response = client.get("/api/health")
                assertThat(response.status).isEqualTo(HttpStatusCode.ServiceUnavailable)
                assertThat(response.bodyAsText()).contains("STORAGE_UNAVAILABLE")
            }
        }
    }

    private fun withScope(block: suspend (CoroutineScope) -> Unit) {
        val scope = CoroutineScope(SupervisorJob())
        try {
            runBlocking { block(scope) }
        } finally {
            scope.cancel()
        }
    }
}
