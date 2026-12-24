package live.scene;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.*;

import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;

import static live.scene.MapController.*;

@Component
@Profile("spatial")
class Tiles {
    static final int SCALE = 1 << 16;
    record Tile(int x, int y) {
        static Tile owner(double lon, double lat) {
            var rad = Math.toRadians(lat);
            return new Tile((int) ((lon + 180) / 360 * SCALE),
                    (int) ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2 * SCALE));
        }
        static double lon(int x) { return 360.0 * x / SCALE - 180; }
        static double lat(int y) { return Math.toDegrees(Math.atan(Math.sinh(Math.PI * (1 - 2.0 * y / SCALE)))); }
    }
    record Key(String revision, Instant hour, Tile tile) {}
    record Row(Pin place, Program program) {}

    private final Map<Key, List<Row>> cache = new LinkedHashMap<>(128, .75f, true);
    private final TileLoads loads = new TileLoads();
    private int retained;
    private volatile boolean bypass;

    void bypass(boolean value) { bypass = value; }
    private final JdbcClient db;
    private final MapController maps;

    Tiles(JdbcClient db, MapController maps) {
        this.db = db;
        this.maps = maps;
    }

    synchronized int clear(ObjectMapper json) throws JsonProcessingException {
        int bytes = json.writeValueAsBytes(cache.values()).length;
        cache.clear();
        retained = 0;
        return bytes;
    }

    private synchronized void store(Key key, List<Row> rows) {
        if (cache.containsKey(key) || rows.size() > 20000) return;
        cache.put(key, rows);
        retained += rows.size();
        while (cache.size() > 128 || retained > 20000)
            retained -= cache.remove(cache.keySet().iterator().next()).size();
    }

    View read(Area area, String revision, long elapsed, HttpServletResponse response) {
        var b = area.bounds();
        Tile nw = Tile.owner(b[0], b[3]), se = Tile.owner(b[2], b[1]);
        if ((se.x - nw.x + 1) * (se.y - nw.y + 1) > 64) {
            long start = System.nanoTime();
            var view = maps.full(area);
            response.setHeader("X-Stats", "2," + SpatialController.rows(view) + "," + (elapsed + System.nanoTime() - start));
            return view;
        }
        var hour = area.at().truncatedTo(java.time.temporal.ChronoUnit.HOURS);
        var parts = new HashMap<Tile, List<Row>>();
        var missing = new LinkedHashMap<Tile, List<Row>>();
        synchronized (this) {
            for (int x = nw.x; x <= se.x; x++) {
                for (int y = nw.y; y <= se.y; y++) {
                    var tile = new Tile(x, y);
                    var rows = bypass ? null : cache.get(new Key(revision, hour, tile));
                    if (rows == null) missing.put(tile, new ArrayList<>());
                    else parts.put(tile, rows);
                }
            }
        }
        int fetched = 0;
        boolean selected = !missing.isEmpty();
        if (missing.size() == 1 && !bypass) {
            var tile = missing.keySet().iterator().next();
            var key = new Key(revision, hour, tile);
            int[] count = {-1};
            long start = System.nanoTime();
            var result = loads.load(key, () -> {
                synchronized (this) {
                    var hit = cache.get(key);
                    if (hit != null) return hit;
                }
                count[0] = fetch(hour, missing);
                var loaded = List.copyOf(missing.get(tile));
                store(key, loaded);
                return loaded;
            }, 1000);
            long duration = System.nanoTime() - start;
            selected = count[0] >= 0;
            if (selected) {
                elapsed += duration;
                fetched = count[0];
            } else response.setHeader("X-Wait-Ns", Long.toString(duration));
            missing.put(tile, result);
        } else if (selected) {
            long start = System.nanoTime();
            fetched = fetch(hour, missing);
            elapsed += System.nanoTime() - start;
            if (!bypass) missing.forEach((tile, rows) -> store(new Key(revision, hour, tile), rows));
        }
        int hits = parts.size();
        parts.putAll(missing);
        var pins = new TreeMap<String, Pin>();
        for (var rows : parts.values()) {
            for (Row row : rows) {
                var p = row.place;
                var t = row.program;
                if (!area.contains(p) || area.at().isBefore(t.start()) || !area.at().isBefore(t.end())
                        || area.kind() != Kind.ALL && !area.kind().name().equals(t.kind())) continue;
                pins.computeIfAbsent(p.id(), id -> new Pin(id, p.label(), p.address(), p.lon(), p.lat(),
                        p.alias(), p.source(), new ArrayList<>())).programs().add(t);
            }
        }
        synchronized (this) {
            response.setHeader("X-Stats", (selected ? 2 : 1) + "," + fetched + "," + elapsed
                    + "," + hits + "," + missing.size() + "," + retained + "," + cache.size());
        }
        return new View(area.at(), List.copyOf(pins.values()));
    }

    private int fetch(Instant hour, Map<Tile, List<Row>> missing) {
        var clauses = new StringJoiner(" OR ");
        Map<String, Object> params = new HashMap<>();
        for (var tile : missing.keySet()) {
            String i = String.valueOf(params.size());
            // Pad inverse projection rounding. Only the forward owner can retain a row.
            params.put("w"+i, Tile.lon(tile.x) - 1e-10);
            params.put("e"+i, Tile.lon(tile.x + 1) + 1e-10);
            params.put("s"+i, Tile.lat(tile.y + 1) - 1e-10);
            params.put("n"+i, Tile.lat(tile.y) + 1e-10);
            clauses.add("ST_Intersects(p.location,ST_MakeEnvelope(:w%1$s,:s%1$s,:e%1$s,:n%1$s,4326))".formatted(i));
        }
        int[] count = {0};
        db.sql(PLACES + " JOIN slots t USING (event_id, place_id) WHERE (" + clauses
                + ") AND t.start_inclusive < :until AND t.end_exclusive > :hour" + ORDER)
                .params(params).param("hour", Timestamp.from(hour)).param("until", Timestamp.from(hour.plusSeconds(3600)))
                .query((RowCallbackHandler) rs -> {
                    count[0]++;
                    var pin = place(rs);
                    var bucket = missing.get(Tile.owner(pin.lon(), pin.lat()));
                    if (bucket != null) bucket.add(new Row(pin, program(rs)));
                });
        return count[0];
    }
}
