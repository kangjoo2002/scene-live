package live.scene;

import jakarta.servlet.http.HttpServletResponse;
import java.util.Map;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

import static live.scene.MapController.*;

@Profile("spatial")
@RestController
@RequestMapping("/internal")
class Experiment {
    private final JdbcClient db;
    private final MapController maps;
    private final Tiles tiles;
    private final SpatialController spatial;
    private final ObjectMapper json;

    Experiment(JdbcClient db, MapController maps, Tiles tiles, ObjectMapper json, SpatialController spatial) {
        this.spatial = spatial;
        this.db = db;
        this.maps = maps;
        this.tiles = tiles;
        this.json = json;
    }

    record Cost(long queryAndMapNs, long serializeNs, int bytes, int rows) {}

    @GetMapping("/cost/{mode}")
    Cost cost(@PathVariable("mode") String mode, @RequestParam Map<String,String> params,
              HttpServletResponse response) throws JsonProcessingException {
        String box = params.get("bbox"), at = params.get("at"), kind = params.get("kind");
        long start = System.nanoTime();
        Object result = switch (mode) {
            case "D" -> spatial.map(box, at, kind, params.get("previous"), params.get("previousAt"),
                    params.get("previousKind"), params.get("version"), response);
            case "T" -> spatial.tiles(box, at, kind, response);
            default -> maps.map(box, at, kind);
        };
        long mapped = System.nanoTime();
        byte[] bytes = json.writeValueAsBytes(result);
        long end = System.nanoTime();
        var view = result instanceof SpatialController.Patch patch ? patch.view() : (View) result;
        return new Cost(mapped - start, end - mapped, bytes.length, SpatialController.rows(view));
    }

    @PostMapping("/bypass")
    void bypass(@RequestParam("enabled") boolean enabled) {
        tiles.bypass(enabled);
    }

    @PostMapping("/cold")
    int clear() throws JsonProcessingException {
        return tiles.clear(json);
    }

    record Observation(String version, View view) {}

    private String version() {
        return db.sql("SELECT revision FROM spatial_generation").query(String.class).single();
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    @GetMapping("/tile/{x}")
    Observation tile(@PathVariable("x") int x) {
        if (x != 55872 && x != 55873) throw new IllegalArgumentException();
        var t = new Tiles.Tile(x, 25382);
        String bbox = Tiles.Tile.lon(x) + "," + Tiles.Tile.lat(t.y()+1) + ","
                + Tiles.Tile.lon(x+1) + "," + Tiles.Tile.lat(t.y());
        String revision = version();
        View view = maps.map(bbox, "2031-01-01T12:00:00+09:00", "ALL");
        return new Observation(revision, new View(view.at(), view.pins().stream()
                .filter(p -> Tiles.Tile.owner(p.lon(), p.lat()).equals(t)).toList()));
    }

    @Transactional
    @PostMapping("/move")
    Observation move() {
        int changed = db.sql("UPDATE slots SET place_id='ff' WHERE slot_id='transfer-slot' "
                + "AND event_id='transfer-event' AND place_id='prism'").update();
        if (changed != 1) throw new IllegalStateException();
        return new Observation(version(), maps.map("126.91,37.54,126.93,37.56", "2031-01-01T12:00:00+09:00", "ALL"));
    }
}
