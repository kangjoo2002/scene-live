"""Verify one delta chain across upstreams, then drive the private on-host barriers."""
import json
from pathlib import Path
from run import session, remote, get, save
from api import verify, validate

def experiment(folder,watch):
    before=verify(folder,'before')
    routes=json.loads((folder/'routes.json').read_text())['B']
    pairs,_=validate(folder,watch,routes,'checks')
    reference=[json.loads(get(p)[0]) for p in pairs['G']]
    pins=[]
    chain=[]
    for index,path in enumerate(pairs['D']):
        watch.check()
        raw,meta=get(path,trace=folder.name+'-'+str(index))
        patch=json.loads(raw)
        bbox=routes[index].split('bbox=')[1].split('&')[0].replace('%2C',',')
        w,s,e,n=map(float,bbox.split(','))
        pins=[p for p in pins if w<=p['lon']<=e and s<=p['lat']<=n]+patch['view']['pins']
        pins.sort(key=lambda p:p['id'])
        assert dict(at=patch['view']['at'],pins=pins)==reference[index]
        chain.append(dict(node=meta['headers']['X-Instance'],index=index,pins=len(pins),
                          version=patch['version'],delta=patch['base'] is not None))
    save(folder/'chain.json',chain)
    assert len({r['node'] for r in chain})==3 and sum(r['delta'] for r in chain)==19
    assert verify(folder,'pre-move')==before
    data=remote('python3 -',Path('bench/v2/transfer.py').read_text())
    (folder/'orders.jsonl').write_text(data)
    watch.check()
    assert len(data.splitlines())==7
    assert verify(folder,'after')==before

if __name__=='__main__':
    with session('multi') as args: experiment(*args)
