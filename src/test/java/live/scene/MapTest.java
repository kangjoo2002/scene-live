package live.scene;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import static org.hamcrest.Matchers.contains;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
@Testcontainers
class MapTest {
    @Container
    static PostgreSQLContainer<?> db = new PostgreSQLContainer<>(DockerImageName
            .parse("scene-native-db:17.12-3.6.4").asCompatibleSubstituteFor("postgres"));

    @Test
    @Transactional
    void sharedPlaceExposesOnlyFirstEventAlias() throws Exception {
        jdbc.update("INSERT INTO stops VALUES ('lcd85','chukje','second alias')");
        jdbc.update("INSERT INTO slots SELECT 'lcd85',place_id,'zzz',kind,start_inclusive,end_exclusive,source_url FROM slots WHERE slot_id='show'");
        mvc.perform(map(AREA, SHOW, "ALL"))
                .andExpect(jsonPath("$.pins[0].alias").value("acs,kr"))
                .andExpect(jsonPath("$.pins[0].programs[*].eventId", contains("soar", "lcd85")));
    }

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry properties) {
        properties.add("spring.datasource.url", db::getJdbcUrl);
        properties.add("spring.datasource.username", db::getUsername);
        properties.add("spring.datasource.password", db::getPassword);
    }

    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    static final String AREA = "126.98,37.55,127.00,37.57";
    static final String SHOW = "2026-12-12T20:00:00+09:00";

    MockHttpServletRequestBuilder map(String area, String at, String kind) {
        return get("/api/v1/map").param("bbox", area).param("at", at).param("kind", kind);
    }

    @ParameterizedTest
    @CsvSource({
        "12T19:59:59,LIVE,none",
        "12T19:59:59,POPUP,pop",
        "12T19:59:59.999999999,ALL,pop",
        "12T20:00:00,POPUP,none",
        "12T20:00:00,LIVE,show",
        "12T20:00:00,ALL,show",
        "13T00:30:00,LIVE,show",
        "13T02:00:00,LIVE,none"
    })
    void replay(String time, String kind, String slot) throws Exception {
        var result = mvc.perform(map(AREA, "2026-12-" + time + "+09:00", kind)).andExpect(status().isOk());
        if (slot.equals("none")) result.andExpect(jsonPath("$.pins").isEmpty());
        else result.andExpect(jsonPath("$.pins[*].id", contains("chukje")))
                .andExpect(jsonPath("$.pins[0].programs[*].id", contains(slot)));
    }

    @Test
    void guideIncludesUnscheduledStops() throws Exception {
        mvc.perform(get("/api/v1/events/lcd85/guide")).andExpect(status().isOk())
                .andExpect(jsonPath("$.pins[*].id", contains("ff","freebird","garage","ktg","prism","velr")))
                .andExpect(jsonPath("$.pins[*].programs[*]").isEmpty());
        mvc.perform(map("126.91,37.54,126.94,37.56", "2026-11-27T20:00:00+09:00", "ALL"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.pins").isEmpty());
        mvc.perform(get("/api/v1/events/soar/guide"))
                .andExpect(jsonPath("$.pins[0].programs[*].id", contains("pop", "show")));
        mvc.perform(get("/api/v1/events/missing/guide")).andExpect(status().isNotFound());
    }

    @Test
    @Transactional
    void overlapAndCoincidentPlaces() throws Exception {
        jdbc.update("INSERT INTO slots SELECT event_id,place_id,'extra',kind,start_inclusive,end_exclusive,source_url FROM slots WHERE slot_id='show'");
        mvc.perform(map(AREA, SHOW, "ALL"))
                .andExpect(jsonPath("$.pins[*].id", contains("chukje")))
                .andExpect(jsonPath("$.pins[0].programs[*].id", contains("extra","show")));
        jdbc.update("INSERT INTO places SELECT 'other',label,address,lon,lat,event_source,address_source,coordinate_source FROM places WHERE place_id='chukje'");
        jdbc.update("INSERT INTO stops VALUES ('soar','other',NULL)");
        jdbc.update("INSERT INTO slots SELECT event_id,'other','second',kind,start_inclusive,end_exclusive,source_url FROM slots WHERE slot_id='show'");
        mvc.perform(map(AREA, SHOW, "ALL")).andExpect(jsonPath("$.pins[*].id", contains("chukje","other")));
    }

    @Test
    void boundary() throws Exception {
        mvc.perform(map("126.9909643,37.5627298,127,37.57", SHOW, "ALL"))
                .andExpect(jsonPath("$.pins[*].id", contains("chukje")));
        mvc.perform(map("126.9909644,37.5627298,127,37.57", SHOW, "ALL"))
                .andExpect(jsonPath("$.pins").isEmpty());
    }

    @ParameterizedTest
    @ValueSource(strings = {"bad","127,37.55,126.9,37.6","126.9,37.55,127,37.55",
            "126,37.55,127,37.6","NaN,37.55,127,37.6",AREA + ","})
    void invalidBox(String area) throws Exception {
        mvc.perform(map(area, SHOW, "ALL")).andExpect(status().isBadRequest());
    }

    @Test
    void parameters() throws Exception {
        mvc.perform(map(AREA, "2026-12-12", "ALL")).andExpect(status().isBadRequest());
        mvc.perform(map(AREA, SHOW, "OTHER")).andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/map").param("bbox", AREA)).andExpect(status().isOk())
                .andExpect(jsonPath("$.at").isString());
    }
}
