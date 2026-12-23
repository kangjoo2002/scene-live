import json, random, sys
from urllib.parse import parse_qsl, urlencode
from run import get, save, remote, session, window

def fresh():
    rng=random.Random(731)
    routes=[]
    for _ in range(20):
        x,y=rng.uniform(126.98,127),rng.uniform(37.548,37.552)
        box=','.join(f'{v:.7f}' for v in (x,y,x+.02,y+.02))
        routes.append('map?'+urlencode(dict(bbox=box,at='2030-01-05T20:00:00+09:00',kind='ALL')))
    return routes

def verify(folder,label):
    result=json.loads(remote('python3 host.py verify'))
    save(folder/(label+'.json'),result)
    return result

def validate(folder,watch,routes,label):
    pairs=dict(F=[],G=[],D=[],T=[])
    records=[]
    previous=None
    pins=[]
    for i,route in enumerate(routes):
        watch.check()
        current=dict(parse_qsl(route.split('?')[1]))
        path='/api/v1/'+route
        delta='/api/v2/'+route
        if previous:
            delta+='&'+urlencode(dict(previous=previous['bbox'],previousAt=previous['at'],
                                        previousKind=previous['kind'],version=patch['version']))
        pairs['F'].append(path)
        pairs['G'].append(path)
        pairs['D'].append(delta)
        pairs['T'].append(path.replace('v1/map','v2/tiles'))
        raw,f=get(path,'identity')
        full,g=get(path)
        body,d=get(delta)
        patch=json.loads(body)
        assert raw==full and patch['view']['at']==json.loads(full)['at']
        assert (patch['base'] is None)==(i==0)
        if previous:
            assert patch['base']=='|'.join([patch['version'],previous['bbox'],previous['at'],previous['kind']])
        w,s,e,n=map(float,current['bbox'].split(','))
        pins=[p for p in pins if w<=p['lon']<=e and s<=p['lat']<=n]+patch['view']['pins']
        pins.sort(key=lambda p:p['id'])
        assert pins and pins==json.loads(full)['pins']
        records.append(dict(F=f,G=g,D=d,rows=sum(len(p['programs']) for p in pins),pins=len(pins)))
        previous=current
    save(folder/(label+'.json'),records)
    return pairs,records

def run(folder,watch,nodes,hot):
    state=json.loads((folder/'state.json').read_text())
    assert len(state['images'])==nodes+2
    assert 'slots|100002|' in state['db']
    routes=json.loads((folder/'routes.json').read_text())
    routes['D']=fresh()
    save(folder/'routes.json',routes)
    remote('cat >routes.json',json.dumps(routes))
    before=verify(folder,'before')
    if hot==500:
        ref=json.loads(open('results/summary/views.json').read())['B']
        assert [r['sha256'] for r in ref]==[r['slots'] for r in before['views']['B']]
    pairs,records=validate(folder,watch,routes['B'],'checks')
    save(folder/'pairs.json',pairs)
    assert (max(r['F']['size'] for r in records)+2048)*50*106<1.5e9
    groups=[(10,'FGD'),(50,'GD')] if nodes==1 and hot==500 else [(10,'GD')]
    if hot!=500:
        for case in 'GD':
            window(folder,watch,case,10,15,'pilot')
        groups=[]
    for rate,cases in groups:
        for i in range(4):
            order=cases[max(0,i-1):]+cases[:max(0,i-1)]
            for case in order:
                window(folder,watch,case,rate,30 if i else 15,'main' if i else 'warm')
    again,_=validate(folder,watch,routes['B'],'post')
    assert pairs==again
    trial,_=validate(folder,watch,routes['D'],'new')
    save(folder/'fresh.json',trial)
    assert verify(folder,'after')==before

if __name__=='__main__':
    nodes,hot=map(int,sys.argv[1:])
    with session(f'api{nodes}x{hot}') as args: run(*args,nodes,hot)
