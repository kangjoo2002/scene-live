"""Deterministic schedules on the OCI host. Each operation completes before opening the next gate."""
import threading
from concurrent.futures import ThreadPoolExecutor
from control import *
from contract import AT, BOX, orders, expected

def query(at=AT,box=BOX,kind='ALL'):
    return dict(screen=uuid.uuid4().hex,bbox=box,at=at,kind=kind)

def reference(q):
    return get(apps['node3']+'/api/v1/map?'+urlencode(q))[0]

def part(q,role,mode,version=None,node=None):
    name=node or dict(A='node1',B='node2',full='node3')[role]
    if mode=='V2':
        path='/internal/tile/'+('55872' if role=='A' else '55873')
    else:
        args=dict(q,mode=mode)
        if version is not None: args['version']=version
        path='/api/v3/'+role.lower()+'?'+urlencode(args)
    start=time.monotonic_ns()
    with opener.open(Request(apps[name]+path),timeout=3) as r: body=r.read()
    result=json.loads(body)
    if mode=='V2':
        result['pins']=result['view']['pins']
    else:
        assert all(q[k]==result[k] for k in q) and role.lower()==result['part']
    return dict(result,node=name,role=role,bytes=len(body),start=start,end=time.monotonic_ns())

def commit(action):
    value=publish(action)
    assert value['status']==200,value
    return value

def refs():
    return dict(row.split('|') for row in sql("SELECT tile,body FROM manifest JOIN head USING(version)").splitlines())

def run(mode,order,titles=False):
    q=query('2031-01-02T00:00:00+09:00' if titles else AT)
    reset=commit('prism')
    before=reference(q)
    previous=refs()
    results={}
    gates=[threading.Event() for _ in range(4)]
    ready=threading.Barrier(4,timeout=8)
    def perform(index):
        role=order[index]
        ready.wait()
        if not gates[index].wait(12): raise TimeoutError()
        if role=='W':
            results[role]=commit('titles' if titles else 'ff')
        else:
            first=results.get('A',results.get('B'))
            version=first['version'] if mode=='P' and first else None
            results[role]=part(q,role,mode,version)
        gates[index+1].set()
    with ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(perform,i) for i in range(3)]
        ready.wait()
        gates[0].set()
        for job in jobs: job.result(timeout=16)
    after=reference(q)
    current=refs()
    assert before!=after
    assert all(results[a]['end']<=results[b]['start'] for a,b in zip(order,order[1:]))
    assert [results[k]['node'] for k in 'ABW']==['node1','node2','node3']
    a,b=results['A'],results['B']
    raw=a['pins']+b['pins']
    if mode!='V2': raw.sort(key=lambda p:p['id'])
    recovery=None
    if mode!='V2':
        full=part(q,'full','R')
        assert sorted(a['tiles']+b['tiles'])==sorted(full['tiles'])
        assert full['pins']==after['pins']
        if a['version']!=b['version']:
            assert mode=='R'
            recovery=full
    pins=recovery['pins'] if recovery else raw
    audit={k:[previous[k],v] for k,v in current.items() if '/ALL/' in k and previous[k]!=v}
    assert len(audit)==2 and any(k.endswith('55872/25382') for k in audit) and any(k.endswith('55873/25382') for k in audit)
    c=next(k for k in current if k.endswith('/ALL/16/55871/25382') and k.startswith('2031-01-01T03'))
    assert current[c]==previous[c]
    if titles:
        assert len(raw)==2 and raw!=before['pins'] and raw!=after['pins']
        assert pins==after['pins']
    else:
        assert [p['id'] for p in pins]==expected(order,mode)
        if mode!='V2' or len(raw)==1:
            assert pins==(before if expected(order,mode)==['prism'] else after)['pins']
        assert all([(t['eventId'],t['id']) for t in pin['programs']]==[('transfer-event','transfer-slot')] for pin in pins)
    if mode=='P':
        assert a['version']==b['version']==(results['W']['version'] if order.startswith('W') else reset['version'])
    if mode=='R':
        assert bool(recovery)==(order[1]=='W')
    return dict(query=q,mode=mode,order=order,observations=results,before=before,after=after,
                raw=raw,pins=pins,recovery=recovery,changed=audit,c=[previous[c],current[c]])

if __name__=='__main__':
    try:
        for mode in ('V2','R','P'):
            for order in orders: print(json.dumps(run(mode,order)),flush=True)
    finally: commit('prism')
