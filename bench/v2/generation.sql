BEGIN;
CREATE TABLE spatial_generation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    revision bigint NOT NULL
);
INSERT INTO spatial_generation(revision) VALUES (1);
CREATE FUNCTION spatial_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE spatial_generation SET revision = revision + 1;
    RETURN NULL;
END
$$;
CREATE TRIGGER spatial_change AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON places
    FOR EACH STATEMENT EXECUTE FUNCTION spatial_changed();
CREATE TRIGGER spatial_change AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION spatial_changed();
CREATE TRIGGER spatial_change AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON stops
    FOR EACH STATEMENT EXECUTE FUNCTION spatial_changed();
CREATE TRIGGER spatial_change AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON slots
    FOR EACH STATEMENT EXECUTE FUNCTION spatial_changed();
COMMIT;
