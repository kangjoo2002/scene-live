package live.scene;

import java.sql.Timestamp;
import java.time.temporal.ChronoUnit;

import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

import static live.scene.MapController.*;

@Profile("spatial")
@RestController
@RequestMapping("/api/v2")
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
class SpatialController {
    record Patch(String version, String base, View view) {}
    private final JdbcClient db;
    private final MapController maps;
    private final Tiles tiles;

    SpatialController(JdbcClient db, MapController maps, Tiles tiles) {
        this.db = db;
        this.maps = maps;
        this.tiles = tiles;
    }

    private String revision() {
        return db.sql("SELECT revision FROM spatial_generation").query(String.class).single();
    }

    @GetMapping("/map")
    Patch map(@RequestParam("bbox") String bbox, @RequestParam(value = "at", required = false) String at,
              @RequestParam(value = "kind", required = false) String kind, @RequestParam(value = "previous", required = false) String previous,
              @RequestParam(value = "previousAt", required = false) String previousAt, @RequestParam(value = "previousKind", required = false) String previousKind,
              @RequestParam(value = "version", required = false) String version, HttpServletResponse response) {
        Area current = maps.parse(bbox, at, kind);
        Area prior = maps.parse(previous == null ? bbox : previous, previousAt, previousKind);
        long start = System.nanoTime();
        String revision = revision();
        boolean delta = previous != null && previousAt != null && previousKind != null && at != null
                && revision.equals(version) && prior.at().equals(current.at()) && prior.kind() == current.kind();
        View view = delta ? entering(current, prior) : maps.full(current);
        response.setHeader("X-Stats", "2," + rows(view) + "," + (System.nanoTime() - start));
        String base = delta ? version + "|" + previous + "|" + previousAt + "|" + previousKind : null;
        return new Patch(revision, base, view);
    }

    static int rows(View view) {
        return view.pins().stream().mapToInt(p -> p.programs().size()).sum();
    }

    private View entering(Area current, Area old) {
        var b = current.bounds();
        var a = old.bounds();
        var pins = db.sql(PLACES + """
                JOIN slots t USING (event_id, place_id)
                WHERE ST_Intersects(p.location, ST_MakeEnvelope(:w,:s,:e,:n,4326))
                  AND t.start_inclusive <= :at AND :at < t.end_exclusive
                  AND (:kind = 'ALL' OR t.kind = :kind)
                  AND NOT ST_Intersects(p.location, ST_MakeEnvelope(:x,:y,:u,:v,4326))
                """ + ORDER)
                .param("w", b[0]).param("s", b[1]).param("e", b[2]).param("n", b[3])
                .param("x", a[0]).param("y", a[1]).param("u", a[2]).param("v", a[3])
                .param("at", Timestamp.from(current.at().truncatedTo(ChronoUnit.MICROS)))
                .param("kind", current.kind().name()).query(MapController::readPins);
        return new View(current.at(), pins);
    }

    @GetMapping("/tiles")
    View tiles(@RequestParam("bbox") String bbox, @RequestParam(value = "at", required = false) String at,
               @RequestParam(value = "kind", required = false) String kind, HttpServletResponse response) {
        var area = maps.parse(bbox, at, kind);
        long start = System.nanoTime();
        String revision = revision();
        return tiles.read(area, revision, System.nanoTime() - start, response);
    }
}
