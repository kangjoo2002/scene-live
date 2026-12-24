package live.scene;

import java.util.List;
import java.util.concurrent.*;

import static live.scene.Tiles.*;

final class TileLoads {
    private final ConcurrentMap<Key, FutureTask<List<Row>>> active = new ConcurrentHashMap<>();

    List<Row> load(Key key, Callable<List<Row>> fetch, long timeoutMs) {
        var mine = new FutureTask<>(fetch);
        var other = active.putIfAbsent(key, mine);
        var task = other == null ? mine : other;
        try {
            if (other == null) task.run();
            return task.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (TimeoutException ex) {
            // Release waiters without interrupting a JDBC call owned by a different thread.
            task.cancel(false);
            throw new IllegalStateException(ex);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(ex);
        } catch (ExecutionException ex) {
            throw new IllegalStateException(ex.getCause());
        } finally {
            if (task.isDone()) active.remove(key, task);
        }
    }
}
