"""Build redacted summaries from explicit run directories, preserving partial trials."""
import csv, gzip, json, sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

out=Path('results/summary/v2')
def read(path):
    return json.loads(path.read_text())

def lines(path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.startswith('{')]

def write(name,rows):
    if rows:
        with (out/(name+'.csv')).open('w') as f:
            writer=csv.DictWriter(f,lineterminator='\n',fieldnames=dict.fromkeys(k for r in rows for k in r))
            writer.writeheader()
            for row in rows:
                writer.writerow({k:round(v,5) if isinstance(v,float) else v for k,v in row.items()})

def p95(xs):
    a=sorted(xs)
    if not a: return None
    idx=(len(a)-1)*.95
    return a[int(idx)]+(a[min(int(idx)+1,len(a)-1)]-a[int(idx)])*(idx-int(idx))

def stats(rows,fields):
    return {key+suffix:fn([r[key] for r in rows]) for key in fields if rows[0][key] is not None for suffix,fn in [('Med',median),('Lo',min),('Hi',max)]}

def log(path):
    return {s[1]:s for s in (l.split() for l in path.read_text().splitlines())}

windows=[]
nodes=[]
groups=defaultdict(list)
def window(folder,path,host):
    data=read(path/'result.json')
    proxy=log(path/'nginx')
    http={}
    with gzip.open(path/'points.json.gz') as f:
        for line in f:
            r=json.loads(line)
            if r['type']=='Point' and r['metric']=='http_req_duration':
                entry=r['data']
                http[entry['tags']['trace']]=entry
    if not data['reason']:
        assert len(http)==data['attempts'] and http.keys()==proxy.keys()
        assert all(http[k]['tags']['status']==v[3]=='200' for k,v in proxy.items())
    case=data['case']
    samples=lines(path/'samples.jsonl')
    generator=lines(path/'log') if data['inside'] else [s['client'] for s in samples]
    slice_=[s for s in host if data['start']<=s['arrived']<=data['end'] and s['busy'] is not None]
    cpu={}
    for name in slice_[0]['nodes']:
        metrics=[s['nodes'][name] for s in slice_]
        cpu[name]=mean(m['cpu'] for m in metrics)
        nodes.append(dict(run=folder.name,window=path.name,node=name,cpu=cpu[name],
            memMiB=max(m['mem'] for m in metrics)/2**20,throttleMs=sum(m['throttleDelta'] for m in metrics)/1000,
            served=sum(s[4]==name for s in proxy.values()),active=max(m.get('active',0) for m in metrics),
            pending=max(m.get('pending',0) for m in metrics),gcMs=sum(s['gcDelta'].get(name) or 0 for s in slice_)*1000))
    def timing(i):
        return p95(float(r[i])*1000 for r in proxy.values() if r[i]!='-')
    count=len(http)
    row=dict(run=folder.name,window=path.name,case=case,rate=data['rate'],generator='oci' if data['inside'] else 'mac',
             phase=data['phase'],**{k:data[k] for k in ['ok','failed','dropped','reason','sent','received','p50','p95','p99']},
             joined=len(http.keys()&proxy.keys()),serverOnly=len(proxy.keys()-http.keys()),clientOnly=len(http.keys()-proxy.keys()),
             requestB=mean(int(v[8]) for v in proxy.values()),bodyWithFramingB=mean(int(v[9]) for v in proxy.values()),
             rxB=data['received']/count,txB=data['sent']/count,header95=timing(6),upstream95=timing(7),nginx95=timing(5),
             appCPU=mean(s['appCPU'] for s in slice_),dbCPU=cpu['db'],proxyCPU=cpu['proxy'],
             minAvailableMiB=min(s['availableKiB'] for s in slice_)/1024,
             generatorMaxCPU=max(s['cpu'] for s in generator),generatorMaxKiB=max(s['rss'] for s in generator),
             sshMaxCPU=max(s['ssh']['cpu'] for s in samples),sshMaxKiB=max(s['ssh']['rss'] for s in samples))
    if case in 'FGDT':
        views=read(folder/'before.json')['views']['B']
        sql=[]
        rows=[]
        for k,v in proxy.items():
            if case in 'FG':
                sql.append(1)
                rows.append(views[int(k.split('-')[-1])%20]['rows'])
            else:
                a,b,*_=v[11].split(',')
                sql.append(int(a))
                rows.append(int(b))
        row.update(sql=mean(sql),rows=mean(rows))
    windows.append(row)
    if row['phase']=='main' and not row['reason']:
        groups[(folder.name,case,row['rate'],row['generator'])].append(row)

