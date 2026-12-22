"""Run from repository root. Stop on the first failed safety threshold."""
import threading, csv, json, os, subprocess, time
from pathlib import Path
from urllib.request import urlopen
from check import check

raw = Path('results/raw')
summary = Path('results/summary')
k6 = os.environ.get('K6','k6')
rates = [int(x) for x in os.getenv('RATES','10 50 100').split()]
cases = os.getenv('CASES','BACDEFGHW')
commit = subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
series = raw/time.strftime('%Y%m%d-%H%M%S')
series.mkdir(parents=True)
(series/'commit').write_text(commit)
before = check()
(series/'before.json').write_text(json.dumps(before))
(series/'routes.json').write_bytes((raw/'routes.json').read_bytes())

def metrics():
    values = {}
    for key in ['hikaricp.connections.pending','hikaricp.connections.active',
                'jvm.memory.used?tag=area:heap','jvm.gc.pause']:
        with urlopen('http://127.0.0.1:18081/actuator/metrics/'+key,timeout=3) as r:
            for item in json.load(r)['measurements']:
                values[key+'.'+item['statistic']] = item['value']
    return values

def run(case, rate, trial, seconds):
    name = f'{case}-{rate}-{trial}'
    print(name,flush=True)
    record = series/(name+'.json')
    env = dict(os.environ,CASE=case,RATE=str(rate),SECONDS_K6=str(seconds),
               RECORD=str(record),K6_NO_USAGE_REPORT='true')
    start = time.time()
    with (series/(name+'.log')).open('w') as log:
        p = subprocess.Popen([k6,'run','-q','bench/load.js'],env=env,stdout=log,stderr=log)
        try:
            while p.poll() is None:
                time.sleep(.8)
                if p.poll() is not None: break
                ps = subprocess.run(['ps','-o','%cpu=,rss=','-p',str(p.pid)],capture_output=True,text=True)
                if not ps.returncode:
                    cpu,rss = map(float,ps.stdout.split())
                    snapshot = dict(time=time.time(),run=name,cpu=cpu,rssKiB=rss,**metrics())
                    with (series/'monitor.jsonl').open('a') as out:
                        print(json.dumps(snapshot),file=out)
                    if overloaded.is_set() or rss>1500000 or cpu>600 or snapshot['hikaricp.connections.pending.VALUE']>=12:
                        raise RuntimeError('resource limit')
                try: p.wait(timeout=.2)
                except subprocess.TimeoutExpired: pass
        finally:
            if p.poll() is None:
                p.terminate()
                p.wait()
    end = time.time()
    if p.returncode: raise RuntimeError(name+' failed, inspect '+str(log.name))
    d = {k:v['values'] for k,v in json.loads(record.read_text()).items()}
    latency = d['http_req_duration']
    calls = d['http_reqs']['count']
    ok = d['successful']['count']
    row = dict(case=case,rate=rate,trial=trial,seconds=seconds,start=start,end=end,
        attempts=calls,ok=ok,completedRps=calls/seconds,successRps=ok/seconds,
        failed=calls-ok,errorRate=d['http_req_failed']['rate'],timeouts=d['timeouts']['count'],
        dropped=d.get('dropped_iterations',{}).get('count',0),
        avg=latency['avg'],p50=latency['med'],p95=latency['p(95)'],p99=latency['p(99)'],
        receivedPerRequest=d['data_received']['count']/calls)
    with (series/'runs.csv').open('a') as f:
        writer = csv.DictWriter(f,row.keys())
        if not f.tell(): writer.writeheader()
        writer.writerow(row)
    if ok < .99*rate*seconds: raise RuntimeError('insufficient successful arrivals')

print(series,flush=True)
stats = subprocess.Popen(['docker','stats','--format','{{json .}}',
    *subprocess.check_output(['docker','compose','-f','bench/compose.yaml','ps','-q'],text=True).split()],
    stdout=subprocess.PIPE,text=True)
overloaded = threading.Event()

def monitor():
    with (series/'stats.jsonl').open('w') as f:
        for line in stats.stdout:
            if '{' not in line: continue
            sample = json.loads(line[line.index('{'):line.rindex('}')+1])
            print(json.dumps(dict(time=time.time(),**sample)),file=f,flush=True)
            if float(sample['MemPerc'].strip('%')) > 90:
                overloaded.set()

thread = threading.Thread(target=monitor)
thread.start()
try:
    for rate in rates:
        run('B',rate,0,5)
        for trial in range(1,4):
            for case in cases:
                duration = 15 if case=='B' else (1 if case=='G' else 3)
                if rate>=10000: duration = min(10,duration)
                run(case,rate,trial,duration)
finally:
    stats.terminate()
    stats.wait()
    thread.join()
after = check()
(series/'after.json').write_text(json.dumps(after))
assert before==after
print('Verified',series)
