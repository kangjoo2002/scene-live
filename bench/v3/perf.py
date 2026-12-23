from run import *
import math, threading, collections
from urllib.parse import parse_qsl, urlencode

def references(folder):
    routes=json.loads((folder/'routes.json').read_text())['B']
    records=[dict(query=dict(parse_qsl(path.split('?')[1]))) for path in routes]
    for state in ['east','west']:
        receipt=control(state)
        assert receipt['status']==200
        independent=json.loads(remote('python3 host.py verify'))
        save(folder/(state+'.json'),independent)
        for i,route in enumerate(routes):
            data=proxy('/api/v1/'+route)[0]
            pins=data['pins']
            assert len(pins)==independent['views']['B'][i]['pins']
            records[i][state]=json.dumps(pins,separators=(',',':'),ensure_ascii=False)
    assert all(r['west']!=r['east'] for r in records)
    assert max(len(r['west'].encode())+4096 for r in records)*3*10*106<1.5e9
    save(folder/'oracle.json',records)

def writer(proc,start,seconds,rows,stop):
    for i in range(int((seconds-.7)/1.71)):
        if stop.wait(max(0,start+.52+i*1.71-time.monotonic())): break
        action='east' if i%2==0 else 'west'
        t=time.time()
        print(action,file=proc.stdin,flush=True)
        data=json.loads(proc.stdout.readline())
        data.update(sent=t,ack=time.time())
        rows.append(data)
        if data['status']!=200: stop.set(); break

def window(folder,watch,mode,rate,seconds,phase,editing):
    name=('write' if editing else 'read')+'-'+mode+'-'+phase+'-'+uuid.uuid4().hex[:6]
    path=folder/name
    path.mkdir()
    updates=[]
    stop=threading.Event()
    env=dict(os.environ,MODE=mode,RATE=str(rate),DURATION=str(seconds),RUN=name,K6_NO_USAGE_REPORT='true',
             TRACE=str((folder/'oracle.json').resolve()),RECORD=str(path/'metrics.json'))
    if editing:
        assert control('west')['status']==200
        agent=subprocess.Popen(SSH+['cd scene-live-v3 && python3 -u control.py writer'],stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE,text=True)
        thread=threading.Thread(target=writer,args=(agent,time.monotonic(),seconds,updates,stop))
        thread.start()
    watch.check()
    start=time.time()
    with (path/'log').open('w') as log,(path/'samples').open('w') as sink:
        p=subprocess.Popen(['k6','run','-q','--out','json='+str(path/'points.gz'),'bench/v3/load.js'],
                           env=env,stdout=log,stderr=log)
        try:
            while p.poll() is None:
                sample=watch.check()
                try: u=usage(p.pid)
                except subprocess.CalledProcessError:
                    p.wait(timeout=2)
                    break
                print(json.dumps(dict(time=time.time(),**sample,**u)),file=sink,flush=True)
                if u['cpu']>600 or u['rss']>1500000 or stop.is_set(): raise RuntimeError('generator or writer')
                try: p.wait(timeout=.5)
                except subprocess.TimeoutExpired: pass
        finally:
            if p.poll() is None: p.terminate()
            p.wait(timeout=6)
            stop.set()
            if editing:
                thread.join(timeout=5)
                agent.stdin.close()
                agent.wait(timeout=5)
                save(path/'updates.json',updates)
    end=time.time()
    lines=remote("grep ' "+name+"-' bench/v3/log/timing.log || true")
    (path/'nginx').write_text(lines)
    m=json.loads((path/'metrics.json').read_text())
    def count(k): return m.get(k,{}).get('values',{}).get('count',0)
    ok=count('successful')
    n=count('http_reqs')
    elapsed=ok/m['successful']['values']['rate'] if ok else 0
    peak=max(collections.Counter(int(float(l.split()[0])) for l in lines.splitlines()).values(),default=0)
    result=dict(name=name,mode=mode,editing=editing,rate=rate,phase=phase,start=start,end=end,elapsed=elapsed,
                started=count('started'),ok=ok,requests=n,dropped=count('dropped_iterations'),wrong=count('wrong'),
                sent=count('data_sent'),rx=count('data_received'),peak=peak,updates=len(updates))
    save(path/'result.json',result)
    print(name,ok,n,peak,len(updates),m.get('screen_ms',{}).get('values',{}).get('p(95)'),flush=True)
    assert p.returncode==0 and ok>=seconds*rate*.99 and ok==count('started') and peak<=50 and n==len(lines.splitlines())
    assert count('dropped_iterations')<math.ceil(seconds*rate*.01) and not count('wrong')
    assert not editing or len(updates)==int((seconds-.7)/1.71) and all(r['status']==200 for r in updates)

if __name__=='__main__':
    with session('load') as (folder,watch):
        check_private()
        references(folder)
        for mode in 'GRP': window(folder,watch,mode,1,3,'pilot',False)
        for editing in [False,True]:
            for i,order in enumerate(['GRP','GRP','RPG','PGR']):
                for mode in order:
                    window(folder,watch,mode,10,30 if i else 15,'main' if i else 'warm',editing)
        assert control('west')['status']==200
        assert json.loads(remote('python3 host.py verify'))==json.loads((folder/'west.json').read_text())
        save(folder/'end.json',control('state'))
