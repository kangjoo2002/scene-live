package live.scene;

import java.nio.file.Files;
import java.nio.file.Path;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import java.util.Map;
import java.util.UUID;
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
@ActiveProfiles({"spatial","consistency"})
@Testcontainers
class ConsistencyTest {
    @Container
    static PostgreSQLContainer<?> db = new PostgreSQLContainer<>(DockerImageName
            .parse("scene-native-db:17.12-3.6.4").asCompatibleSubstituteFor("postgres"));

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry properties) {
        properties.add("spring.datasource.url", db::getJdbcUrl);
        properties.add("spring.datasource.username", db::getUsername);
        properties.add("spring.datasource.password", db::getPassword);
    }

    @Autowired Publication publication;
    @Autowired ScreenController screen;
    @Autowired JdbcTemplate jdbc;

    @BeforeAll
    static void setup(@Autowired JdbcTemplate db) throws Exception {
        for (var name : new String[]{"v2/generation","v3/schema","v3/fixture"})
            db.execute(Files.readString(Path.of("bench/"+name+".sql")));
    }

    long head() {
        return jdbc.queryForObject("SELECT coalesce(version,0) FROM head", Long.class);
    }

    ScreenController.Piece piece(String part, long version) throws Exception {
        return screen.read(part,Map.of("screen","test","bbox","126.91,37.54,126.93,37.56",
                "at","2031-01-01T12:00:00+09:00","mode","P","version",String.valueOf(version)),
                new MockHttpServletResponse());
    }

    @Test
    void pinAndExpire() throws Exception {
        long start=publication.publish(UUID.randomUUID(),head(),"prism",false).version();
        assertEquals("prism",piece("a",start).pins().getFirst().id());
        publication.publish(UUID.randomUUID(),start,"ff",false);
        assertTrue(piece("b",start).pins().isEmpty());
        assertEquals("ff",piece("b",0).pins().getFirst().id());
        publication.publish(UUID.randomUUID(),head(),"far",false);
        publication.publish(UUID.randomUUID(),head(),"zero",false);
        assertEquals(410,assertThrows(ResponseStatusException.class,()->piece("b",start)).getStatusCode().value());
    }

    @Test
    void rollbackAndReplay() throws Exception {
        long start=publication.publish(UUID.randomUUID(),head(),"prism",false).version();
        UUID id=UUID.randomUUID();
        assertThrows(ResponseStatusException.class,()->publication.publish(id,start,"ff",true));
        assertEquals(start,head());
        assertEquals("prism",jdbc.queryForObject("SELECT place_id FROM slots WHERE slot_id='transfer-slot'",String.class));
        long winner=publication.publish(id,start,"ff",false).version();
        assertEquals(winner,publication.publish(id,start,"ff",false).version());
        assertThrows(ResponseStatusException.class,()->publication.publish(id,start,"prism",false));
        assertThrows(ResponseStatusException.class,()->publication.publish(UUID.randomUUID(),start,"prism",false));
        assertEquals(winner,head());
    }

    private String notice(String place, String source, int hour) {
        UUID id=UUID.randomUUID();
        jdbc.update("""
            INSERT INTO venue_notices VALUES (?, 'transfer-slot', ?, ?,
              timestamptz '2031-01-01 00:00+09' + ? * interval '1 hour', ?)
            """,id,place,source,hour,"https://example.org/"+id);
        return "notice:"+id;
    }

    @Test
    void rainRelocationSurvivesReimport() throws Exception {
        long start=publication.publish(UUID.randomUUID(),head(),"prism",false).version();
        try {
            String feed=notice("prism","feed",7);
            String rain=notice("ff","official",8);
            long initial=publication.publish(UUID.randomUUID(),start,feed,false).version();
            UUID op=UUID.randomUUID();
            assertThrows(ResponseStatusException.class,()->publication.publish(op,initial,rain,true));
            assertEquals(initial,head());
            assertEquals("prism",piece("a",0).pins().getFirst().id());
            long corrected=publication.publish(op,initial,rain,false).version();
            assertTrue(publication.publish(op,initial,rain,false).replay());
            assertTrue(piece("a",0).pins().isEmpty());
            assertEquals("ff",piece("b",0).pins().getFirst().id());
            assertEquals("prism",jdbc.queryForObject("SELECT place_id FROM slots WHERE slot_id='title-a'",String.class));
            for (String stale : new String[]{feed,notice("prism","feed",10),notice("prism","official",7),
                    notice("prism","official",8),notice("outside","official",9),"prism"}) {
                var error=assertThrows(ResponseStatusException.class,
                    ()->publication.publish(UUID.randomUUID(),corrected,stale,false));
                assertEquals(409,error.getStatusCode().value());
                assertEquals(corrected,head());
                assertEquals("ff",piece("b",0).pins().getFirst().id());
            }
            publication.publish(UUID.randomUUID(),corrected,notice("prism","official",9),false);
            assertEquals("prism",piece("a",0).pins().getFirst().id());
        } finally {
            jdbc.update("DELETE FROM applied_notice WHERE slot_id='transfer-slot'");
            jdbc.update("DELETE FROM venue_notices WHERE slot_id='transfer-slot'");
            jdbc.update("UPDATE slots SET source_url='about:blank' WHERE slot_id='transfer-slot'");
        }
    }
}
