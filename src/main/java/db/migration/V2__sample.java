package db.migration;

import java.io.InputStream;
import java.util.List;
import org.flywaydb.core.api.migration.BaseJavaMigration;
import org.flywaydb.core.api.migration.Context;
import org.postgresql.PGConnection;
import org.springframework.core.io.ClassPathResource;

public class V2__sample extends BaseJavaMigration {
    @Override
    public void migrate(Context context) throws Exception {
        var copy = context.getConnection().unwrap(PGConnection.class).getCopyAPI();
        for (String table : List.of("events", "places", "stops", "slots")) {
            try (InputStream input = new ClassPathResource("sample/" + table + ".tsv").getInputStream()) {
                copy.copyIn("COPY " + table + " FROM STDIN WITH (FORMAT csv, HEADER MATCH, DELIMITER E'\\t')", input);
            }
        }
    }
}
