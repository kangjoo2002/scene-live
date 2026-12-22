"""Run only inside the dedicated OCI working directory."""
import csv, hashlib, json, subprocess, sys, time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, ProxyHandler, Request
from concurrent.futures import ThreadPoolExecutor

assert (Path.cwd()/'bench/.scene-v1b').is_file()
project = 'scene-v1b'
db = project+'-db-1'
opener = build_opener(ProxyHandler({}))

def command(*args, **kw):
    return subprocess.check_output(args,timeout=kw.pop('timeout',8),text=True,**kw).strip()

def sql(statement, *options):
    return command('docker','exec','-i',db,'psql','-U','scene','-XqAt','-d','scene_bench',
                   '-v','ON_ERROR_STOP=1',*options,input=statement,timeout=480)

def containers():
    names = command('docker','ps','-q','--filter','label=com.docker.compose.project='+project).split()
    fields = '{{.Name}} {{.State.Pid}} {{.State.StartedAt}} {{.Image}} {{.RestartCount}} {{.State.OOMKilled}} {{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}'
    result = {}
    for line in command('docker','inspect','-f',fields,*names).splitlines():
        name,pid,boot,image,restarts,oom,addr = line.split()
        assert name.startswith('/scene-v1b-') and restarts=='0' and oom=='false'
        key = name.split('-')[-2]
        if key=='app': key='node'+name.split('-')[-1]
        cg = Path('/sys/fs/cgroup')/Path('/proc',pid,'cgroup').read_text().strip().split('::')[1][1:]
        result[key] = dict(boot=boot,image=image,cgroup=cg,addr=addr,
            cpu=(cg/'cpu.max').read_text().strip(),ram=int((cg/'memory.max').read_text()))
    assert {'db','proxy'}<=result.keys() and len(result) in (3,5)
    return result

def guard():
    mount = command('docker','inspect','-f','{{range .Mounts}}{{.Name}} {{.Destination}}{{end}}',db)
    assert mount=='scene-v1b_data /var/lib/postgresql/data'
    assert command('docker','volume','inspect','-f','{{index .Labels "com.docker.compose.project"}}','scene-v1b_data')==project
    assert sql('SELECT current_database(),current_user')=='scene_bench|scene'

def get(url):
    with opener.open(Request(url,headers={'Accept-Encoding':'identity'}),timeout=3) as response:
        assert not response.headers.get('Content-Encoding')
        data=response.read()
        return json.loads(data),len(data)

def sample(node,info):
    cg=info['cgroup']
    fields=dict(line.split() for line in (cg/'cpu.stat').read_text().splitlines())
    mem=int((cg/'memory.current').read_text())-int(dict(line.split() for line in (cg/'memory.stat').read_text().splitlines())['inactive_file'])
    d=dict(cpuUs=int(fields['usage_usec']),throttleUs=int(fields['throttled_usec']),mem=mem,boot=info['boot'])
    if int(dict(line.split() for line in (cg/'memory.events').read_text().splitlines())['oom_kill']): raise RuntimeError('OOM')
    if node.startswith('node'):
        for metric,key in [('hikaricp.connections.active','active'),('hikaricp.connections.pending','pending'),
                           ('jvm.memory.used?tag=area:heap','heap'),('jvm.gc.pause','gc'),('hikaricp.connections.max','pool')]:
            values = get('http://'+info['addr']+':8080/actuator/metrics/'+metric)[0]['measurements']
            d[key] = next(x['value'] for x in values if x['statistic']==('TOTAL_TIME' if key=='gc' else 'VALUE'))
    return d

