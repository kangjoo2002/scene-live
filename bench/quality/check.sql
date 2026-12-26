CREATE TABLE districts AS
SELECT code AS district, ST_MakeValid(ST_GeomFromGeoJSON(body)) AS geom FROM raw;
ALTER TABLE districts ADD PRIMARY KEY(district);
CREATE INDEX ON events(venue,addr,day);
ANALYZE events;
CREATE VIEW valid AS
SELECT *,ST_SetSRID(ST_MakePoint(lon,lat),4326) AS pt
FROM events WHERE lon IS NOT NULL AND lat IS NOT NULL;

-- Compare against the most frequent coordinate on strictly earlier event dates.
-- An ambiguous baseline cannot justify rejecting a location.
CREATE TABLE checks AS
WITH dates AS (
    SELECT DISTINCT venue,addr,day FROM valid WHERE addr IS NOT NULL
), baseline AS (
    SELECT d.*, h.anchor FROM dates d LEFT JOIN LATERAL (
        SELECT ST_SetSRID(ST_MakePoint(lon,lat),4326) AS anchor
        FROM valid v WHERE (v.venue,v.addr)=(d.venue,d.addr) AND v.day<d.day
        GROUP BY lon,lat HAVING count(*)>=3
        ORDER BY count(*) DESC FETCH FIRST 1 ROW WITH TIES
    ) h ON true
), anchors AS (
    SELECT venue,addr,day,(array_agg(anchor))[1] AS anchor
    FROM baseline GROUP BY venue,addr,day HAVING count(anchor)=1
)
SELECT e.*, ST_SetSRID(ST_MakePoint(lon,lat),4326) AS pt,
       ST_Covers(d.geom,ST_SetSRID(ST_MakePoint(lon,lat),4326)) AS inside,
       coalesce(ST_DistanceSphere(a.anchor,ST_SetSRID(ST_MakePoint(lon,lat),4326))>1000,false) AS moved
FROM events e LEFT JOIN districts d USING(district)
LEFT JOIN anchors a USING(venue,addr,day);
ANALYZE events;
ANALYZE districts;
