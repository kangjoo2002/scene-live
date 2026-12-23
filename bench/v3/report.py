"""Create public-safe summaries. Arguments identify only completed runs."""
import csv, gzip, json, sys, statistics as stats
from pathlib import Path
from collections import defaultdict

out=Path('results/summary/v3')
out.mkdir(exist_ok=True)
def read(p): return json.loads(p.read_text())
def lines(p): return [json.loads(s) for s in p.read_text().splitlines()]
def write(name,rows):
    if not rows: return
    with (out/(name+'.csv')).open('w') as file:
        w=csv.DictWriter(file,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator='\n')
        w.writeheader()
        for r in rows:
            w.writerow({k:round(v,5) if isinstance(v,float) else v for k,v in r.items()})
def save(name,obj):
    (out/(name+'.json')).write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')

def pct(xs,q):
    a=sorted(xs)
    if not a: return None
    pos=(len(a)-1)*q
    return a[int(pos)]+(a[min(len(a)-1,int(pos)+1)]-a[int(pos)])*(pos-int(pos))

windows=[]
nodes=[]
publications=[]
groups=defaultdict(list)

def trial(path,host,oracle):
    r=read(path/'result.json')
    case=r['mode']
    n=r['ok']
    proxy={l[1]:l for l in (s.split() for s in (path/'nginx').read_text().splitlines())}
    http=set()
    screens=[]
    with gzip.open(path/'points.gz') as stream:
        for line in stream:
            item=json.loads(line)
            if item['type']!='Point': continue
            data=item['data']
            tags=data['tags']
            if item['metric']=='http_req_duration': http.add(tags['trace'])
            if item['metric']=='screen_ms':
                start=int(tags['start'])
                screens.append(dict(tags,startMs=start,endMs=start+data['value'],ms=data['value']))
    assert http==proxy.keys() and len(proxy)==r['requests'] and len(screens)==n
    discarded=queries=rows=retries=0
    for screen in screens:
        key=screen['screen']
        parts=['g'] if case=='G' else ['a','b']
        if screen['retry']=='true':
            retries+=1
            discarded+=sum(int(proxy[key+'-'+p][9]) for p in parts)
            parts.append('full')
        for part in parts:
            log=proxy[key+'-'+part]
            assert log[3]=='200' and log[10]=='gzip'
            if part in ('a','b'): assert log[4]=={'a':'node1','b':'node2'}[part]
            if part=='g':
                queries+=1
                rows+=oracle[screen['state']][int(key.split('-')[-1])%20]['rows']
            else:
                count,actual,version=map(int,log[11].split(','))
                queries+=count
                rows+=actual
                if len(parts)==2 or part=='full': assert version==int(screen['version'])
    edits=read(path/'updates.json') if r['editing'] else []
    stale=overlap=old=0
    for i,op in enumerate(edits):
        t=op['ack']*1000
        limit=edits[i+1]['sent']*1000 if i+1<len(edits) else r['end']*1000
        concurrent=[s for s in screens if s['startMs']<=t<=s['endMs']]
        subsequent=[s for s in screens if t+1<s['startMs']<limit-1]
        stale+=sum(s['state']!=op['action'] for s in subsequent)
        overlap+=len(concurrent)
        old+=sum(s['state']!=op['action'] for s in concurrent)
        first=min((s for s in subsequent if s['state']==op['action']),default=None,key=lambda s:s['endMs'])
        publications.append(dict(window=r['name'],mode=case,phase=r['phase'],id=op['version'],state=op['action'],
             submit=op['sent'],ack=op['ack'],controllerMs=1000*(op['ack']-op['sent']),serverMs=op['ms'],
             created=op['created'],reused=op['reused'],cleanupMs=op['cleanupNs']/1e6,
             concurrent=len(concurrent),oldAtAck=sum(s['state']!=op['action'] for s in concurrent),
             nextStartMs=first['startMs']-t if first else None,nextCompleteMs=first['endMs']-t if first else None))
    assert not stale
    samples=[s for s in host if r['start']<=s['arrived']<=r['end'] and s['busy'] is not None]
    cpu={}
    for key in samples[0]['nodes']:
        a=[s['nodes'][key] for s in samples]
        cpu[key]=stats.mean(v['cpu'] for v in a)
        nodes.append(dict(window=r['name'],node=key,served=sum(l[4]==key for l in proxy.values()),
            cpu=cpu[key],throttleMs=sum(v['throttleDelta'] for v in a)/1000,
            peakMiB=max(v['mem'] for v in a)/2**20,active=max(v.get('active',0) for v in a),
            pending=max(v.get('pending',0) for v in a),gcMs=sum(s['gcDelta'].get(key) or 0 for s in samples)*1000))
    client=lines(path/'samples')
    d=read(path/'metrics.json')['screen_ms']['values']
    row=dict(r,successRate=n/r['elapsed'],httpRate=len(http)/r['elapsed'],requestsPerScreen=len(http)/n,
             sentB=r['sent']/n,receivedB=r['rx']/n,selects=queries/n,dataRows=rows/n,
             p50=d['med'],p95=d['p(95)'],p99=d['p(99)'],retry=retries,discardedB=discarded,
             ackOverlap=overlap,oldAtAck=old,wrongAfterAck=stale,
             appCPU=sum(v for k,v in cpu.items() if k.startswith('node')),dbCPU=cpu['db'],proxyCPU=cpu['proxy'],
             k6MaxCPU=max(v['cpu'] for v in client),k6MaxKiB=max(v['rss'] for v in client))
    windows.append(row)
    if r['phase']=='main': groups[(case,r['editing'])].append(row)