def watch():
    nodes=containers()
    previous={}
    prevtime=time.time()
    prevcpu=None
    services=['family-trip-app-1','family-trip-web-1','minecraft-paper']
    with ThreadPoolExecutor(6) as executor:
        while True:
            states=command('docker','inspect','-f','{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} {{.State.StartedAt}}',*services).splitlines()
            if not previous: initial=states
            assert states==initial and states[0].startswith('running healthy') and states[1].startswith('running ') and states[2].startswith('exited ')
            mem=int(next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable')).split()[1])
            cpu=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
            now=time.time()
            data=dict(zip(nodes,executor.map(sample,nodes,nodes.values())))
            alarms=[]
            if mem<2097152: alarms.append('host memory')
            for name,s in data.items():
                if s['mem']>nodes[name]['ram']*.90: alarms.append(name+' memory')
                if name.startswith('node') and s['pending']>=s['pool']: alarms.append(name+' pending')
                if previous:
                    s['cpu']=100*(s['cpuUs']-previous[name]['cpuUs'])/1e6/(now-prevtime)
                    s['throttleDelta']=s['throttleUs']-previous[name]['throttleUs']
            busy=100*(1-(cpu[3]-prevcpu[3])/(sum(cpu)-sum(prevcpu))) if prevcpu else None
            print(json.dumps(dict(time=now,availableKiB=mem,busy=busy,nodes=data,alarms=alarms,
                  appCPU=sum(s.get('cpu',0) for n,s in data.items() if n.startswith('node')))),flush=True)
            previous,prevtime,prevcpu=data,now,cpu
            time.sleep(max(.1,1-(time.time()-now)))

def digest(rows):
    return hashlib.sha256(json.dumps(sorted(rows)).encode()).hexdigest()

def verify(paths=None):
    nodes=containers()
    paths=paths or json.load(open('routes.json'))
    urls={'proxy':'http://127.0.0.1:18081'}
    urls.update({n:'http://'+v['addr']+':8080' for n,v in nodes.items() if n.startswith('node')})
    out={}
    # Raw coordinates and half-open times only. No PostGIS or product mapper.
    raw=sql("""SELECT place_id,lon,lat,event_id,slot_id FROM places JOIN slots USING(place_id)
        WHERE start_inclusive<='2030-01-05 20:00+09' AND end_exclusive>'2030-01-05 20:00+09'
        AND lon BETWEEN 126.8 AND 127.02 AND lat BETWEEN 37.48 AND 37.58;""")
    rows=[(p,float(x),float(y),e,s) for p,x,y,e,s in csv.reader(raw.splitlines(),delimiter='|')]
    for route in dict.fromkeys(paths['B']+paths['D']+paths['G']):
        params=parse_qs(urlsplit(route).query)
        assert params['kind']==['ALL'] and params['at']==['2030-01-05T20:00:00+09:00']
        w,s,e,n=map(float,params['bbox'][0].split(','))
        expected=sorted((p,event,slot) for p,x,y,event,slot in rows if w<=x<=e and s<=y<=n)
        places=sorted(set(t[0] for t in expected))
        sizes=set()
        for url in urls.values():
            body,size=get(url+'/api/v1/'+route)
            assert body['at']=='2030-01-05T11:00:00Z' and expected
            assert sorted(p['id'] for p in body['pins'])==places
            assert sorted((p['id'],t['eventId'],t['id']) for p in body['pins'] for t in p['programs'])==expected
            sizes.add(size)
        assert len(sizes)==1
        out[route]=dict(pins=len(places),rows=len(expected),bytes=size,places=digest(places),slots=digest(expected))
    return dict(nodes=list(urls),views={key:[out[p] for p in paths[key]] for key in paths})

if __name__=='__main__':
    cmd=sys.argv[1]
    guard()
    if cmd=='watch': watch()
    if cmd=='verify': print(json.dumps(verify()))
    if cmd=='seed':
        n,h=map(int,sys.argv[2:])
        assert n in (10000,100000,1000000) and h in (100,500,1500)
        # Reclaim dead child rows before parent FK checks on large re-loads.
        # Synthetic children only. An interrupted load must be rerun before use.
        sql("""
          BEGIN;
          DELETE FROM slots WHERE event_id LIKE 'sim-%';
          DELETE FROM stops WHERE event_id LIKE 'sim-%';
          COMMIT;
        """)
        sql('VACUUM (ANALYZE, TRUNCATE TRUE) stops')
        sql('VACUUM (ANALYZE, TRUNCATE TRUE) slots')
        print(sql(Path('bench/seed.sql').read_text(),'-v','slots='+str(n),'-v','hot='+str(h),'-v','seed=731'))
        for table in ('slots','places','events','stops'):
            sql('VACUUM (ANALYZE) '+table)
        time.sleep(3)
    if cmd=='state':
        print(json.dumps(dict(images={n:{k:s[k] for k in ('cpu','ram','image','boot')} for n,s in containers().items()},
          arch=command('docker','exec',db,'uname','-m'),
          versions=sql('SELECT version(),postgis_full_version(),ST_Intersects(ST_SetSRID(ST_Point(127,37.56),4326),ST_MakeEnvelope(126.98,37.55,127,37.57,4326))'),
          db=sql("SELECT relname,n_live_tup,n_dead_tup,pg_total_relation_size(relid) FROM pg_stat_user_tables WHERE relname IN ('slots','places','stops','events') ORDER BY 1"))))
