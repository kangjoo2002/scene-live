\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
 IF current_database() <> 'scene_bench' OR current_user <> 'scene' THEN
   RAISE EXCEPTION 'Dedicated benchmark database required';
 END IF;
END $$;
CREATE TEMP TABLE config (
 n int CHECK (n IN (10000,100000,1000000)),
 hot int CHECK (hot BETWEEN -1 AND n/2), seed int
) ON COMMIT DROP;
INSERT INTO config VALUES (:'slots', :'hot', :'seed');

DELETE FROM slots WHERE event_id LIKE 'sim-%';
DELETE FROM stops WHERE event_id LIKE 'sim-%';
DELETE FROM places WHERE place_id LIKE 'sim-%';
DELETE FROM events WHERE event_id LIKE 'sim-%';

INSERT INTO events SELECT 'sim-e'||i, 'Synthetic '||i, DATE '2030-01-05','about:blank'
 FROM config, generate_series(0,n/100-1) i;

-- Keep the moving corridor free of background points as total size grows.
WITH samples AS MATERIALIZED (
 SELECT i, hot, i < hot AS dense,
   ('x'||substr(md5(seed||':x:'||(CASE WHEN i%100=1 THEN i-1 ELSE i END)),1,8))::bit(32)::bigint/4294967296.0 AS x,
   ('x'||substr(md5(seed||':y:'||(CASE WHEN i%100=1 THEN i-1 ELSE i END)),1,8))::bit(32)::bigint/4294967296.0 AS y
 FROM config, generate_series(0,n/2-1) i
), coords AS (
 SELECT i,hot,dense,CASE WHEN dense THEN 126.98+x*0.04 ELSE 126.8+x*0.36 END lon,
   CASE WHEN dense THEN 37.55+y*0.02 ELSE 37.45+y*0.22 END lat FROM samples
)
INSERT INTO places
 SELECT 'sim-p'||i,'Venue '||i,'Seoul',
   CASE WHEN hot >= 0 AND NOT dense AND lon BETWEEN 126.98 AND 127.02 AND lat BETWEEN 37.55 AND 37.57
     THEN lon+0.05 ELSE lon END,lat,'about:blank','about:blank','about:blank' FROM coords;

INSERT INTO stops SELECT 'sim-e'||(i/50),'sim-p'||i,NULL
 FROM config, generate_series(0,n/2-1) i;
INSERT INTO slots
 SELECT 'sim-e'||(i/100),'sim-p'||(i/2),'sim-s'||i,
   CASE WHEN i%3=0 THEN 'POPUP' ELSE 'LIVE' END,
   start_at, start_at + (2+i%5)*interval '1 hour','about:blank'
 FROM config, generate_series(0,n-1) i,
 LATERAL (SELECT timestamptz '2030-01-05 16:00+09' + (i%8)*interval '1 hour' start_at) t;
ANALYZE events;
ANALYZE places;
ANALYZE stops;
ANALYZE slots;
SELECT count(distinct event_id) events,count(distinct place_id) places,count(*) slots,
 count(*) FILTER (WHERE start_inclusive <= '2030-01-05 20:00+09' AND end_exclusive > '2030-01-05 20:00+09') active
 FROM slots WHERE event_id LIKE 'sim-%';
COMMIT;
