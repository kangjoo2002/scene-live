import csv,json,math,shutil,statistics
from pathlib import Path
raw=Path('results/raw/v4')
out=Path('results/summary/v4')
def read(f):return json.loads(f.read_text())
def lines(f):return list(map(json.loads,f.read_text().splitlines()))
def table(name,rows):
    if not rows:return
    with (out/(name+'.csv')).open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        for row in rows:writer.writerow({k:round(v,4) if type(v)==float else v for k,v in row.items()})
def attempts(line):
    if not line:return []
    fields=[[x.strip() for x in text.split(',')] for text in line[4:7]]
    if len(set(map(len,fields)))!=1:raise ValueError('incomplete upstream')
    return list(zip(*fields))
def outcome(request,line):
    if request.get('cancelled'):return 'cancelled'
    if request.get('correct') is False:return 'wrong'
    if not request.get('correct'):return 'failed'
    if not line:return 'unmatched'
    return 'retry' if len(attempts(line))>1 else 'first'
def recovery(rows):
    fail=[i for i,x in enumerate(rows) if not x.get('correct')]
    if fail and len(rows)>fail[-1]+5:return rows[fail[-1]+1]['end']
def fault(d,events,attemptlog):
    e=read(d/'events.json')
    zero=e['down']
    rows=read(d/'requests.json')
    logs={r[1]:r for r in lines(d/'proxy.jsonl')}
    def add(mode,trace,result,start=None,end=None):
        line=logs.get(trace)
        seq=attempts(line)
        attemptlog.append(dict(run=d.name,mode=mode,trace=trace,start=start,end=end,result=result,
          proxy=line[3] if line else None,attempts=len(seq),sequence=' | '.join(' '.join(x) for x in seq)))
    for r in rows:
        add('G',r['trace'],outcome(r,logs.get(r['trace'])),r['start']-zero,r['end']-zero)
    times={}
    for r in rows:
        seq=attempts(logs.get(r['trace']))
        if r['start']>=e['started'] and r.get('correct') and seq:times.setdefault(seq[-1][0],r['end'])
    assert set(times)=={'node1','node2','node3'}
    data=attemptlog[-len(rows):]
    count=lambda k:sum(x['result']==k for x in data)
    recovered=recovery(rows)
    events.append(dict(run=d.name,stop=e['stopping']-zero,down=0,restart=e['started']-zero,ready=e['ready']-zero,
      node2=times['node2']-zero,rejoin=times['node2']-e['started'],distributed=max(times.values())-zero,
      recovery=recovered-zero if recovered else None,requests=len(rows),first=count('first'),retry=count('retry'),
      failed=count('failed'),wrong=count('wrong'),cancelled=count('cancelled'),missing=sum(not x['proxy'] for x in data),
      maxInterval=max(b['start']-a['start'] for a,b in zip(rows,rows[1:])),
      final20=[sum(x.get('node')==n for x in rows[-20:]) for n in ('node1','node2','node3')],
      upstream=sum(x['attempts'] for x in data),mapSql=e['sqlEnd']-e['sqlStart']))
    split=[]
    for mode in 'RP':
        if mode+'ff' not in e:continue
        p,move=e[mode+'prism'],e[mode+'ff']
        b=move['browser']
        assert b['ok'] and p['browser']['ok'] and p['ack']<move['ack']
        calls=b['calls']
        assert [c['status'] for c in calls]==[200,504,200]
        for c,label in zip(calls,['fragment','discard','full']):
            add(mode,c['trace'],label)
        split.append(dict(run=d.name,mode=mode,prism=p['ack']-zero,ff=move['ack']-zero,writer=move['node'],
             http=len(calls),upstream=sum(len(attempts(logs[c['trace']])) for c in calls),paintMs=b['paintAfterFailure']))
    return split

