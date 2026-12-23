BEGIN;
INSERT INTO events VALUES
 ('transfer-event','공연장 이전 실험','2031-01-01','about:blank'),
 ('path-event','이동 경로 공연','2030-01-05','about:blank'),
 ('pair-a','A','2031-01-01','about:blank'),('pair-b','B','2031-01-01','about:blank');
INSERT INTO places SELECT name,name,'Seoul',x,37.56,'about:blank','about:blank','about:blank'
 FROM (VALUES ('west',126.9999),('east',127.0001),('outside',127.25)) p(name,x);
INSERT INTO stops(event_id,place_id) VALUES ('transfer-event','prism'),('transfer-event','ff'),
 ('path-event','west'),('path-event','east'),('pair-a','prism'),('pair-b','ff');
INSERT INTO slots VALUES
 ('transfer-event','prism','transfer-slot','LIVE','2031-01-01 11:00+09','2031-01-01 13:00+09','about:blank'),
 ('path-event','west','path-slot','LIVE','2030-01-05 19:00+09','2030-01-05 21:00+09','about:blank'),
 ('pair-a','prism','title-a','LIVE','2031-01-01 23:00+09','2031-01-02 01:00+09','about:blank'),
 ('pair-b','ff','title-b','POPUP','2031-01-01 23:00+09','2031-01-02 01:00+09','about:blank');
COMMIT;
