"""Validate portfolio claims against immutable release evidence from the repo root."""
import csv
import json
import re
import statistics
import subprocess
from pathlib import Path

tags = {2: 'v2-spatial', 3: 'v3-consistency', 4: 'v4-verified'}

def evidence(version, name):
    path = Path('results/summary', f'v{version}', name)
    data = subprocess.check_output(['git', 'show', f'{tags[version]}:{path}'])
    assert path.read_bytes() == data, path
    if name.endswith('.json'):
        return json.loads(data)
    return list(csv.DictReader(data.decode().splitlines()))

original = evidence(2, 'orders.json')[1:]
orders = evidence(3, 'orders.json')
assert len(original) == 6 and len(orders) == 18
for case in original:
    order = case['order']
    expected = [item[0] for item in case['merged']]
    by_mode = {r['mode']:r for r in orders if r['order'] == order}
    assert by_mode['V2']['applied'] == expected
    assert by_mode['R']['applied'] == (['prism'] if order.endswith('W') else ['ff'])
    assert by_mode['P']['applied'] == (['ff'] if order.startswith('W') else ['prism'])
    if order in ('AWB', 'BWA'):
        assert expected == (['prism','ff'] if order == 'AWB' else [])
        assert by_mode['R']['retry'] == 1

windows = evidence(3, 'windows.csv')
for mode, n, p95 in [('G',902,31),('R',903,50),('P',902,43)]:
    rows = [w for w in windows if w['mode']==mode and w['editing']=='True' and w['phase']=='main']
    assert len(rows)==3 and all(r['rate']=='10' for r in rows)
    assert statistics.median(float(r['p95']) for r in rows)==p95
    totals = {k:sum(int(r[k]) for r in rows) for k in ('ok','wrong','wrongAfterAck','retry','oldAtAck','ackOverlap')}
    assert totals['ok']==n and totals['wrong']==totals['wrongAfterAck']==0
    assert totals['retry']==(8 if mode=='R' else 0)
    if mode=='P':
        assert (totals['oldAtAck'],totals['ackOverlap'])==(15,20)

events = evidence(4, 'events.csv')
assert [(r['requests'],r['failed'],r['retry']) for r in events[:2]]==[('277','2','2'),('300','0','3')]
assert events[0]['recovery']=='7.019'
v4 = {r['name']:r for r in evidence(4, 'windows.csv')}
hold = v4['B75-hold-970f64b']
assert [float(hold[k]) for k in ('rate','seconds','ok','p95','wrong','failed','drops')]==[75,180,13501,21,0,0,0]
assert v4['B100-probe-ed127e9']['medianGenerator']=='87.5'
for doc in (Path('README.md'),Path('docs/portfolio/case.md'),Path('docs/portfolio/index.html')):
    for link in re.findall(r'\]\(([^)]+)\)|src="([^"]+)"',doc.read_text()):
        target = ''.join(link).split('#')[0]
        if target and '://' not in target:
            assert (doc.parent/target).exists(), target
print('Verified schedules, measurement windows, outage counts and local links.')

quality = Path("results/summary/quality")
for report in ("results.txt", "recheck.txt"):
    lines = (quality/report).read_text().splitlines()
    assert "10774|558|1531|63|6|63|8622" in lines
    assert "unique checks 512" in lines
points = json.loads((quality/"uiseong.geojson").read_text())["features"]
assert len(points)==6
assert sum(f["properties"]["행사 수"] for f in points)==18
assert sum(f["properties"]["행사 수"] for f in points if f["properties"]["의성군 경계"]=="경계 밖")==6
pairs = list(csv.DictReader(Path("results/summary/venues/evaluated.csv").read_text().splitlines()))
assert len(pairs)==24
for rule,fp,fn in [("coordinate",12,0),("similarity",4,2),("conservative",0,2)]:
    assert sum(p[rule]=="1" and p["same"]=="0" for p in pairs)==fp
    assert sum(p[rule]=="0" and p["same"]=="1" for p in pairs)==fn
print("Verified district counts and venue classification results.")