def aggregate():
    result=[]
    for (name,case,rate,gen),rows in groups.items():
        if len(rows)!=3: continue
        fields=['p50','p95','appCPU','dbCPU','proxyCPU','rxB','txB','header95','upstream95']
        if case in 'FGDT': fields+=['sql','rows']
        result.append(dict(run=name,case=case,rate=rate,generator=gen,ok=sum(r['ok'] for r in rows),
                           dropped=sum(r['dropped'] for r in rows),**stats(rows,fields)))
    write('groups',result)
    write('windows',windows)
    write('nodes',nodes)

browser=[]
tile=[]
recovery=[]
plans=[]
costs=[]
views=[]
verification=[]
def viewport(folder):
    for name in ('checks','new'):
        if not (folder/(name+'.json')).exists(): continue
        rows=read(folder/(name+'.json'))
        pairs=read(folder/('pairs.json' if name=='checks' else 'fresh.json')) if (folder/'pairs.json').exists() else None
        if not pairs: continue
        for step,r in enumerate(rows):
            views.append(dict(run=folder.name,path=name,step=step,
                bbox=pairs['G'][step].split('bbox=')[1].split('&')[0].replace('%2C',','),
                pins=r['pins'],slots=r['rows'],fullB=r['F']['size'],gzipB=r['G']['size'],deltaB=r['D']['size'],
                deltaRows=r['D']['headers']['X-Stats'].split(',')[1],sha=r['G']['sha']))
    if (folder/'before.json').exists() and (folder/'after.json').exists():
        data=read(folder/'before.json')
        assert data==read(folder/'after.json')
        for v in data['views']['B']:
            verification.append(dict(run=folder.name,**v))

def web(folder):
    server=log(folder/'nginx')
    assert (folder/'verified.json').exists()
    if (folder/'recovery.json').exists():
        result=read(folder/'recovery.json')
        assert result['same']
        for action,req in zip(['late','latest','lostBase','fullRetry'],result['requests'],strict=True):
            r=server[req['trace']]
            recovery.append(dict(run=folder.name,action=action,node=r[4],status=r[3],requestB=r[8],bodyWithFramingB=r[9],
                                 sql=r[11].split(',')[0],rows=r[11].split(',')[1],delta=bool(req['base'])))
    for p in sorted(folder.glob('[FGDT][012r].json')):
        rows=read(p)
        reqs=[req for r in rows for req in r['requests']]
        linked=[server[q['trace']] for q in reqs if q['trace'] in server]
        shown=[r for r in rows if r.get('displayed')]
        if p.stem[1]!='r':
            assert len(linked)==len(reqs)==len(shown)==20
        browser.append(dict(run=folder.name,case=p.stem[0],trial=p.stem[1],attempts=len(reqs),
            server=len(linked),server499=sum(r[3]=='499' for r in linked),
            cancelled=sum(q.get('cancelled',False) for q in reqs),shown=len(shown),retry=len(reqs)-len(rows),
            sentAtProxy=sum(int(r[8]) for r in linked),bodyWithFramingB=sum(int(r[9]) for r in linked),
            firstB=rows[0].get('encoded'),encoded=sum(r['encoded'] for r in shown),
            decoded=sum(r['decoded'] for r in shown),transfer=sum(r['transfer'] for r in shown),
            **{k+stat:f([r[k] for r in shown]) for k in ('paintMs','renderMs') for stat,f in [('50',median),('95',p95)]}))

