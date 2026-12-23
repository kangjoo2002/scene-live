"""Actual competing transactions and retention checks, outside the throughput trials."""
import subprocess
from orders import *

def race(same):
    commit('prism')
    before=state()
    op=uuid.uuid4()
    gate=threading.Barrier(3,timeout=4)
    def attempt(i):
        gate.wait()
        return publish('ff' if same or i==0 else 'titles',before['head'],
                       op if same or i==0 else uuid.uuid4(),'node'+str(i+1))
    # Hold the trigger row until both connections actually block inside PostgreSQL.
    p=subprocess.Popen(['docker','exec','-i','scene-v3-db-1','psql','-XqAt','-U','scene','scene_bench'],
                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    print('BEGIN; SELECT revision FROM spatial_generation FOR UPDATE;',file=p.stdin,flush=True)
    assert int(p.stdout.readline())==before['revision']
    with ThreadPoolExecutor(2) as pool:
        jobs=[pool.submit(attempt,i) for i in range(2)]
        try:
            gate.wait()
            deadline=time.monotonic()+2
            while True:
                blocked=int(sql("""SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()
                    AND state='active' AND wait_event_type='Lock'
                    AND (query LIKE 'SELECT revision FROM spatial_generation FOR UPDATE%'
                         OR query LIKE 'INSERT INTO operations%')"""))
                if blocked==2: break
                assert time.monotonic()<deadline
        finally:
            p.communicate('COMMIT;\n',timeout=3)
        results=[j.result(timeout=5) for j in jobs]
    after=state()
    assert after['success']==before['success']+1 and after['revision']==before['revision']+1
    assert max(x['start'] for x in results)<min(x['end'] for x in results)
    assert sorted(x['status'] for x in results)==([200,200] if same else [200,409])
    replay=publish('ff' if same else 'prism',before['head'],op if same else uuid.uuid4(),'node3')
    if same:
        assert {x['version'] for x in results+[replay]}=={after['head']}
        assert replay['replay'] and sum(x['replay'] for x in results)==1
        assert publish('prism',before['head'],op)['status']==409
    else: assert replay['status']==409
    assert state()['head']==after['head']
    assert after['source']==('ff' if results[0]['status']==200 else 'prism')
    return dict(same=same,blocked=blocked,before=before,results=results,after=after,replay=replay)

def rollback():
    commit('prism')
    q=query()
    before=state()
    op=uuid.uuid4()
    ref=reference(q)
    failed=publish('ff',before['head'],op,fail=True)
    assert failed['status']==503
    after=state()
    assert all(before[k]==after[k] for k in before if k!='relationBytes')
    assert reference(q)==ref and part(q,'A','P')['pins']==ref['pins']
    retry=publish('ff',before['head'],op)
    assert retry['status']==200 and reference(q)!=ref
    return dict(before=before,failed=failed,after=after,retry=retry)

def lost():
    import http.client
    commit('prism')
    before=state()
    op=uuid.uuid4()
    params=urlencode(dict(expected=before['head'],operationId=op,action='ff'))
    conn=http.client.HTTPConnection(apps['node3'].split('//')[1],timeout=3)
    conn.request('POST','/internal/publish?'+params)
    # Observe the ledger commit on another connection and discard the unread HTTP response.
    deadline=time.monotonic()+3
    while head()==before['head']: assert time.monotonic()<deadline
    conn.close()
    retry=publish('ff',before['head'],op,'node1')
    after=state()
    assert retry['replay'] and retry['version']==after['head'] and after['success']==before['success']+1
    return dict(before=before,retry=retry,after=after)

def expired():
    commit('prism')
    q=query()
    a=part(q,'A','P')
    old=a['version']
    part(q,'B','P',old)
    commit('ff')
    assert part(q,'B','P',old,'node3')['pins']==[]
    commit('ff')
    commit('ff')
    try: part(q,'B','P',old)
    except HTTPError as e: assert e.code==410
    else: raise AssertionError()
    full=part(q,'full','R')
    assert full['pins']==reference(q)['pins']
    return dict(old=old,expiredStatus=410,retry=1,version=full['version'],state=state())

def unrelated(action):
    q=query()
    def read(path,params):
        with opener.open(apps['node1']+'/api/v2/'+path+'?'+urlencode(params),timeout=3) as r:
            return json.load(r),r.headers.get('X-Stats')
    first=read('map',q)[0]
    read('tiles',q)
    warm=read('tiles',q)[1]
    previous=refs()
    receipt=commit(action)
    current=refs()
    patch=read('map',dict(q,previous=q['bbox'],previousAt=AT,previousKind='ALL',version=first['version']))[0]
    cold=read('tiles',q)[1]
    assert previous==current and receipt['created']==0
    assert patch['base'] is None and int(patch['version'])==int(first['version'])+1
    assert warm.startswith('1,0,') and cold.startswith('2,')
    return dict(previous=first['version'],next=patch['version'],full=True,warm=warm,cold=cold,receipt=receipt)

def titles():
    at='2031-01-02T00:00:00+09:00'
    mixed=run('R','AWB',True)
    q=query(at)
    before=reference(q)
    a=part(q,'A','P')
    commit('titles')
    b=part(q,'B','P',a['version'])
    assert sorted(a['pins']+b['pins'],key=lambda p:p['id'])==before['pins']!=reference(q)['pins']
    return dict(old=before,new=reference(q),p=[a,b],r=mixed)

def edges():
    results=[]
    for at,kind,count in [('01T22:59:59','ALL',0),('01T23:00:00','ALL',2),('02T00:00:00','LIVE',1),
                          ('02T00:00:00','POPUP',1),('02T01:00:00','ALL',0)]:
        q=query('2031-01-'+at+'+09:00',kind=kind)
        g=reference(q)
        assert len(g['pins'])==count
        for mode in ('RP' if at.startswith('02T00') else 'R'):
            a=part(q,'A',mode)
            b=part(q,'B',mode,a['version'] if mode=='P' else None)
            assert sorted(a['pins']+b['pins'],key=lambda p:p['id'])==g['pins']
        results.append(dict(at=at,kind=kind,count=count))
    # Unmanaged source changes invalidate manifests until a managed publication.
    sql("UPDATE slots SET source_url=source_url WHERE false")
    try: part(query(),'A','P')
    except HTTPError as ex: assert ex.code==410
    else: raise AssertionError()
    commit('init')
    return results

def corner():
    x=55886*360/65536-180
    import math
    y=math.degrees(math.atan(math.sinh(math.pi*(1-2*25380/65536))))
    ids="('corner1','corner2')"
    assert sql("SELECT count(*) FROM places WHERE place_id IN "+ids)=='0'
    assert sql("SELECT count(*) FROM events WHERE event_id='corner-event'")=='0'
    sql(f"""BEGIN;
        INSERT INTO events VALUES ('corner-event','Corner',DATE '2030-01-05','about:blank');
        INSERT INTO places SELECT id,id,'Seoul',{x},{y},'about:blank','about:blank','about:blank'
            FROM (VALUES ('corner1'),('corner2')) AS twins(id);
        INSERT INTO stops(event_id,place_id) SELECT 'corner-event',place_id FROM places WHERE place_id IN {ids};
        INSERT INTO slots SELECT 'corner-event',place_id,place_id,'LIVE','2030-01-05 19:00+09',
            '2030-01-05 22:00+09','about:blank' FROM places WHERE place_id IN {ids};
        COMMIT;""")
    try:
        commit('init')
        result=[]
        for west in [x-.002,x]:
            q=query('2030-01-05T20:00:00+09:00',f'{west},{y},{x+.002},{y+.002}')
            g=reference(q)['pins']
            assert [p['id'] for p in g if p['id'].startswith('corner')]==['corner1','corner2']
            for mode in 'RP':
                a=part(q,'A',mode)
                b=part(q,'B',mode,a['version'] if mode=='P' else None)
                merged=sorted(a['pins']+b['pins'],key=lambda p:p['id'])
                assert g==merged
                result.append(dict(mode=mode,bbox=q['bbox'],pins=len(g),owners=[
                    len([p for p in r['pins'] if p['id'].startswith('corner')]) for r in (a,b)]))
        return result
    finally:
        sql(f"""BEGIN; DELETE FROM slots WHERE event_id='corner-event';
            DELETE FROM stops WHERE event_id='corner-event';
            DELETE FROM places WHERE place_id IN {ids};
            DELETE FROM events WHERE event_id='corner-event'; COMMIT;""")
        commit('init')

if __name__=='__main__':
    try:
        for k,f in [('different',lambda:race(False)),('same',lambda:race(True)),('lost',lost),('rollback',rollback),
                    ('expired',expired),('titles',titles),('far',lambda:unrelated('far')),('zero',lambda:unrelated('zero')),('edges',edges),('corner',corner)]:
            print(json.dumps({k:f()}),flush=True)
    finally: commit('prism')
