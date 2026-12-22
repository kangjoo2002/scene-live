"""Summarize a completed run. Pass results/raw/<timestamp> after browser and JVM probes."""
import csv
import json
import sys
from pathlib import Path
from statistics import mean, median

raw = Path('results/raw')
out = Path('results/summary')
series = Path(sys.argv[1])

def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def write_csv(name, rows):
    with (out/name).open('w') as f:
        writer = csv.DictWriter(f, rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def values(path):
    return [json.loads(line) for line in path.read_text().splitlines()]

def mib(s):
    for unit,scale in [('GiB',1024),('MiB',1),('KiB',1/1024),('B',1/1048576)]:
        if s.endswith(unit):
            return float(s[:-len(unit)])*scale
    raise ValueError(s)

def summarize_load():
    assert json.loads((series/'before.json').read_text())==json.loads((series/'after.json').read_text())
    report = json.loads((series/'before.json').read_text())
    (out/'views.json').write_text(json.dumps(report,indent=2)+'\n')
    runs = read_csv(series/'runs.csv')
    stats = values(series/'stats.jsonl')
    samples = values(series/'monitor.jsonl')
    finished = {'{case}-{rate}-{trial}'.format(**r) for r in runs}
    for record in series.glob('?-*-*.json'):
        if record.stem in finished: continue
        data = json.loads(record.read_text())
        if any(not threshold['ok'] for v in data.values()
               for threshold in v.get('thresholds',{}).values()):
            (out/('aborted-'+record.name)).write_text(json.dumps(data,indent=2)+'\n')
    resources = []
    for row in runs:
        name = '{case}-{rate}-{trial}'.format(**row)
        data = json.loads((series/(name+'.json')).read_text())
        row['k6SuccessRps'] = data['successful']['values']['rate']
        row['k6CompletedRps'] = data['http_reqs']['values']['rate']
        snapshots = [s for s in samples if s['run']==name]
        usage = dict(run=name,samples=len(snapshots))
        for service in ['app','db','proxy']:
            obs = [s for s in stats if s['Name'].startswith('scene-bench-'+service+'-')
                   and float(row['start']) < s['time'] < float(row['end'])]
            usage[service+'Samples'] = len(obs)
            usage[service+'CpuMean'] = mean(float(s['CPUPerc'][:-1]) for s in obs) if obs else None
            usage[service+'MiBMax'] = max((mib(s['MemUsage'].split()[0]) for s in obs),default=None)
        for key in ['cpu','rssKiB','hikaricp.connections.active.VALUE',
                    'hikaricp.connections.pending.VALUE','jvm.memory.used?tag=area:heap.VALUE']:
            usage[key+'Max'] = max((s[key] for s in snapshots),default=None)
        for key in ['jvm.gc.pause.COUNT','jvm.gc.pause.TOTAL_TIME']:
            usage[key+'Delta'] = snapshots[-1][key]-snapshots[0][key] if len(snapshots)>1 else None
        resources.append(usage)
    write_csv('runs.csv',runs)
    write_csv('resources.csv',resources)
    totals = []
    for rate in sorted(set(int(r['rate']) for r in runs)):
        for case in sorted(set(r['case'] for r in runs if r['trial']!='0')):
            group = [r for r in runs if int(r['rate'])==rate and r['case']==case and r['trial']!='0']
            if len(group)!=3: continue
            fields = ['k6SuccessRps','avg','p50','p95','p99','receivedPerRequest']
            rec = dict(case=case,rate=rate,seconds=group[0]['seconds'])
            for field in fields:
                rec[field] = round(median(float(r[field]) for r in group),3)
            rec['minP95'],rec['maxP95'] = [round(fn(float(r['p95']) for r in group),3) for fn in (min,max)]
            for field in ['attempts','ok','failed','timeouts','dropped']:
                rec[field] = sum(int(r[field]) for r in group)
            totals.append(rec)
    write_csv('medians.csv',totals)

def summarize_browser():
    rows = []
    for trial in range(1,4):
        first,*path = json.loads((raw/f'browser-{trial}.json').read_text())
        prev = None
        for i,r in enumerate(path):
            pins = {item[0] for item in r['ids']}
            slots = {(p,s) for p,*items in r['ids'] for s in items}
            row = dict(trial=trial,step=i,**{k:v for k,v in r.items() if k not in ('start','ids')})
            if prev:
                for key,now,old in [('pin',pins,prev[0]),('slot',slots,prev[1])]:
                    row[key+'Common'] = len(now & old)
                    row[key+'Union'] = len(now | old)
                    row[key+'Changed'] = len(now ^ old)
            else:
                for key in ['pin','slot']:
                    for suffix in ['Common','Union','Changed']:
                        row[key+suffix] = None
            rows.append(row)
            prev = pins,slots
    write_csv('browser.csv',rows)

def summarize_probe():
    costs = read_csv(raw/'cost.csv')
    rows = []
    for case in 'ACFW':
        for trial in '123':
            group = [r for r in costs if r['trial']==trial and r['case']==case]
            assert len(group)==30
            rows.append(dict(case=case,trial=trial,pins=group[0]['pins'],bytes=group[0]['bytes'],
                **{key+'MedianMs':median(int(r[key+'Ns']) for r in group)/1e6 for key in ['jdbc','map','json']}))
    write_csv('probe.csv',rows)

if __name__ == '__main__':
    summarize_load()
    summarize_browser()
    summarize_probe()
