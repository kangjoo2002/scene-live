CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE events (
    event_id text PRIMARY KEY,
    title text NOT NULL,
    local_date date NOT NULL,
    primary_source text NOT NULL
);
CREATE TABLE places (
    place_id text PRIMARY KEY,
    label text NOT NULL,
    address text NOT NULL,
    lon float8 NOT NULL CHECK (lon BETWEEN -180 AND 180),
    lat float8 NOT NULL CHECK (lat BETWEEN -90 AND 90),
    event_source text NOT NULL,
    address_source text NOT NULL,
    coordinate_source text NOT NULL,
    location geometry(Point,4326) GENERATED ALWAYS AS
        (ST_SetSRID(ST_MakePoint(lon,lat),4326)) STORED
);
CREATE INDEX places_location ON places USING gist(location);
CREATE TABLE stops (
    event_id text REFERENCES events,
    place_id text REFERENCES places,
    also_listed_as text,
    PRIMARY KEY (event_id, place_id)
);
CREATE TABLE slots (
    event_id text NOT NULL,
    place_id text NOT NULL,
    slot_id text PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('LIVE','POPUP')),
    start_inclusive timestamptz NOT NULL,
    end_exclusive timestamptz NOT NULL,
    source_url text NOT NULL,
    FOREIGN KEY (event_id, place_id) REFERENCES stops,
    CHECK (start_inclusive < end_exclusive)
);
CREATE INDEX slots_place_event ON slots(place_id, event_id);
