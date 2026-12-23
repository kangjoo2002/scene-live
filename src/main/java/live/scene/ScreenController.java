package live.scene;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Profile;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.*;
import static live.scene.MapController.*;
import static live.scene.Tiles.Tile;

@RestController
@Profile("consistency")
class ScreenController {
    private final MapController maps;
    private final JdbcTemplate db;
    private final ObjectMapper json;

    ScreenController(MapController maps, JdbcTemplate db, ObjectMapper json) {
        this.maps = maps;
        this.db = db;
        this.json = json;
    }

    record Piece(String screen, String bbox, String at, String kind, String part,
                 long version, List<String> tiles, List<Pin> pins) {}

    static String id(Tile t) { return "16/" + t.x() + "/" + t.y(); }

    static List<String> coverage(Area area, String part) {
        double[] b = area.bounds();
        Tile nw = Tile.owner(b[0], b[3]), se = Tile.owner(b[2], b[1]);
        if ((se.x()-nw.x()+1)*(se.y()-nw.y()+1)>100)
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY);
        List<String> keys = new ArrayList<>();
        for (int x=nw.x(); x<=se.x(); x++)
            for (int y=nw.y(); y<=se.y(); y++)
                if (part.equals("full") || (x%2==0)==part.equals("a")) keys.add(id(new Tile(x,y)));
        return keys;
    }

    @GetMapping("/api/v3/{part:a|b|full}")
    @Transactional(readOnly=true, isolation=Isolation.REPEATABLE_READ)
    Piece read(@PathVariable("part") String part, @RequestParam Map<String,String> q,
               HttpServletResponse response) throws JsonProcessingException {
        String bbox=q.get("bbox"), at=q.get("at"), screen=q.get("screen"), mode=q.get("mode");
        if (screen==null || screen.isBlank() || bbox==null || at==null || !("R".equals(mode)||"P".equals(mode)))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        Area area=maps.parse(bbox, at, q.get("kind"));
        List<String> keys=coverage(area,part);
        long version;
        List<Pin> pins;
        int returned;
        if (mode.equals("R") || part.equals("full")) {
            version=db.queryForObject("SELECT revision FROM spatial_generation",Long.class);
            if (part.equals("full")) pins=maps.full(area).pins();
            else {
                var b=area.bounds();
                pins=db.query(PLACES + """
                        JOIN slots t USING(event_id,place_id)
                        WHERE ST_Intersects(p.location,ST_MakeEnvelope(?,?,?,?,4326))
                          AND t.start_inclusive<=? AND ?<t.end_exclusive
                          AND (?='ALL' OR t.kind=?)
                          AND mod(floor((p.lon+180)/360*65536)::int,2)=?
                        """ + ORDER, MapController::readPins, b[0],b[1],b[2],b[3],
                        java.sql.Timestamp.from(area.at().truncatedTo(java.time.temporal.ChronoUnit.MICROS)),
                        java.sql.Timestamp.from(area.at().truncatedTo(java.time.temporal.ChronoUnit.MICROS)),
                        area.kind().name(),area.kind().name(),part.equals("a")?0:1);
            }
            returned=pins.stream().mapToInt(p->p.programs().size()).sum();
        } else {
            String prefix=Publication.scope(area);
            long requested;
            try { requested=Long.parseLong(q.getOrDefault("version","0")); }
            catch (NumberFormatException e) { throw new ResponseStatusException(HttpStatus.BAD_REQUEST); }
            // Check retention in PostgreSQL even on a local content cache hit.
            var valid=db.queryForList("""
                    SELECT v.id FROM head h JOIN published current ON current.id=h.version
                    JOIN spatial_generation g ON g.revision=current.revision
                    JOIN published v ON v.id=coalesce(nullif(?,0),h.version)
                    """,Long.class,requested);
            if (valid.isEmpty()) throw new ResponseStatusException(HttpStatus.GONE);
            version=valid.getFirst();
            var bodies=db.queryForList("""
                    SELECT m.tile,b.id,b.content FROM manifest m JOIN tile_body b ON b.id=m.body
                    WHERE version=? AND m.tile=ANY(?)
                    """,version,keys.stream().map(k->prefix+k).toArray(String[]::new));
            if (bodies.size()!=keys.size()) throw new ResponseStatusException(HttpStatus.GONE);
            pins=new ArrayList<>();
            for (var row:bodies) {
                long body=(Long)row.get("id");
                Pin[] content=cache.get(body);
                if (content==null) {
                    content=json.readValue((String)row.get("content"),Pin[].class);
                    cache.put(body,content);
                }
                for (Pin pin:content) if (area.contains(pin)) pins.add(pin);
            }
            pins.sort(Comparator.comparing(Pin::id));
            returned=bodies.size();
        }
        response.setHeader("X-Stats","2,"+returned+","+version);
        return new Piece(screen,bbox,at,area.kind().name(),part,version,keys,pins);
    }

    private final Map<Long,Pin[]> cache=Collections.synchronizedMap(new LinkedHashMap<>() {
        @Override protected boolean removeEldestEntry(Map.Entry<Long,Pin[]> eldest) { return size()>256; }
    });
}
