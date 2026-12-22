import contextlib, json, os, subprocess, sys, threading, time
from pathlib import Path
from urllib.request import urlopen
from measure import SSH,remote,save,setup,usage,window,gc_delta

sys.path.insert(0,'bench')
import check
base='http://127.0.0.1:28081'
check.base=base+'/api/v1/'

def marker():
    t=time.monotonic()
    with urlopen(base+'/__scene',timeout=2) as r:
        assert r.read()==b'scene-v1b' and r.headers['X-Scene']=='scene-v1b'
    return (time.monotonic()-t)*1000

@contextlib.contextmanager
def tunnel():
    p=subprocess.Popen(SSH[:-1]+['-N','-oExitOnForwardFailure=yes','-L','127.0.0.1:28081:127.0.0.1:18081',SSH[-1]])
    try:
        time.sleep(1)
        assert p.poll() is None
        marker()
        yield p
    finally:
        if p.poll() is None: p.terminate()
        p.wait()

class Watch:
    def __init__(self,folder,tunnel,workspace="scene-live-v1b"):
        self.folder,self.tunnel=folder,tunnel
        self.last=None
        self.failure=None
        self.proc=subprocess.Popen(SSH+[f'cd {workspace} && python3 -u host.py watch'],
                                   stdout=subprocess.PIPE,text=True)
        self.thread=threading.Thread(target=self.read,daemon=True)
        self.thread.start()

    def read(self):
        prev={}
        with (self.folder/'host.jsonl').open('w') as f:
            for line in self.proc.stdout:
                data=json.loads(line)
                data['arrived']=time.time()
                apps={n:v for n,v in data['nodes'].items() if n.startswith('node')}
                data['gcDelta']=gc_delta(prev,apps)
                prev=apps
                print(json.dumps(data),file=f,flush=True)
                if data['alarms']: self.failure=str(data['alarms'])
                self.last=data

    def check(self):
        if self.failure or not self.thread.is_alive() or not self.last or time.time()-self.last['arrived']>4:
            raise RuntimeError(self.failure or 'monitor interrupted')
        return dict(hostTime=self.last['time'],ssh=usage(self.tunnel.pid))

    def __enter__(self):
        for _ in range(40):
            if self.last: break
            time.sleep(.1)
        return self

    def __exit__(self,*args):
        self.proc.terminate()
        self.proc.wait()
        self.thread.join(timeout=2)

def verified():
    return json.loads(remote('python3 host.py verify'))

def clock():
    samples=[]
    # Exclude session setup and key exchange from the midpoint estimate.
    command="python3 -u -c 'import time,sys; [print(time.time()) for line in sys.stdin]'"
    with subprocess.Popen(SSH+[command],text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
        for _ in range(6):
            start=time.time()
            print('clock',file=p.stdin,flush=True)
            stamp=float(p.stdout.readline())
            end=time.time()
            samples.append(dict(offset=stamp-(start+end)/2,uncertainty=(end-start)/2))
        p.stdin.close()
    return min(samples,key=lambda s:s['uncertainty'])

def plans(folder):
    source=Path('src/main/java/live/scene/MapController.java').read_text()
    import re,textwrap
    select,where,_=re.findall('"""(.*?)"""',source,re.S)
    order=re.search('String ORDER = "([^"]+)"',source)[1]
    for name,index in [('A',0),('B',5)]:
        box=json.loads(Path('results/summary/views.json').read_text())['B'][index]['box']
        sql=textwrap.dedent(select+where).strip()+order
        sql=sql.replace(':at',"TIMESTAMPTZ '2030-01-05 20:00:00+09'").replace(':kind',"'ALL'")
        for var,value in zip('wsen',box): sql=sql.replace(':'+var,str(value))
        (folder/(name+'.sql')).write_text(sql)
        cmd='docker exec -i scene-v1b-db-1 psql -XqAt -U scene scene_bench -v ON_ERROR_STOP=1'
        plan=subprocess.check_output(SSH+[cmd],input=('EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) '+sql+';\n'),text=True)
        save(folder/(name+'.json'),json.loads(plan)[0])

def target(folder,slots,hot,nodes):
    state=json.loads(remote('python3 host.py state'))
    assert len(state['images'])==nodes+2
    assert state['arch']=='aarch64' and '17.12' in state['versions'] and '3.6.4' in state['versions']
    db_rows = {line.split('|')[0]:int(line.split('|')[1]) for line in state['db'].splitlines()}
    assert db_rows['slots']==slots+2 and db_rows['places']==slots//2+7
    for name,info in state['images'].items():
        if name.startswith('node'):
            assert int(info['cpu'].split()[0])*nodes==150000
            assert info['ram']*nodes==1536*1024**2
    save(folder/'state.json',state)
    pre=verified()
    save(folder/'before.json',pre)
    if hot==500:
        ref=json.loads(Path('results/summary/views.json').read_text())['B']
        assert [v['slots'] for v in pre['views']['B']]==[v['sha256'] for v in ref]
    return pre

def experiment(slots,hot,nodes,sequence,seed):
    folder=setup(f'oci-{slots}-{hot}-{nodes}')
    with tunnel() as link:
        check.verify()
        if seed:
            db=remote(f'python3 host.py seed {slots} {hot}',600)
            (folder/'db.txt').write_text(db)
            assert int(db.split('|')[2])==slots
        pre=target(folder,slots,hot,nodes)
        print('verified',pre['views']['B'][0],flush=True)
        plans(folder)
        config=dict(slots=slots,hot=hot,nodes=nodes,sequence=sequence,clock=clock(),rtt=[marker() for _ in range(8)])
        save(folder/'config.json',config)
        offset=int(remote('stat -c %s bench/v1b/log/timing.log'))
        try:
            with Watch(folder,link) as monitor:
                for stage in sequence.split(','):
                    case,rate,seconds,reps,prealloc=stage.split(':')
                    rate,seconds,reps,prealloc=map(int,[rate,seconds,reps,prealloc])
                    size=66071 if case=='S' else max(v['bytes'] for v in pre['views'][case])
                    if case=='S':
                        with urlopen(base+'/__payload',timeout=3) as response:
                            assert len(response.read())==size and not response.headers.get('Content-Encoding')
                    estimate=(size+600)*rate*(15+seconds*reps)
                    print('budget',estimate,flush=True)
                    if estimate>1500000000: raise RuntimeError('block byte budget')
                    for i in range(reps+1):
                        phase='warm' if i==0 else ('main' if reps==3 else 'probe')
                        window(folder,case,rate,seconds if i else 15,prealloc,max(prealloc,50),phase,monitor)
                        assert all(s['pool']*nodes==12 for n,s in monitor.last['nodes'].items() if n.startswith('node'))
                        monitor.check()
        finally:
            log=remote('tail -c +'+str(offset+1)+' bench/v1b/log/timing.log')
            (folder/'nginx.log').write_text(log)
            post=verified()
            save(folder/'after.json',post)
            assert post==pre
            for path in folder.glob('*/result.json'):
                row=json.loads(path.read_text())
                hits=[x.split() for x in log.splitlines() if x.split()[1]==row['name']]
                counts={n:sum(h[4]==n for h in hits) for n in pre['nodes'] if n!='proxy'}
                print(row['name'],counts,flush=True)
                if not row['reason']:
                    assert len(hits)==row['attempts']
                    if row['case']!='S': assert sum(counts.values())==row['attempts'] and all(counts.values())
    return folder

if __name__=='__main__':
    experiment(*map(int,sys.argv[1:4]),sys.argv[4],'--seed' in sys.argv)
