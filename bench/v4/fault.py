from run import *
import threading,select
from urllib.error import HTTPError
from urllib.parse import urlencode
def dbcount():
    return int(remote("""docker exec scene-v4-db-1 psql -XAt -U scene scene_bench -c "SELECT coalesce(sum(calls),0) FROM pg_stat_statements WHERE query ILIKE 'SELECT p.place_id%ST_Intersects%' " """))

def process(cmd):
    return subprocess.Popen(cmd,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
def line(p,limit=4):
    if not select.select([p.stdout],[],[],limit)[0]: raise TimeoutError()
    value=p.stdout.readline().strip()
    assert value
    return value

def fault(folder,w,split):
    check_private()
    tag=folder.name
    path='/api/v1/'+json.loads((folder/'routes.json').read_text())['B'][5]
    verify=json.loads(remote('python3 host.py verify'))
    truth=proxy(path)[0]
    assert len(truth['pins'])==verify['views']['B'][5]['pins']
    save(folder/'truth.json',truth)
    writer=browser=ctrl=None
    done=threading.Event()
    abort=threading.Event()
    events={}
    records=[]
    def probe():
        errors=0
        while not done.is_set():
            start=time.monotonic()
            row=dict(start=start,trace=tag+'-'+str(len(records)))
            try:
                w.check()
                req=Request(base+path,headers={'X-Trace':row['trace'],'Accept-Encoding':'gzip'})
                with urlopen(req,timeout=3) as res:
                    row.update(node=res.headers['X-Instance'],status=res.status)
                    row['correct']=json.loads(gzip.decompress(res.read()))==truth
                    if not row['correct']: abort.set()
                    errors=0
            except Exception as e:
                row['error']=str(type(e).__name__)
                errors+=1
                if errors>=3 or isinstance(e,RuntimeError): abort.set()
            row['end']=time.monotonic()
            records.append(row)
            if abort.is_set(): return
            done.wait(max(.01,start+.25-time.monotonic()))
    def wait(n):
        if abort.wait(n): raise RuntimeError('guard')
        w.check()
    try:
        if split:
            writer=process(SSH+['cd scene-live-v4 && python3 -u control.py writer'])
            browser=process(['node','bench/v4/split.cjs'])
            assert line(browser,25)=='ready'
        events['sqlStart']=dbcount()
        worker=threading.Thread(target=probe,daemon=True)
        worker.start()
        wait(15)
        assert {r.get('node') for r in records}=={'node1','node2','node3'}
        ctrl=process(SSH+['cd scene-live-v4 && timeout 108 python3 -u interrupt.py stop'])
        for key in ('stopping','down'):
            assert line(ctrl,10).startswith(key)
            events[key]=time.monotonic()
        if split:
            for mode in 'RP':
                for action in ['prism','ff']:
                    wait(0)
                    print(action,file=writer.stdin,flush=True)
                    result=json.loads(line(writer))
                    assert result['status']==200
                    events[mode+action]=dict(result,ack=time.monotonic())
                    print(action,file=browser.stdin,flush=True)
                    data=json.loads(line(browser))
                    events[mode+action]['browser']=data
                    assert data['ok']
            browser.wait(timeout=5)
            assert browser.returncode==0
        else: wait(6)
        ctrl.stdin.close()
        for key in ('started','ready'):
            assert line(ctrl,72).startswith(key)
            events[key]=time.monotonic()
        ctrl.wait(timeout=5)
        wait(30)
        assert {r.get('node') for r in records[-20:]}=={'node1','node2','node3'}
    finally:
        done.set()
        if ctrl and ctrl.poll() is None:
            ctrl.stdin.close()
            ctrl.wait(timeout=100)
        for child in (writer,browser):
            if child and child.poll() is None:
                child.stdin.close()
                child.wait(timeout=10)
        if records: worker.join(timeout=4)
        save(folder/'requests.json',records)
        events['sqlEnd']=dbcount()
        save(folder/'events.json',events)
        traces=[r['trace'] for r in records]
        for e in events.values():
            if isinstance(e,dict) and 'browser' in e:
                traces.extend(c['trace'] for c in e['browser']['calls'])
        raw=remote('grep -F -f - bench/v4/log/timing.log || true','\n'.join(traces))
        mapping=remote('cat bench/v4/log/nodes.conf')
        for l in mapping.splitlines():
            addr,node=l.rstrip(';').split()
            raw=raw.replace(addr,node)
        (folder/'proxy.jsonl').write_text(raw)
    print('completed',len(records),events['sqlEnd']-events['sqlStart'],flush=True)

if __name__=='__main__':
    split=sys.argv[1]=='split'
    with session('split' if split else 'outage') as args: fault(*args,split)
