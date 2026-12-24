package live.scene;

import java.time.Instant;
import java.util.List;
import java.util.concurrent.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static live.scene.Tiles.*;

class TileLoadsTest {
    private final TileLoads loads = new TileLoads();
    private final Key key = new Key("1", Instant.EPOCH, new Tile(2, 3));

    @Test void failureAllowsRetry() {
        assertThrows(IllegalStateException.class, () -> loads.load(key, () -> { throw new Exception(); }, 500));
        assertEquals(List.of(), loads.load(key, List::of, 500));
    }

    @Test void timeoutReleasesKeyAndGenerationIsIndependent() throws Exception {
        var started = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            var owner = pool.submit(() -> loads.load(key, () -> {
                started.countDown();
                release.await(5, TimeUnit.SECONDS);
                return List.of();
            }, 500));
            try {
                assertTrue(started.await(2, TimeUnit.SECONDS));
                var newer = new Key("2", key.hour(), key.tile());
                assertEquals(List.of(), loads.load(newer, List::of, 100));
                assertThrows(IllegalStateException.class, () -> loads.load(key, List::of, 5));
                assertEquals(List.of(), loads.load(key, List::of, 100));
            } finally {
                release.countDown();
            }
            assertInstanceOf(CancellationException.class, assertThrows(ExecutionException.class, owner::get).getCause());
        }
    }
}