def load(folder):
    host=lines(folder/'host.jsonl')
    oracle={s:read(folder/(s+'.json'))['views']['B'] for s in ('west','east')}
    for p in sorted(folder.glob('*/result.json'),key=lambda p:read(p)['start']): trial(p.parent,host,oracle)
    summary=[]
    for (mode,editing),rows in groups.items():
        if len(rows)!=3: continue
        data=dict(mode=mode,editing=editing)
        for k in ('ok','started','requests','wrong','dropped','updates','retry','discardedB','ackOverlap','oldAtAck','wrongAfterAck'):
            data[k]=sum(r[k] for r in rows)
        for k in ('p50','p95','p99','successRate','httpRate','requestsPerScreen','sentB','receivedB','selects','dataRows','appCPU','dbCPU','proxyCPU'):
            for name,f in [('Med',stats.median),('Min',min),('Max',max)]:
                data[k+name]=f(r[k] for r in rows)
        summary.append(data)
    write('groups',summary)
    write('windows',windows)
    write('nodes',nodes)
    write('publications',publications)

def consistency(folder):
    proof=[]
    for case in lines(folder/'orders.jsonl'):
        result=dict(screen=case['query']['screen'],mode=case['mode'],order=case['order'])
        for role,record in case['observations'].items():
            result[role]=dict(node=record['node'],version=record['version'],start=record['start'],end=record['end'])
            if role!='W':
                result[role].update(tiles=record.get('tiles'),programs=[
                    [p['id'],t['eventId'],t['id']] for p in record['pins'] for t in p['programs']])
        result.update(before=case['before'],after=case['after'],raw=[p['id'] for p in case['raw']],
               applied=[p['id'] for p in case['pins']],retry=int(bool(case['recovery'])),
               changed=case['changed'],reused=case['c'])
        proof.append(result)
    assert len(proof)==18
    save('orders',proof)
    races={k:v for row in lines(folder/'races.jsonl') for k,v in row.items()}
    assert len(races)==10
    save('races',races)

def browser(folder):
    logs={l[1]:l for l in (s.split() for s in (folder/'nginx').read_text().splitlines())}
    rows=[]
    for p in sorted(folder.glob('[GRP][012r].json')):
        data=read(p)
        frames=data['draws']
        times=[r['paintMs'] for r in data['rows'] if 'paintMs' in r]
        seen=[logs[c['trace']] for c in data['calls'] if c['trace'] in logs]
        if p.stem[-1]!='r': assert len(times)==len(frames)==20 and len(seen)==len(data['calls'])
        rows.append(dict(mode=p.stem[0],trial=p.stem[-1],moves=len(data['rows']),draws=len(frames),lastPins=len(frames[-1]['pins']),
                  attempted=len(data['calls']),proxy=len(seen),aborted=sum(c.get('error')=='AbortError' for c in data['calls']),
                  cancelledMoves=len(data['rows'])-len(frames),status499=sum(s[3]=='499' for s in seen),
                  requestB=sum(int(s[8]) for s in seen),bodyB=sum(int(s[9]) for s in seen),
                  paint50=pct(times,.5),paint95=pct(times,.95),render50=stats.median(r['renderMs'] for r in frames)))
    write('browser',rows)
    transitions=[]
    for p in sorted(folder.glob('move-*.json')):
        m=read(p)
        frame=next(f for f in m['draws'] if f['pins'][0]['id']=='ff')
        tick=m['commit']['ack']
        assert all(t['status']==200 or t['status']==410 for t in m['calls'])
        nextCall=next(c for c in m['calls'] if c['trace'][:-2]==m['calls'][-1]['trace'][:-2])
        transitions.append(dict(test=p.stem,ack=tick,firstState=m['firstState'],rendered=[f['pins'][0]['id'] for f in m['draws']],
            firstNewPaintMs=frame['paint']-tick,nextStartMs=nextCall['start']-tick,
            nextResponseMs=m['calls'][-1]['received']-tick,nextPaintMs=m['draws'][-1]['paint']-tick,
            calls=[dict(node=c['node'],start=c['start'],status=c['status'],version=c.get('version')) for c in m['calls']]))
    save('transitions',dict(moves=transitions,stale=read(folder/'stale.json')))
    for name in ('before','after'):
        (out/(name+'.png')).write_bytes((folder/(name+'.png')).read_bytes())

if __name__=='__main__':
    runs={}
    for arg in sys.argv[1:]:
        folder=Path('results/raw/v3')/arg
        source=read(folder/'source.json')
        state=read(folder/'state.json')
        host=lines(folder/'host.jsonl')
        assert not any(h['alarms'] for h in host)
        runs[arg]=dict(source,jar=state['jar'],images=state['images'],availableMinKiB=min(h['availableKiB'] for h in host))
        if (folder/'end.json').exists(): runs[arg]['end']=read(folder/'end.json')
        if (folder/'oracle.json').exists(): load(folder)
        if (folder/'orders.jsonl').exists(): consistency(folder)
        if (folder/'browser.log').exists(): browser(folder)
    save('runs',runs)
