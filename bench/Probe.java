package live.scene;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.time.Instant;
import java.util.List;

// Standalone diagnostic JVM, no server traffic. Reuse the exact baseline row mapper.
public class Probe {
    @SuppressWarnings("unchecked")
    public static void main(String[] args) throws Exception {
        var reader = MapController.class.getDeclaredMethod("readPins", ResultSet.class);
        reader.setAccessible(true);
        var json = new ObjectMapper().findAndRegisterModules()
                .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
        var at = Instant.parse("2030-01-05T11:00:00Z");
        System.out.println("case,trial,iteration,pins,bytes,jdbcNs,mapNs,jsonNs");
        try (var connection = DriverManager.getConnection(System.getenv("SPRING_DATASOURCE_URL"),
                "scene", System.getenv("POSTGRES_PASSWORD"))) {
            for (int trial = 0; trial <= 3; trial++) {
                for (String name : args.length == 0 ? List.of("A","C","F","W") : List.of(args)) {
                    String sql = Files.readString(Path.of("/probe/"+name+".sql"));
                    try (var statement = connection.prepareStatement(sql)) {
                        for (int i = 0; i < 30; i++) {
                            long start = System.nanoTime();
                            try (var rs = statement.executeQuery()) {
                                long fetched = System.nanoTime();
                                var pins = (List<MapController.Pin>)reader.invoke(null,rs);
                                var response = new MapController.View(at,pins);
                                long mapped = System.nanoTime();
                                byte[] bytes = json.writeValueAsBytes(response);
                                long end = System.nanoTime();
                                System.out.printf("%s,%d,%d,%d,%d,%d,%d,%d%n", name,trial,i,
                                        pins.size(),bytes.length,fetched-start,mapped-fetched,end-mapped);
                            }
                        }
                    }
                }
            }
        }
    }
}
