package live.scene;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.DateTimeException;
import java.time.temporal.ChronoUnit;
import java.util.Arrays;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/v1")
class MapController {
    enum Kind { ALL, LIVE, POPUP }
    record Program(String id, String eventId, String title, String kind,
                   Instant start, Instant end, String source) {}
    record Pin(String id, String label, String address, double lon, double lat,
               String alias, String source, List<Program> programs) {}
    record View(Instant at, List<Pin> pins) {}
    record Guide(String title, LocalDate date, String source, List<Pin> pins) {}

    private final JdbcClient db;
    private final Clock clock;

    MapController(JdbcClient db, Clock clock) {
        this.db = db;
        this.clock = clock;
    }

    static final String PLACES = """
            SELECT p.place_id, p.label, p.address, p.lon, p.lat, p.address_source,
                   s.also_listed_as, e.event_id, e.title, e.local_date, e.primary_source,
                   t.slot_id, t.kind, t.start_inclusive, t.end_exclusive, t.source_url
            FROM places p JOIN stops s USING (place_id) JOIN events e USING (event_id)
            """;
    static final String ORDER = " ORDER BY p.place_id, t.start_inclusive, t.slot_id";

    @GetMapping("/map")
    View map(@RequestParam("bbox") String bbox,
             @RequestParam(value = "at", required = false) String time,
             @RequestParam(value = "kind", required = false) String filter) {
        return full(parse(bbox, time, filter));
    }

    record Area(double[] bounds, Instant at, Kind kind) {
        boolean contains(Pin pin) {
            return bounds[0] <= pin.lon && pin.lon <= bounds[2]
                    && bounds[1] <= pin.lat && pin.lat <= bounds[3];
        }
    }

    Area parse(String bbox, String time, String filter) {
        double[] b;
        Instant at;
        Kind kind;
        try {
            b = Arrays.stream(bbox.split(",", -1)).mapToDouble(Double::parseDouble).toArray();
            at = time == null ? clock.instant() : OffsetDateTime.parse(time).toInstant();
            kind = filter == null ? Kind.ALL : Kind.valueOf(filter);
        } catch (IllegalArgumentException | DateTimeException invalid) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        if (b.length != 4 || !(126.7 <= b[0] && b[0] < b[2] && b[2] <= 127.3
                && 37.4 <= b[1] && b[1] < b[3] && b[3] <= 37.75)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return new Area(b, at, kind);
    }

    View full(Area area) {
        var b = area.bounds;
        var at = area.at;
        var kind = area.kind;
        // Floor to PostgreSQL precision so rounding never crosses a slot boundary.
        var pins = db.sql(PLACES + """
                JOIN slots t USING (event_id, place_id)
                WHERE ST_Intersects(p.location, ST_MakeEnvelope(:w,:s,:e,:n,4326))
                  AND t.start_inclusive <= :at AND :at < t.end_exclusive
                  AND (:kind = 'ALL' OR t.kind = :kind)
                """ + ORDER)
                .param("w", b[0]).param("s", b[1]).param("e", b[2]).param("n", b[3])
                .param("at", java.sql.Timestamp.from(at.truncatedTo(ChronoUnit.MICROS))).param("kind", kind.name())
                .query(MapController::readPins);
        return new View(at, pins);
    }

    @GetMapping("/events/{id}/guide")
    Guide guide(@PathVariable("id") String id) {
        return db.sql(PLACES + """
                LEFT JOIN slots t USING (event_id, place_id)
                WHERE e.event_id = ?
                """ + ORDER).param(id).query(rs -> {
            if (!rs.next()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
            return new Guide(rs.getString("title"), rs.getObject("local_date", LocalDate.class),
                    rs.getString("primary_source"), collectPins(rs));
        });
    }

    static List<Pin> readPins(ResultSet rs) throws SQLException {
        return rs.next() ? collectPins(rs) : List.of();
    }

    private static List<Pin> collectPins(ResultSet rs) throws SQLException {
        var pins = new LinkedHashMap<String, Pin>();
        do {
            String id = rs.getString("place_id");
            if (!pins.containsKey(id)) {
                pins.put(id, place(rs));
            }
            if (rs.getString("slot_id") != null) pins.get(id).programs.add(program(rs));
        } while (rs.next());
        return List.copyOf(pins.values());
    }

    static Pin place(ResultSet rs) throws SQLException {
        return new Pin(rs.getString("place_id"), rs.getString("label"), rs.getString("address"),
                rs.getDouble("lon"), rs.getDouble("lat"), rs.getString("also_listed_as"),
                rs.getString("address_source"), new ArrayList<>());
    }

    static Program program(ResultSet rs) throws SQLException {
        return new Program(rs.getString("slot_id"), rs.getString("event_id"), rs.getString("title"),
                rs.getString("kind"), rs.getTimestamp("start_inclusive").toInstant(),
                rs.getTimestamp("end_exclusive").toInstant(), rs.getString("source_url"));
    }
}
