import json, math, os, subprocess, time, uuid
from pathlib import Path
from statistics import median
from urllib.request import urlopen

ROOT = Path('results/raw/v1b')
SSH = ['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oUpdateHostKeys=no',
       '-oForwardAgent=no','-oConnectTimeout=6','-oServerAliveInterval=5','-oServerAliveCountMax=2',
       os.environ.get('SCENE_HOST','pdi')]

def remote(cmd, timeout=180):
    return subprocess.check_output(SSH+['cd scene-live-v1b && '+cmd],timeout=timeout,text=True)

def save(path, obj):
    path.write_text(json.dumps(obj,indent=2)+'\n')

def new_run(name):
    path = ROOT/(time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+name+'-'+uuid.uuid4().hex[:6])
    path.mkdir(parents=True)
    return path

def summarize(d, rate, seconds, elapsed, reason=''):
    m = {k:v['values'] for k,v in d.items()}
    count = lambda k:m.get(k,{}).get('count',0)
    ok, attempts, drops = count('successful'),count('http_reqs'),count('dropped_iterations')
    latency = m.get('http_req_duration',{})
    target = rate*seconds
    errors = [k for k,v in d.items() if any(not t['ok'] for t in v.get('thresholds',{}).values())]
    if not d: errors.append('missing-summary')
    if drops >= math.ceil(target*.01): errors.append('dropped_iterations')
    if attempts and (attempts-ok)/attempts >= .01: errors.append('http-error')
    if latency.get('p(95)',1000)>=1000: errors.append('latency')
    if ok < .99*target: errors.append('incomplete')
    if elapsed < seconds*.99: errors.append('short')
    if reason: errors.append(reason)
    return dict(reason=','.join(dict.fromkeys(errors)),elapsed=elapsed,attempts=attempts,ok=ok,
                failed=attempts-ok,timeouts=count('timeouts'),dropped=drops,
                dropPlan=drops/target,dropElapsed=drops/max(rate*elapsed,1),
                successRps=ok/elapsed,plannedWindowRps=ok/seconds,
                avg=latency.get('avg'),p50=latency.get('med'),p95=latency.get('p(95)'),
                p99=latency.get('p(99)'),received=count('data_received'))

def complete(rows):
    eligible = [r for r in rows if not r['reason'] and r['phase']=='main']
    return median(r['p95'] for r in eligible) if len(eligible)==3 else None

def gc_delta(prev, cur):
    return {k:v['gc']-prev[k]['gc'] if k in prev and prev[k]['boot']==v['boot']
            else None for k,v in cur.items()}

def usage(pid):
    data = subprocess.check_output(['ps','-o','%cpu=,rss=','-p',str(pid)],text=True)
    cpu,rss = map(float,data.split())
    return dict(cpu=cpu,rss=rss)

def local_sample():
    stats = subprocess.check_output(['docker','stats','--no-stream','--format',
        '{{.Name}} {{.CPUPerc}} {{.MemPerc}}',*subprocess.check_output(
        ['docker','compose','-f','bench/compose.yaml','ps','-q'],text=True).split()],timeout=5,text=True)
    if len(stats.splitlines())!=3 or any(float(s.split()[2][:-1])>90 for s in stats.splitlines()):
        raise RuntimeError('local containers')
    with urlopen('http://127.0.0.1:18081/actuator/metrics/hikaricp.connections.pending',timeout=2) as r:
        if json.load(r)['measurements'][0]['value']>=12: raise RuntimeError('pool')
    vm = subprocess.check_output(['vm_stat'],text=True)
    pages = sum(int(x.split(':')[1].strip().strip('.')) for x in vm.splitlines()
                if x.startswith(('Pages free:', 'Pages inactive:', 'Pages speculative:')))
    if pages*int(vm.split('page size of ')[1].split()[0])<2**31: raise RuntimeError('memory')
    return stats

def window(folder,case,rate,seconds,pre,maximum,phase,monitor=None):
    name = f'{case}-{rate}-{phase}-{pre}-'+uuid.uuid4().hex[:8]
    path = folder/name
    path.mkdir()
    env = dict(os.environ,CASE=case,RATE=str(rate),PRE=str(pre),MAXVU=str(maximum),
               SECONDS_K6=str(seconds),K6_NO_USAGE_REPORT='true',
               TRACE=str((folder/'routes.json').resolve()),RECORD=str(path/'metrics.json'),
               OCI_RUN=name if monitor else '')
    info = dict(name=name,case=case,rate=rate,seconds=seconds,pre=pre,maximum=maximum,phase=phase)
    if monitor: monitor.check()
    start = time.time()
    error, last = '',None
    with (path/'k6.log').open('w') as log,(path/'samples.jsonl').open('w') as sink:
        proc = subprocess.Popen(['k6','run','-q','--out','json='+str(path/'points.json.gz'),
                                 'bench/load.js'],env=env,stdout=log,stderr=log)
        try:
            while proc.poll() is None:
                sample = monitor.check() if monitor else local_sample()
                if proc.poll() is not None: break
                u = usage(proc.pid)
                last = dict(time=time.time(),k6=u,monitor=sample)
                print(json.dumps(last),file=sink,flush=True)
                if u['cpu']>600 or u['rss']>1500000: raise RuntimeError('generator')
                try: proc.wait(timeout=.5)
                except subprocess.TimeoutExpired: pass
        except (Exception,KeyboardInterrupt) as exc:
            error = 'monitor:'+type(exc).__name__+':'+str(exc)[:140]
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=8)
    end = time.time()
    try: d = json.loads((path/'metrics.json').read_text())
    except (OSError,ValueError): d = {}
    m = d.get('http_reqs',{}).get('values',{})
    elapsed = m['count']/m['rate'] if m.get('rate') else end-start
    if proc.returncode: error += f' exit={proc.returncode}'
    result = dict(**info,start=start,end=end,wall=end-start,**summarize(d,rate,seconds,elapsed,error))
    save(path/'last.json',last)
    save(path/'result.json',result)
    print(name,round(elapsed,2),result['ok'],result['dropped'],result['p95'],result['reason'],flush=True)
    if result['reason']: raise RuntimeError('safety stop: '+name)
    return result

def setup(name):
    path = new_run(name)
    source = subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    views = json.loads(Path('results/summary/views.json').read_text())
    from urllib.parse import urlencode
    routes = {c:['map?'+urlencode(dict(bbox=','.join(map(str,v['box'])),
              at='2030-01-05T20:00:00+09:00',kind='ALL')) for v in views[c]] for c in 'BDG'}
    save(path/'routes.json',routes)
    save(path/'source.json',dict(commit=source,timezone='UTC',seed=731))
    print(path,flush=True)
    return path