def visit(node):
    yield node
    for child in node.get('Plans',[]): yield from visit(child)

def diagnostics(folder):
    for case in 'GD':
        plan=read(folder/(case+'-plan.json'))
        root=plan['Plan']
        items=list(visit(root))
        index=next((x for x in items if x.get('Index Name')=='places_location'),{})
        plans.append(dict(run=folder.name,case=case,rows=root['Actual Rows'],ms=plan['Execution Time'],
            hits=root['Shared Hit Blocks'],reads=root['Shared Read Blocks'],
            candidates=index.get('Actual Rows'),excluded=sum(x.get('Rows Removed by Filter',0) for x in items if x.get('Relation Name')=='places'),
            stops='/'.join(x['Node Type'] for x in items if x.get('Relation Name')=='stops')))
    for trial in range(4):
        for case in 'GDT':
            rows=[r for r in lines(folder/'cost.jsonl') if r['trial']==trial and r['case']==case]
            costs.append(dict(run=folder.name,trial=trial,case=case,queryMapMs=median(r['queryAndMapNs'] for r in rows)/1e6,
                              serializeMs=median(r['serializeNs'] for r in rows)/1e6,bytes=sum(r['bytes'] for r in rows)))
    for phase in ['uncached','cold','warm','repeat','unseen']:
        path=folder/(phase+'.json')
        if not path.exists(): continue
        for step,r in enumerate(read(path)):
            count,rows,ns,hits,missing,retained,keys=map(int,r['T']['headers']['X-Stats'].split(','))
            tile.append(dict(run=folder.name,phase=phase,step=step,gRows=r['rows'],tRows=rows,sql=count,
                jdbcMapMs=ns/1e6,hits=hits,misses=missing,storedRows=retained,keys=keys,gMs=r['G']['ms'],tMs=r['T']['ms'],
                bodyB=r['G']['size']))
    for phase,size in read(folder/'sizes.json').items():
        cache.append(dict(run=folder.name,phase=phase,payloadJsonB=size))

cache=[]

def report(folders):
    out.mkdir(exist_ok=True)
    manifest={}
    for folder in folders:
        state=read(folder/'state.json')
        manifest[folder.name]=dict(**read(folder/'source.json'),jar=state['jar'],images=state['images'])
        viewport(folder)
        for key in ('edges','chain','static','seed','corner'):
            if (folder/(key+'.json')).exists():
                data=read(folder/(key+'.json'))
                if key=='static': data=[dict(size=v['size'],sha=v['sha']) for v in data]
                manifest[folder.name][key]=data
        if (folder/'orders.jsonl').exists():
            (out/'orders.json').write_text(json.dumps(lines(folder/'orders.jsonl'),indent=2)+'\n')
        if (folder/'cost.jsonl').exists(): diagnostics(folder)
        if (folder/'browser.log').exists(): web(folder)
        host=lines(folder/'host.jsonl')
        manifest[folder.name]['alarms']=sum(bool(h['alarms']) for h in host)
        manifest[folder.name]['minAvailableMiB']=min(h['availableKiB'] for h in host)/1024
        for r in sorted(folder.glob('*/result.json'),key=lambda p:read(p)['start']):
            window(folder,r.parent,host)
    (out/'runs.json').write_text(json.dumps(manifest,indent=2)+'\n')
    for name,rows in [('browser',browser),('recovery',recovery),('tiles',tile),('plans',plans),('cost',costs),('views',views),
                      ('cache',cache),('verified',verification)]: write(name,rows)
    aggregate()

if __name__=='__main__':
    report([Path('results/raw/v2')/x for x in sys.argv[1:]])
