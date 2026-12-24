"""Run on the V4 host. Barrier precedes HTTP, never holds a pool connection."""
from control import *
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor

box='126.992,37.558,126.995,37.561'
query=urlencode(dict(bbox=box,at='2030-01-05T20:00:00+09:00',kind='ALL'))
truth=get(apps['node3']+'/api/v1/map?'+query)[0]
assert truth['pins']
def post(path):
    with opener.open(Request(apps['node1']+'/internal/'+path,method='POST'),timeout=3) as r:
        assert r.status==200

def cpu():
    return int(dict(l.split() for l in (nodes['db']['cgroup']/'cpu.stat').read_text().splitlines())['usage_usec'])

def batch(case,targets,forced=False):
    gate=Barrier(len(targets),timeout=2)
    def request(node):
        if forced: gate.wait()
        start=time.monotonic_ns()
        with opener.open(apps[node]+'/api/v2/tiles?'+query,timeout=3) as r:
            body=json.load(r)
            selects,rows,ns,hits,misses,_,_=map(int,r.headers['X-Stats'].split(','))
        end=time.monotonic_ns()
        assert body==truth and hits+misses==1
        return dict(node=node,start=start,end=end,ms=(end-start)/1e6,data=selects-1,rows=rows,
                    queryMs=ns/1e6,misses=misses,waitMs=float(r.headers.get('X-Wait-Ns',0))/1e6)
    start=cpu()
    with ThreadPoolExecutor(len(targets)) as pool: records=list(pool.map(request,targets))
    print(json.dumps(dict(case=case,trial=i,revision=revision,box=box,forced=forced,
        overlapMs=(min(x['end'] for x in records)-max(x['start'] for x in records))/1e6,
        dbUs=cpu()-start,pins=len(truth['pins']),records=records)),flush=True)

one=['node1']
for i in range(3):
    for case,n in [('cold',1),('forced2',2),('forced3',3),('forced4',4),('natural',4),('distributed',3)]:
        assert publish('zero')['status']==200
        revision=state()['revision']
        batch(case,sorted(apps) if case=='distributed' else one*n,case.startswith('forced') or case=='distributed')
    batch('warm',one*4,True)
    try:
        post('bypass?enabled=true')
        batch('bypass',one*4,True)
    finally: post('bypass?enabled=false')
    batch('restored',one*4,True)
