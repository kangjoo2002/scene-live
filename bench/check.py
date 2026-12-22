"""Verify HTTP IDs against raw coordinates and active slot rows before/after k6."""
import csv, hashlib, json, random, subprocess, sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

base = 'http://127.0.0.1:18081/api/v1/'
guide = 'events/lcd85/guide'
def get(url):
    with urlopen(base + url, timeout=10) as r:
        body = r.read()
        assert not r.headers.get('Content-Encoding')
        return json.loads(body)['pins'], len(body)

def query(box, at='2030-01-05T20:00:00+09:00'):
    return 'map?' + urlencode(dict(bbox=','.join(map(str,box)), at=at, kind='ALL'))

def ids(pins):
    return {p['id']: {(s['eventId'], s['id']) for s in p['programs']} for p in pins}

def overlap(a,b):
    return len(a & b)/len(a | b) if a or b else None

def verify():
    assert set(ids(get(guide)[0])) == set('ktg garage prism ff freebird velr'.split())
    for t,slot in [('12T19:59:59','pop'),('12T20:00:00','show'),('13T00:30:00','show'),('13T02:00:00',None)]:
        pins,_ = get(query([126.98,37.55,127,37.57],'2026-12-'+t+'+09:00'))
        assert ids(pins) == ({'chukje':{('soar',slot)}} if slot else {})

def routes():
    def box(x,y):
        return [round(x,6),round(y,6),round(x+.02,6),round(y+.02,6)]
    path = [box(126.98+i*.002,37.55) for i in range(11)]
    far = [box(126.82+i*.04,37.49) for i in range(8)]
    random.Random(731).shuffle(far)
    wide = [126.95,37.52,127.03,37.60]
    boxes = dict(A=path[:1],B=path+path[-2:0:-1],C=far,D=[path[0]]*9+[far[0]],
                 E=[path[0],[126.97,37.54,127.01,37.58],wide],F=[box(126.72,37.41)],
                 G=path[:1],W=[wide])
    return boxes

def check(route_file=Path('results/raw/routes.json')):
    verify()
    sql = """SELECT place_id,lon,lat,event_id,slot_id FROM places JOIN slots USING(place_id)
      WHERE start_inclusive <= '2030-01-05 20:00+09' AND end_exclusive > '2030-01-05 20:00+09'"""
    raw = subprocess.check_output(['docker','compose','-f','bench/compose.yaml','exec','-T','db',
        'psql','-X','-U','scene','scene_bench','--csv','-t','-c',sql],text=True)
    rows = [(p,float(x),float(y),e,s) for p,x,y,e,s in csv.reader(raw.splitlines())]
    assert rows
    paths, report = {}, {}
    for name,boxes in routes().items():
        paths[name] = list(map(query,boxes))
        report[name] = []
        prev = None
        for box,url in zip(boxes,paths[name]):
            w,s,e,n = box
            expected = {}
            for pid,x,y,event,slot in rows:
                if w<=x<=e and s<=y<=n:
                    expected.setdefault(pid,set()).add((event,slot))
            pins,size = get(url)
            actual = ids(pins)
            assert actual == expected and len(pins)==len(expected),url
            assert bool(actual) == (name!='F'),url
            places = set(actual)
            programs = {(p,*item) for p,v in actual.items() for item in v}
            assert len(programs)==sum(len(p['programs']) for p in pins)
            entry = dict(box=box,pins=len(places),slots=len(programs),bytes=size,
                sha256=hashlib.sha256(json.dumps(sorted(programs)).encode()).hexdigest())
            if prev:
                entry.update(pinJ=overlap(places,prev[0]),slotJ=overlap(programs,prev[1]),
                    changed=len(places ^ prev[0]),common=len(places & prev[0]),union=len(places | prev[0]),
                    commonSlots=len(programs & prev[1]),unionSlots=len(programs | prev[1]))
            prev = places,programs
            report[name].append(entry)
    paths['H'] = [guide]
    report['H'] = [dict(pins=6,slots=0,bytes=get(guide)[1])]
    route_file.write_text(json.dumps(paths))
    return report

if __name__ == '__main__':
    if 'sample' in sys.argv:
        verify()
    else:
        data = check()
        print({k:(v[0]['pins'],v[0]['bytes']) for k,v in data.items()})
        Path('results/raw/'+sys.argv[1]+'.json').write_text(json.dumps(data,indent=2))
