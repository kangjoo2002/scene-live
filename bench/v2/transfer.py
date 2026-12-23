"""On-host only. A gate opens only after the preceding HTTP transaction completes."""
import json, math, threading
from concurrent.futures import ThreadPoolExecutor
from host import guard, containers, get, opener, Request, sql

orders={'ABW':['prism'],'BAW':['prism'],'WAB':['ff'],'WBA':['ff'],'AWB':['prism','ff'],'BWA':[]}
control='/api/v1/map?bbox=126.91,37.54,126.93,37.56&at=2031-01-01T12:00:00%2B09:00&kind=ALL'
fixture="""
BEGIN;
INSERT INTO events VALUES ('transfer-event','Transfer',DATE '2031-01-01','about:blank');
INSERT INTO stops(event_id,place_id) VALUES ('transfer-event','prism'),('transfer-event','ff');
INSERT INTO slots VALUES ('transfer-event','prism','transfer-slot','LIVE',
    '2031-01-01 11:00+09','2031-01-01 13:00+09','about:blank');
COMMIT;
"""
cleanup="""
BEGIN;
DELETE FROM slots WHERE event_id='transfer-event';
DELETE FROM stops WHERE event_id='transfer-event';
DELETE FROM events WHERE event_id='transfer-event';
COMMIT;
"""

def xyz(lon,lat,z):
    return [int((lon+180)/360*2**z),int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*2**z)]

def facts(view):
    return [[p['id'],t['eventId'],t['id']] for p in view['pins'] for t in p['programs']]

def exercise():
    guard()
    nodes=containers()
    apps=sorted(n for n in nodes if n.startswith('node'))
    assert len(apps)==len(set(nodes[n]['addr'] for n in apps))==3
    names=dict(zip('ABW',apps))
    url={k:'http://'+nodes[v]['addr']+':8080' for k,v in names.items()}
    coords={}
    for row in sql("SELECT place_id,lon,lat FROM places WHERE place_id IN ('ff','prism')").splitlines():
        place,x,y=row.split('|')
        coords[place]=[xyz(float(x),float(y),z) for z in (15,16)]
    assert coords['ff'][0]==coords['prism'][0]
    assert [coords[k][1] for k in ['prism','ff']]==[[55872,25382],[55873,25382]]
    print(json.dumps(coords),flush=True)
    assert sql("SELECT count(*) FROM events WHERE event_id='transfer-event'")=='0'
    for order,expected in orders.items():
        sql(fixture)
        try:
            before=facts(get(url['A']+control)[0])
            gates=[threading.Event() for _ in range(4)]
            ready=threading.Barrier(4,timeout=6)
            def action(i):
                role=order[i]
                ready.wait()
                if not gates[i].wait(timeout=12): raise TimeoutError()
                if role=='W':
                    with opener.open(Request(url[role]+'/internal/move',method='POST'),timeout=3) as result:
                        data=json.load(result)
                else:
                    data=get(url[role]+'/internal/tile/'+str(55872+(role=='B')))[0]
                rows=facts(data['view'])
                record=dict(role=role,node=names[role],version=int(data['version']),rows=rows,count=len(rows))
                gates[i+1].set()
                return record
            with ThreadPoolExecutor(3) as pool:
                pending=[pool.submit(action,i) for i in range(3)]
                ready.wait()
                gates[0].set()
                observations=[p.result(timeout=14) for p in pending]
            after=facts(get(url['B']+control)[0])
            merged=[r for o in observations if o['role']!='W' for r in o['rows']]
            print(json.dumps(dict(order=order,before=before,after=after,observations=observations,
                                  merged=merged,expected=expected)),flush=True)
            assert before==[['prism','transfer-event','transfer-slot']]
            assert after==[['ff','transfer-event','transfer-slot']]
            assert merged==[[p,'transfer-event','transfer-slot'] for p in expected]
            commit=observations[order.index('W')]['version']
            assert all(o['version']==commit-int(i<order.index('W')) for i,o in enumerate(observations))
        finally:
            sql(cleanup)

if __name__=='__main__': exercise()
