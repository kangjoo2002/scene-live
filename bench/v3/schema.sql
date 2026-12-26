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

-- Only the trusted importer writes these immutable input rows. Arrival order is irrelevant.
CREATE TABLE venue_notices(
    id uuid PRIMARY KEY,
    slot_id text NOT NULL REFERENCES slots,
    place_id text NOT NULL REFERENCES places,
    source text NOT NULL CHECK(source IN ('feed','official')),
    issued_at timestamptz NOT NULL,
    evidence text NOT NULL CHECK(length(evidence)>0),
    UNIQUE(slot_id,id)
);
CREATE TABLE applied_notice(
    slot_id text PRIMARY KEY,
    notice_id uuid NOT NULL,
    FOREIGN KEY(slot_id,notice_id) REFERENCES venue_notices(slot_id,id)
);
