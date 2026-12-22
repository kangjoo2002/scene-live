"""Produce new summaries from explicit V1B directories, never V1A common raw files."""
import csv, gzip, json, math, sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median, mean
from measure import ROOT, complete, save

OUT=Path('results/summary/v1b')

def read(path):
    return json.loads(path.read_text())

def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]

def quantile(values,q=.95):
    return sorted(values)[math.ceil(q*len(values))-1] if values else None

def emit(name,rows):
    if not rows: return
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with (OUT/name).open('w') as f:
        writer=csv.DictWriter(f,keys,lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({k:round(v,5) if isinstance(v,float) else v for k,v in row.items()})

def scans(node):
    yield node
    for child in node.get('Plans',[]):
        yield from scans(child)

def plan_row(folder,case):
    entry=read(folder/(case+'.json'))
    node=entry['Plan']
    row=dict(run=folder.name,case=case,ms=entry['Execution Time'],estimated=node['Plan Rows'],
             actual=node['Actual Rows'],hit=node['Shared Hit Blocks'],diskRead=node['Shared Read Blocks'])
    for t in scans(node):
        if t.get('Relation Name')=='stops' or t.get('Index Name')=='places_location':
            key='stops' if t.get('Relation Name')=='stops' else 'gist'
            row.update({key+'Plan':t['Node Type'],key+'Estimate':t['Plan Rows'],
                        key+'Rows':t['Actual Rows'],key+'Loops':t['Actual Loops']})
    return row

def timeline(path,window):
    series=defaultdict(lambda:defaultdict(list))
    with gzip.open(path/'points.json.gz','rt') as fp:
        for line in fp:
            point=json.loads(line)
            k=point['metric']
            if point['type']!='Point' or k not in ('vus','vus_max','dropped_iterations','timeouts','http_req_duration'): continue
            d=point['data']
            stamp=datetime.fromisoformat(d['time']).timestamp()
            series[int(stamp)][k].append(d['value'])
    return [dict(window=window,utcSecond=s,vus=max(m['vus'],default=None),
        allocated=max(m['vus_max'],default=None),dropped=sum(m['dropped_iterations']),timeouts=sum(m['timeouts']),
        responses=len(m['http_req_duration']),p95=quantile(m['http_req_duration'])) for s,m in sorted(series.items())]

def summarize(paths):
    OUT.mkdir(parents=True,exist_ok=True)
    windows,plans,node_rows,trace,groups,states,probes=[],[],[],[],[],{},[]
    gold=None
    for folder in paths:
        source=read(folder/'source.json')
        if '-chrome-' in folder.name:
            assert read(folder/'before.json')==read(folder/'after.json')
            obs=read(folder/'observations.json')
            emit('browser.csv',obs['rows'])
            save(OUT/'rapid.json',obs['rapid'])
            states[folder.name]=dict(**source,**read(folder/'config.json'))
            continue
        local='-mac-' in folder.name
        cfg=dict(slots=10000,hot=500,nodes=1) if local else read(folder/'config.json')
        state={} if local else read(folder/'state.json')
        if state: state['versions']=state['versions'].split(' URL_ENDPOINT')[0]
        before=read(folder/'before.json')
        checked=(folder/'after.json').exists() and before==read(folder/'after.json')
        states[folder.name]=dict(**source,**cfg,**state,checked=checked)
        if (folder/'db.txt').exists(): states[folder.name]['counts']=(folder/'db.txt').read_text().strip()
        if not local:
            views=before['views']
            if cfg['hot']==500:
                if gold is None: gold=views['B']
                assert gold==views['B']
            save(OUT/(folder.name+'-views.json'),views)
            if (folder/'extent.json').exists():
                save(OUT/(folder.name+'-extent.json'),read(folder/'extent.json'))
            for case in 'AB':
                plans.append(plan_row(folder,case))
                save(OUT/(folder.name+'-'+case+'.json'),read(folder/(case+'.json')))
            hosts=lines(folder/'host.jsonl')
            nginx=[x.split() for x in (folder/'nginx.log').read_text().splitlines()]
        grouped=defaultdict(list)
        for incomplete in folder.glob('*/k6.log'):
            if not (incomplete.parent/'result.json').exists():
                windows.append(dict(run=folder.name,name=incomplete.parent.name,reason='missing-result'))
        for result in sorted(folder.glob('*/result.json'),key=lambda p:read(p)['start']):
            r=read(result)
            if not checked: r['reason']+=' unverified'
            name=r['name']
            r.update(run=folder.name,slots=cfg['slots'],hot=cfg['hot'],nodes=cfg['nodes'],
                     utc=datetime.fromtimestamp(r['start'],timezone.utc).isoformat())
            windows.append(r)
            if local: continue
            if r['reason']:
                last=read(result.parent/'last.json')
                save(OUT/(name+'-stop.json'),dict(window=r,last=last,metrics=read(result.parent/'metrics.json')
                     if (result.parent/'metrics.json').exists() else None))
            trace.extend(timeline(result.parent,name))
            reqs=[x for x in nginx if x[1]==name]
            r['proxyCount']=len(reqs)
            r['proxyErrors']=sum(x[3]!='200' for x in reqs)
            r['proxy499']=sum(x[3]=='499' for x in reqs)
            if not r['reason']: assert len(reqs)==r['attempts']
            for col,index in [('proxy',5),('upstreamHeader',6),('upstream',7)]:
                r[col+'P95ms']=quantile([1000*float(x[index]) for x in reqs if x[index]!='-'])
            samples=lines(result.parent/'samples.jsonl')
            for component in ('k6','ssh'):
                obs=[s['k6'] if component=='k6' else s['monitor']['ssh'] for s in samples]
                r[component+'CpuMax']=max((s['cpu'] for s in obs),default=None)
                r[component+'RssKiB']=max((s['rss'] for s in obs),default=None)
            interval=[s for s in hosts if r['start']<=s['arrived']<=r['end']]
            if interval:
                r['appCpuMean']=mean(s['appCPU'] for s in interval)
                r['availableKiB']=min(s['availableKiB'] for s in interval)
                r['hostCpuMean']=mean(s['busy'] or 0 for s in interval)
                for key in interval[0]['nodes']:
                    data=[s['nodes'][key] for s in interval]
                    hits=[x for x in reqs if x[4]==key]
                    assert len(set(x['boot'] for x in data))==1
                    node_rows.append(dict(window=name,node=key,samples=len(data),
                        hits=len(hits),errors=sum(x[3]!='200' for x in hits),
                        cpuMean=mean(x.get('cpu',0) for x in data),memMax=max(x['mem'] for x in data),
                        throttleUs=sum(x.get('throttleDelta',0) for x in data),
                        pool=data[0].get('pool'),activeMax=max(x.get('active',0) for x in data),
                        pendingMax=max(x.get('pending',0) for x in data),
                        heapMax=max(x.get('heap',0) for x in data),
                        gcSeconds=sum(s['gcDelta'].get(key) or 0 for s in interval)))
            grouped[r['case'],r['rate'],r['pre'],r['seconds']].append(r)
        for (case,rate,pre,seconds),rows in grouped.items():
            if complete(rows) is None: continue
            rows=[r for r in rows if r['phase']=='main' and not r['reason']]
            view=views[case]
            group=dict(run=folder.name,slots=cfg['slots'],hot=cfg['hot'],nodes=cfg['nodes'],
                case=case,rate=rate,pre=pre,seconds=seconds,repeats=len(rows),
                pins=mean(v['pins'] for v in view),rows=mean(v['rows'] for v in view),
                body=mean(v['bytes'] for v in view),wire=sum(r['received'] for r in rows)/sum(r['attempts'] for r in rows))
            for k in ('ok','failed','timeouts','dropped'): group[k]=sum(r[k] for r in rows)
            for k in ('successRps','avg','p50','p95','p99','proxyP95ms','upstreamP95ms'):
                vals=[r[k] for r in rows]
                group.update({k:median(vals),k+'Low':min(vals),k+'High':max(vals)})
            groups.append(group)
        if (folder/'cost.csv').exists():
            data=list(csv.DictReader((folder/'cost.csv').read_text().splitlines()))
            for case in 'AB':
                for trial in '123':
                    obs=[x for x in data if x['trial']==trial and x['case']==case]
                    assert len(obs)==30
                    probes.append(dict(run=folder.name,case=case,trial=trial,
                        **{k+'Ms':median(int(x[k+'Ns']) for x in obs)/1e6 for k in ('jdbc','map','json')}))
    for file,rows in [('windows',windows),('groups',groups),('nodes',node_rows),
                      ('timeline',trace),('plans',plans),('probe',probes)]:
        emit(file+'.csv',rows)
    save(OUT/'runs.json',states)

if __name__=='__main__':
    summarize([ROOT/name for name in sys.argv[1:]])
