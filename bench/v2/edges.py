import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from run import session, base, get, save

def edges(folder,watch):
    for path in ('/internal/move','/internal/cold','/internal/tile/55872','/actuator/metrics'):
        try:
            urlopen(Request(base+path,method='POST' if path.endswith(('cold','move')) else 'GET'),timeout=3)
            raise AssertionError(path)
        except HTTPError as error:
            assert error.code==404
    box='126.98,37.55,127,37.57'
    at='2026-12-12T20:00:00+09:00'
    initial=dict(bbox=box,at=at,kind='ALL')
    records=[]
    first=json.loads(get('/api/v2/map?'+urlencode(initial))[0])
    for change in [dict(),dict(kind='LIVE'),dict(at='2026-12-13T02:00:00+09:00'),
                   dict(at='2026-12-13T00:30:00+09:00'),dict(version='old'),dict(previous=None)]:
        watch.check()
        prev=dict(previous=box,previousAt=at,previousKind='ALL',version=first['version'])
        params={k:v for k,v in {**initial,**prev,**change}.items() if v}
        path='?'+urlencode({k:params[k] for k in initial})
        identity,_=get('/api/v1/map'+path,'identity')
        full,f=get('/api/v1/map'+path)
        tile,t=get('/api/v2/tiles'+path)
        delta,d=get('/api/v2/map?'+urlencode(params))
        patch=json.loads(delta)
        assert identity==full==tile
        if change: assert patch['base'] is None and patch['view']==json.loads(full)
        else: assert patch['base'] and patch['view']['pins']==[]
        records.append(dict(change=change,g=f['size'],t=t['size'],d=d['size'],full=not patch['base']))
    save(folder/'edges.json',records)

if __name__=='__main__':
    with session('edges') as args: edges(*args)
