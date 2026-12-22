import base64, csv, gzip, json, os, subprocess
from urllib.parse import urlsplit, parse_qs
from oci import tunnel, Watch, setup, verified, save, Path, remote, clock

def collect(folder):
    reference = list(csv.DictReader(open('results/summary/browser.csv')))
    records=[]
    for trial in range(1,4):
        data=json.loads((folder/f'browser-{trial}.json').read_text())[1:]
        previous={}
        for step,row in enumerate(data):
            def bbox(url):
                return list(map(float,parse_qs(urlsplit(url).query)['bbox'][0].split(',')))
            coords=bbox(row['url'])
            assert max(abs(x-y) for x,y in zip(coords,bbox(reference[len(records)]['url'])))<1e-8
            raw=base64.b64decode(row['bodyBase64'])
            pins={p['id']:p for p in json.loads(raw)['pins']}
            same=[p for k,p in pins.items() if previous.get(k)==p]
            encoded=[json.dumps(p,ensure_ascii=False,separators=(',',':')).encode() for p in same]
            assert all(b in raw for b in encoded)
            records.append(dict(trial=trial,step=step,box=coords,common=len(same),repeatBytes=sum(map(len,encoded)),
                                gzip6=len(gzip.compress(raw,6,mtime=0)),
                                **{k:v for k,v in row.items() if k not in ('response','ids','bodyBase64','url','start')}))
            previous=pins
    rapid=json.loads((folder/'rapid.json').read_text())
    assert rapid[-1]['ids']==data[-1]['ids']
    return dict(rows=records,rapid=dict(requests=len(rapid),cancelled=sum(r['cancelled'] for r in rapid),
                notDisplayed=sum(not r.get('displayed') for r in rapid),lastPins=rapid[-1]['pins'],lastMatched=True))

if __name__=='__main__':
    folder=setup('chrome')
    with tunnel() as link:
        save(folder/'config.json',dict(slots=10000,hot=500,nodes=1,clock=clock()))
        save(folder/'state.json',json.loads(remote('python3 host.py state')))
        pre=verified()
        save(folder/'before.json',pre)
        with Watch(folder,link) as watch:
            watch.check()
            p=subprocess.Popen(['node','bench/browser.cjs'],env=dict(os.environ,V1B_DIR=str(folder)))
            try:
                while p.poll() is None:
                    watch.check()
                    try: p.wait(timeout=.5)
                    except subprocess.TimeoutExpired: pass
                assert p.returncode==0
            finally:
                if p.poll() is None: p.terminate()
        post=verified()
        save(folder/'after.json',post)
        assert pre==post
        save(folder/'observations.json',collect(folder))
