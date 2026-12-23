BEGIN;
CREATE TABLE published(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, revision bigint NOT NULL);
CREATE TABLE tile_body(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, content text NOT NULL);
CREATE TABLE manifest(
    version bigint REFERENCES published ON DELETE CASCADE,
    tile text NOT NULL,
    body bigint NOT NULL REFERENCES tile_body,
    PRIMARY KEY(version,tile)
);
CREATE TABLE head(singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), version bigint REFERENCES published);
INSERT INTO head(version) VALUES(NULL);
CREATE TABLE operations(operation_id uuid PRIMARY KEY, expected bigint NOT NULL, action text NOT NULL, result bigint);
COMMIT;
