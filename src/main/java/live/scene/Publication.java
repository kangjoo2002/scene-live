package live.scene;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.context.annotation.Profile;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.*;
import static live.scene.MapController.*;

@RestController
@Profile("consistency")
class Publication {
    private final JdbcTemplate db;
    private final MapController maps;
    private final ObjectMapper json;
    Publication(JdbcTemplate db, MapController maps, ObjectMapper json) {
        this.db=db;
        this.maps=maps;
        this.json=json;
    }

    record Region(String time, double west, double south, double east, double north) {
        String box() { return west+","+south+","+east+","+north; }
    }
    private static final List<Region> regions=List.of(
            new Region("2031-01-01T15:00:00Z",126.90,37.535,126.94,37.565),
            new Region("2031-01-01T03:00:00Z",126.90,37.535,126.94,37.565),
            new Region("2030-01-05T11:00:00Z",126.975,37.545,127.025,37.575));

    static String scope(Area area) {
        var b=area.bounds();
        for (var r:regions) {
            if (area.at().toString().equals(r.time) && r.west<=b[0] && r.south<=b[1] && b[2]<=r.east && b[3]<=r.north)
                return r.time+"/"+area.kind()+"/";
        }
        throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY);
    }

    record Receipt(long version, boolean replay, int changed, int created, int reused, long cleanupNs) {}
    private static ResponseStatusException conflict() { return new ResponseStatusException(HttpStatus.CONFLICT); }

    @PostMapping("/internal/publish")
    @Transactional(rollbackFor=Exception.class)
    Receipt publish(@RequestParam("operationId") UUID operation, @RequestParam("expected") long expected,
                    @RequestParam("action") String action,
                    @RequestParam(value="fail",defaultValue="false") boolean fail) throws Exception {
        if (action.startsWith("notice:")) {
            try { UUID.fromString(action.substring(7)); }
            catch (IllegalArgumentException invalid) { throw new ResponseStatusException(HttpStatus.BAD_REQUEST); }
        }
        if (db.update("INSERT INTO operations VALUES (?,?,?,NULL) ON CONFLICT DO NOTHING",operation,expected,action)==0) {
            var old=db.queryForMap("SELECT * FROM operations WHERE operation_id=?",operation);
            if (!action.equals(old.get("action")) || !Long.valueOf(expected).equals(old.get("expected"))) throw conflict();
            return new Receipt((Long)old.get("result"),true,0,0,0,0);
        }
        // Serialize with the source triggers, including unrelated edits, through materialization.
        db.queryForObject("SELECT revision FROM spatial_generation FOR UPDATE",Long.class);
        int changed=action.startsWith("notice:") ? applyNotice(UUID.fromString(action.substring(7))) : switch (action) {
            case "init" -> 0;
            case "prism","ff" -> moveFixture("transfer-slot", action);
            case "west","east" -> moveFixture("path-slot", action);
            case "titles" -> db.update("UPDATE events SET title=title||'!' WHERE event_id IN ('pair-a','pair-b')");
            case "far" -> db.update("UPDATE places SET label=label||'!' WHERE place_id='outside'");
            case "zero" -> db.update("UPDATE slots SET kind='LIVE' WHERE false");
            default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        };
        if (changed!=switch (action) { case "init","zero" -> 0; case "titles" -> 2; default -> 1; }) throw conflict();
        long version=db.queryForObject("""
                INSERT INTO published(revision) SELECT revision FROM spatial_generation RETURNING id
                """,Long.class);
        Map<String,List<Pin>> tiles=new TreeMap<>();
        for (var r:regions) for (Kind kind:Kind.values()) {
            Area area=maps.parse(r.box(),r.time,kind.name());
            var prefix=scope(area);
            for (var key:ScreenController.coverage(area,"full")) tiles.put(prefix+key,new ArrayList<>());
            for (var p:maps.full(area).pins())
                tiles.get(prefix+ScreenController.id(Tiles.Tile.owner(p.lon(),p.lat()))).add(p);
        }
        var old=new HashMap<String,Map<String,Object>>();
        for (var row:db.queryForList("""
                SELECT tile,body,content FROM manifest JOIN tile_body ON body=id WHERE version=?
                """,expected)) old.put((String)row.get("tile"),row);
        var refs=new ArrayList<Object[]>();
        int created=0;
        for (var entry:tiles.entrySet()) {
            String content=json.writeValueAsString(entry.getValue());
            var previous=old.get(entry.getKey());
            long id;
            if (previous!=null && content.equals(previous.get("content"))) id=(Long)previous.get("body");
            else {
                id=db.queryForObject("INSERT INTO tile_body(content) VALUES (?) RETURNING id",Long.class,content);
                created++;
            }
            refs.add(new Object[]{version,entry.getKey(),id});
        }
        db.batchUpdate("INSERT INTO manifest VALUES (?,?,?)",refs);
        if (fail) throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        if (db.update("UPDATE head SET version=? WHERE coalesce(version,0)=?",version,expected)!=1) throw conflict();
        db.update("UPDATE operations SET result=? WHERE operation_id=?",version,operation);
        long cleanup=System.nanoTime();
        db.update("DELETE FROM published WHERE id IN (SELECT id FROM published ORDER BY id DESC OFFSET 3)");
        db.update("DELETE FROM tile_body WHERE NOT EXISTS (SELECT FROM manifest WHERE body=tile_body.id)");
        return new Receipt(version,false,changed,created,refs.size()-created,System.nanoTime()-cleanup);
    }

    private int moveFixture(String slot, String place) {
        return db.update("""
                UPDATE slots SET place_id=? WHERE slot_id=?
                AND NOT EXISTS (SELECT 1 FROM applied_notice WHERE slot_id=slots.slot_id)
                """,place,slot);
    }

    // Called under the same generation lock and transaction as the snapshot switch.
    private int applyNotice(UUID id) {
        return db.update("""
                WITH accepted AS (
                    INSERT INTO applied_notice(slot_id,notice_id)
                    SELECT slot_id,id FROM venue_notices WHERE id=?
                    ON CONFLICT(slot_id) DO UPDATE SET notice_id=excluded.notice_id
                    WHERE EXISTS (
                        SELECT FROM venue_notices prev, venue_notices next
                        WHERE prev.id=applied_notice.notice_id AND next.id=excluded.notice_id
                          AND next.issued_at>prev.issued_at
                          AND (prev.source='feed' OR next.source='official')
                    )
                    RETURNING slot_id,notice_id
                )
                UPDATE slots s SET place_id=n.place_id,source_url=n.evidence
                FROM accepted a JOIN venue_notices n ON n.id=a.notice_id
                JOIN stops t ON t.place_id=n.place_id
                WHERE s.slot_id=a.slot_id AND s.event_id=t.event_id
                """,id);
    }
}
