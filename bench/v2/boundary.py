"""Place two synthetic IDs on the exact same inverse XYZ corner, then move one."""
import json, math
from urllib.parse import urlencode
from run import get, save, session
from diagnostics import internal

def sql(query):
    return internal('print(sql('+repr(query)+'))').strip()

def test(folder,watch):
    x=55886*360/65536-180
    y=math.degrees(math.atan(math.sinh(math.pi*(1-2*25380/65536))))
    ids="('corner1','corner2')"
    assert sql("SELECT count(*) FROM places WHERE place_id IN "+ids)=='0'
    assert sql("SELECT count(*) FROM events WHERE event_id='corner-event'")=='0'
    assert sql("SELECT count(*) FROM slots WHERE slot_id IN "+ids)=='0'
    sql(f"""BEGIN;
    INSERT INTO events VALUES ('corner-event','Corner',DATE '2032-01-01','about:blank');
    INSERT INTO places SELECT id,id,'Seoul',{x},{y},'about:blank','about:blank','about:blank'
        FROM (VALUES ('corner1'),('corner2')) AS twins(id);
    INSERT INTO stops(event_id,place_id) SELECT 'corner-event',place_id FROM places WHERE place_id IN {ids};
    INSERT INTO slots SELECT 'corner-event',place_id,place_id,'LIVE','2032-01-01 11:00+09',
        '2032-01-01 13:00+09','about:blank' FROM places WHERE place_id IN {ids};
    COMMIT;""")
    records=[]
    try:
        bbox=','.join(map(str,[x-.003,y-.003,x+.003,y+.003]))
        args=dict(bbox=bbox,at='2032-01-01T12:00:00+09:00',kind='ALL')
        previous={}
        for step in range(3):
            watch.check()
            if step==2:
                sql("UPDATE places SET label='Moved',lon=lon+.001 WHERE place_id='corner1'")
            ref=get('/api/v1/map?'+urlencode(args))[0]
            body,t=get('/api/v2/tiles?'+urlencode(args))
            patch=json.loads(get('/api/v2/map?'+urlencode({**args,**previous}))[0])
            assert ref==body
            assert [r['id'] for r in json.loads(ref)['pins']]==['corner1','corner2']
            if step==1:
                assert patch['base'] and not patch['view']['pins']
                assert t['headers']['X-Stats'].startswith('1,0,')
            else:
                assert patch['base'] is None and patch['view']==json.loads(ref)
            previous=dict(version=patch['version'],previous=bbox,previousAt=args['at'],previousKind='ALL')
            records.append(dict(step=step,stats=t['headers']['X-Stats'],version=patch['version'],
                                full=not patch['base'],sha=t['sha']))
        assert records[-1]['sha']!=records[0]['sha']
        save(folder/'corner.json',records)
    finally:
        sql(f"""BEGIN;
        DELETE FROM slots WHERE event_id='corner-event';
        DELETE FROM stops WHERE event_id='corner-event';
        DELETE FROM places WHERE place_id IN {ids};
        DELETE FROM events WHERE event_id='corner-event';
        COMMIT;""")

if __name__=='__main__':
    with session('corner') as args: test(*args)
