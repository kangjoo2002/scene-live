from run import *
import math,statistics as st
from urllib.parse import urlencode

def setup(d):
    paths=json.loads((d/'routes.json').read_text())
    check_private()
    truth=json.loads(remote('python3 host.py verify'))
    save(d/'truth.json',truth)
    items={}
    for k in 'BD':
        items[k]=[]
        for i,path in enumerate(paths[k]):
            path='/api/v1/'+path
            with urlopen(base+path,timeout=3) as r: body=r.read().decode()
            assert json.loads(body)==proxy(path)[0]
            items[k].append(dict(path=path,body=body,rows=truth['views'][k][i]['rows']))
    items['S']=[dict(path='/__payload',body='\0'*66071,rows=0)]
    save(d/'oracle.json',items)
    for name,file in [('load.js',Path('bench/v4/load.js')),('generator.py',Path('bench/v4/generator.py')),('oracle.json',d/'oracle.json')]:
        remote('cat >'+name,file.read_text())
    assert 'v1.4.2' in remote('./k6 version')
    return items

def window(d,w,data,kind,rate,sec,phase,inside=True):
    assert inside or rate<=50
    inputs=data['B' if kind=='F' else kind]
    assert inside or (max(len(x['body'].encode()) for x in inputs)+2048)*rate*sec<1.5e9
    vu=max(10,math.ceil(rate*.35))
    name=f'{kind}{rate}-{phase}-'+uuid.uuid4().hex[:7]
    p=d/name
    p.mkdir()
    env=dict(RUN=name,CASE=kind,RATE=str(rate),SEC=str(sec),VU=str(vu),K6_NO_USAGE_REPORT='true',
       INPUT='oracle.json' if inside else str((d/'oracle.json').resolve()),
       OUT=name+'.json' if inside else str(p/'metrics.json'),PORT='18084' if inside else '28084')
    cmd=SSH+['cd scene-live-v4 && '+' '.join(k+'='+v for k,v in env.items())+f' timeout {sec+10} python3 generator.py'] if inside else ['k6','run','-q','bench/v4/load.js']
    w.check()
    start=time.time()
    with (p/'samples').open('w') as sink,(p/'log').open('w') as log:
        child=subprocess.Popen(cmd,env=dict(os.environ,**env),stdin=subprocess.PIPE,stdout=log,stderr=log)
        try:
            while child.poll() is None:
                sample=w.check()
                if inside:
                    child.stdin.write(b'.\n')
                    child.stdin.flush()
                try: u=usage(child.pid)
                except subprocess.CalledProcessError:
                    child.wait(timeout=3)
                    break
                if u['rss']>1500000 or u['cpu']>600: raise RuntimeError('client')
                print(json.dumps(u),file=sink,flush=True)
                try: child.wait(timeout=.4)
                except subprocess.TimeoutExpired: pass
        finally:
            child.stdin.close()
            if child.poll() is None: child.terminate()
            child.wait(timeout=8)
    end=time.time()
    if inside: (p/'metrics.json').write_text(remote('cat '+name+'.json'))
    m=json.loads((p/'metrics.json').read_text())
    def v(k,key='count',default=0): return m.get(k,{}).get('values',{}).get(key,default)
    n=v('http_reqs')
    elapsed=n/v('http_reqs','rate') if n else end-start
    ok=v('successful')
    host=[json.loads(l) for l in (d/'host.jsonl').read_text().splitlines()]
    host=[s for s in host if start<=s['arrived']<=end and s['busy']!=None]
    stats=[json.loads(l) for l in (p/('log' if inside else 'samples')).read_text().splitlines() if l.startswith('{"cpu"')]
    reached=int(remote("grep -c '"+name+"-' bench/v4/log/timing.log || true"))
    throttled=stats[-1].get('throttle',0)-stats[0].get('throttle',0)
    saturated=inside and (st.median(x['cpu'] for x in stats)>85 or throttled>100000)
    reasons=[]
    for key,test in [('wrong',v('wrong')),('drops',v('dropped_iterations')>=rate*sec*.01),('failure',n and (n-ok)/n>=.01),
      ('latency',max(v('screen','p(95)'),v('http_req_duration','p(95)'))>=1000),('incomplete',ok<rate*sec*.99),
      ('generator',saturated),('exit',child.returncode)]:
        if test: reasons.append(key)
    r=dict(name=name,kind=kind,rate=rate,seconds=sec,phase=phase,inside=inside,elapsed=elapsed,plan=rate*sec,
        due=min(rate*sec,math.ceil(rate*elapsed)),started=v('started'),requests=n,ok=ok,failed=n-ok,wrong=v('wrong'),drops=v('dropped_iterations'),
        pending=v('started')-n,proxy=reached,successRate=ok/elapsed,httpRate=n/elapsed,requestPerScreen=n/max(ok,1),
        rx=v('data_received'),tx=v('data_sent'),bytes=v('data_received')/max(ok,1),selectEstimate=int(kind!='S'),
        rows=st.mean(inputs[i%len(inputs)]['rows'] for i in range(max(ok,1))),
        p50=v('screen','med'),p95=v('screen','p(95)'),p99=v('screen','p(99)'),http95=v('http_req_duration','p(95)'),
        vu=vu,activeMax=v('vus','max'),cpu=max(x['cpu'] for x in stats),rss=max(x['rss'] for x in stats),throttleUs=throttled,
        busy=st.mean(h['busy'] for h in host),stealTicks=host[-1]['steal']-host[0]['steal'],
        maxNode=max(x['cpu'] for h in host for k,x in h['nodes'].items() if k.startswith('node')),
        db=st.mean(h['nodes']['db']['cpu'] for h in host),nginx=st.mean(h['nodes']['proxy']['cpu'] for h in host),
        pendingPool=max(x.get('pending',0) for h in host for x in h['nodes'].values()),
        gcMs=sum(sum(v or 0 for v in h['gcDelta'].values()) for h in host)*1000,
        limitedMs=sum(x['throttleDelta'] for h in host for x in h['nodes'].values())/1000,
        start=start,reason=','.join(reasons))
    save(p/'result.json',r)
    print(name,ok,r['drops'],r['p95'],r['busy'],r['cpu'],r['reason'],flush=True)
    if v('wrong'): raise RuntimeError('oracle')
    return not reasons

def run(d,w):
    data=setup(d)
    for kind in 'BD': assert window(d,w,data,kind,1,3,'check')
    for rate in [10,50]:
        for kind in 'SB':
            for inside in [False,True] if rate==10 else [True,False]:
                assert window(d,w,data,kind,rate,6,'path',inside)
    for kind in 'FB': assert window(d,w,data,kind,10,15,'encoding')
    safe=[]
    for rate in [10,25,50,75,100,150,225,338,507,761]:
        if not window(d,w,data,'B',rate,8,'probe'):break
        safe.append(rate)
    def repeat(kind,rate):
        return window(d,w,data,kind,rate,15,'warm') and all(window(d,w,data,kind,rate,30,'main') for _ in range(3))
    assert repeat('B',10)
    best=10
    for rate in reversed(safe[1:]):
        if repeat('B',rate):
            best=rate
            break
    if window(d,w,data,'D',best,8,'popular'):
        for rate in [r for r in safe if r>best]:
            if not window(d,w,data,'D',rate,8,'popular'):break
    if best:
        window(d,w,data,'B',best,180,'hold')
    save(d/'after.json',json.loads(remote('python3 host.py verify')))

if __name__=='__main__':
    with session('perf') as args:run(*args)