def percentile(values,p=.95):return sorted(values)[math.ceil(len(values)*p)-1]
def main():
    out.mkdir(parents=True,exist_ok=True)
    events=[];attemptlog=[];split=[];windows=[];cache=[];browser=[];env={};verify=[]
    health=[];cacheRequests=[];orders=[]
    for d in sorted(raw.iterdir()):
        if not (d/'state.json').exists():continue
        env[d.name]=dict(read(d/'state.json'),**read(d/'source.json'))
        host=lines(d/'host.jsonl')
        if host:
            health.append(dict(run=d.name,samples=len(host),availableMinKiB=min(h['availableKiB'] for h in host),
                maxGap=max([b['arrived']-a['arrived'] for a,b in zip(host,host[1:])] or [0]),
                peakMemPercent=max(100*x['mem']/env[d.name]['images'][k]['ram'] for h in host for k,x in h['nodes'].items()),
                maxPending=max(x.get('pending',0) for h in host for x in h['nodes'].values()),
                alarms=sum(bool(h['alarms']) for h in host)))
        if (d/'distribution.json').exists():
            env[d.name]['finalDistribution']=read(d/'distribution.json')
        if (d/'events.json').exists():split.extend(fault(d,events,attemptlog))
        if (d/'G2.json').exists():
            for m in 'GRP':
                for i in range(3):
                    r=read(d/f'{m}{i}.json')
                    ms=[x['paintMs'] for x in r['rows']]
                    browser.append(dict(run=d.name,mode=m,trial=i,n=len(ms),p50=statistics.median(ms),p95=percentile(ms)))
        if (d/'cache.jsonl').exists():
            for batch in lines(d/'cache.jsonl'):
                calls=batch.pop('records')
                assert all(len([x for x in calls if x['node']==n])<=4 for n in set(x['node'] for x in calls))
                assert batch['pins']==4 and all(x['rows']==27*x['data'] for x in calls)
                if batch['case'] in ('warm','restored'):assert all(x['misses']==0 for x in calls)
                if batch['case'] in ('bypass','distributed','cold'):assert all(x['data']==1 for x in calls)
                for x in calls:
                    cacheRequests.append(dict(run=d.name,case=batch['case'],trial=batch['trial'],**x))
                for node in sorted(set(x['node'] for x in calls)):
                    group=[x for x in calls if x['node']==node]
                    total=lambda k:sum(x[k] for x in group)
                    cache.append(dict(run=d.name,**batch,node=node,generation=len(group),fetch=total('data'),
                        misses=total('misses'),rows=total('rows'),queryMs=total('queryMs'),waitMs=total('waitMs'),
                        p95=percentile([x['ms'] for x in group])))
        for f in d.glob('*/result.json'):
            window=read(f)
            metrics=read(f.parent/'metrics.json')
            window['httpFailures']=metrics['http_req_failed']['values']['passes']
            window['incompleteScreens']=window['failed']-window['httpFailures']
            source=f.parent/('log' if window['inside'] else 'samples')
            usage=[json.loads(l)['cpu'] for l in source.read_text().splitlines() if l.startswith('{"cpu"')]
            windows.append(dict(run=d.name,**window,medianGenerator=statistics.median(usage)))
        if (d/'checked.json').exists():
            table('routes',read(d/'routesChecked.json'))
            verify.extend(read(d/'checked.json'))
        if (d/'end.json').exists():
            orders.extend([dict(run=d.name,mode=x['mode'],order=x['order'],raw=[p['id'] for p in x['raw']],shown=[p['id'] for p in x['pins']]) for x in lines(d/'orders.jsonl')])
            verify.extend([[d.name,next(iter(x)),1] for x in lines(d/'races.jsonl')])
    table('orders',orders);table('cache-requests',cacheRequests)
    table('health',health);table('checks',[dict(run=r,case=k,count=n) for r,k,n in verify])
    table('windows',sorted(windows,key=lambda r:r['start']))
    table('cache',cache);table('browser',browser);table('split',split)
    table('events',events);table('attempts',attemptlog)
    (out/'runs.json').write_text(json.dumps(env,indent=2)+'\n')
    ui=sorted(raw.glob('*-ui-*/defaulterror.png'))
    for label,path in [('before',ui[0]),('after',ui[-1]),('first',ui[-1].with_name('firsterror.png')),('changed',ui[-1].with_name('defaultchanged.png'))]:
        shutil.copyfile(path,out/(label+'.png'))
if __name__=='__main__':main()
