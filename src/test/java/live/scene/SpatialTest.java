package live.scene;

import java.nio.file.Files;
import java.nio.file.Path;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.web.server.ResponseStatusException;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest
@ActiveProfiles("spatial")
@Testcontainers
class SpatialTest {
    @Container
    static PostgreSQLContainer<?> db = new PostgreSQLContainer<>(DockerImageName
            .parse("scene-native-db:17.12-3.6.4").asCompatibleSubstituteFor("postgres"));

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry properties) {
        properties.add("spring.datasource.url", db::getJdbcUrl);
        properties.add("spring.datasource.username", db::getUsername);
        properties.add("spring.datasource.password", db::getPassword);
    }

    @Autowired JdbcTemplate jdbc;
    @Autowired SpatialController api;
    @Autowired MapController maps;

    @BeforeAll
    static void setup(@Autowired JdbcTemplate jdbc) throws Exception {
        jdbc.execute(Files.readString(Path.of("bench/v2/generation.sql")));
    }

    static final String BOX = "126.98,37.55,127,37.57";
    static final String AT = "2026-12-12T20:00:00+09:00";
    static final String EDGE = "126.9909643,37.5627298,127,37.57";

    SpatialController.Patch patch(String old, String time, String kind, String version) {
        return api.map(BOX, AT, "ALL", old, time, kind, version, new MockHttpServletResponse());
    }

    @ParameterizedTest
    @CsvSource({"2026-12-12T19:59:59+09:00,POPUP", "2026-12-12T11:00:00Z,ALL",
            "2026-12-13T00:30:00+09:00,LIVE", "2026-12-13T02:00:00+09:00,ALL",
            "2026-12-13T01:59:59.9999999+09:00,POPUP"})
    void exactTimeAndOwner(String at, String kind) {
        for (String box : new String[]{EDGE, BOX, "126.7,37.4,127.3,37.75"}) {
            assertEquals(maps.map(box, at, kind), api.tiles(box, at, kind, new MockHttpServletResponse()));
        }
    }

    @Test
    void recover() {
        var first = patch(null,null,null,null);
        assertNull(first.base());
        var version = first.version();
        assertTrue(patch(EDGE,AT,"ALL",version).view().pins().isEmpty());
        assertEquals(first.view(), patch("126.98,37.55,126.99,37.57",AT,"ALL",version).view());
        assertNull(patch(BOX,AT,"LIVE",version).base());
        assertNull(patch(BOX,AT,"ALL","expired").base());
        assertNull(patch(null,AT,"ALL",version).base());
        assertNull(patch(BOX,"2026-12-13T01:00:00+09:00","ALL",version).base());
        assertNull(api.map(BOX,null,"ALL",BOX,AT,"ALL",version,new MockHttpServletResponse()).base());
        assertThrows(ResponseStatusException.class, () -> patch("NaN,1,2,3",AT,"ALL",version));
        assertThrows(ResponseStatusException.class, () -> patch(BOX,"bad","ALL",version));
        assertThrows(ResponseStatusException.class, () -> patch(BOX,AT,"bad",version));
    }

    @Test
    void committedEditsReplaceAllFields() {
        var original = jdbc.queryForMap("""
                SELECT label,lon,also_listed_as,title,source_url FROM places JOIN stops USING(place_id)
                JOIN events USING(event_id) JOIN slots USING(event_id,place_id) WHERE slot_id='show'
                """);
        try {
            for (String update : new String[]{"UPDATE places SET label='changed',lon=126.991 WHERE place_id='chukje'",
                    "UPDATE stops SET also_listed_as='new' WHERE place_id='chukje'",
                    "UPDATE events SET title='edited' WHERE event_id='soar'",
                    "UPDATE slots SET source_url='about:blank' WHERE slot_id='show'"}) {
                var old = patch(null,null,null,null);
                jdbc.update(update);
                var next = patch(BOX,AT,"ALL",old.version());
                assertNull(next.base());
                assertNotEquals(old.view(), next.view());
                assertEquals(maps.map(BOX,AT,"ALL"), next.view());
                assertEquals(next.view(), api.tiles(BOX,AT,"ALL",new MockHttpServletResponse()));
            }
        } finally {
            jdbc.update("UPDATE places SET label=?,lon=? WHERE place_id='chukje'", original.get("label"), original.get("lon"));
            jdbc.update("UPDATE stops SET also_listed_as=? WHERE place_id='chukje'", original.get("also_listed_as"));
            jdbc.update("UPDATE events SET title=? WHERE event_id='soar'", original.get("title"));
            jdbc.update("UPDATE slots SET source_url=? WHERE slot_id='show'", original.get("source_url"));
        }
    }
}
