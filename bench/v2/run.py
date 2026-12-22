import contextlib, gzip, hashlib, json, os, subprocess, sys, time, uuid
from pathlib import Path
from urllib.request import urlopen, Request

sys.path.insert(0,'bench/v1b')
import measure, oci
from measure import SSH, save, usage, summarize

SSH.insert(-1,'-oCompression=no')
measure.ROOT=Path('results/raw/v2')
base='http://127.0.0.1:28082'
def remote(cmd, data=None):
    return subprocess.check_output(SSH+['cd scene-live-v2 && '+cmd],text=True,input=data,timeout=600)

@contextlib.contextmanager
def session(name):
    folder=measure.setup(name)
    with subprocess.Popen(SSH[:-1]+['-N','-oExitOnForwardFailure=yes','-L','127.0.0.1:28082:127.0.0.1:18082',SSH[-1]]) as tunnel:
        try:
            time.sleep(1)
            assert tunnel.poll() is None and urlopen(base+'/__scene',timeout=3).read()==b'scene-v2'
            with oci.Watch(folder,tunnel,'scene-live-v2') as watch:
                watch.check()
                state=json.loads(remote('python3 host.py state'))
                jar=hashlib.sha256(Path('build/libs/scene-live.jar').read_bytes()).hexdigest()
                hashes=remote('for i in $(docker ps -q --filter label=com.docker.compose.project=scene-v2 --filter label=com.docker.compose.service=app); do docker exec $i sha256sum /app/app.jar; done')
                assert [l.split()[0] for l in hashes.splitlines()]==[jar]*(len(state['images'])-2)
                save(folder/'state.json',dict(state,jar=jar))
                remote('cat >routes.json',(folder/'routes.json').read_text())
                oci.check.base=base+'/api/v1/'
                oci.check.verify()
                yield folder,watch
                watch.check()
        finally:
            tunnel.terminate()

def window(folder,watch,case,rate,seconds,phase,inside=False):
    name=f'{case}{rate}-{phase}-'+('oci' if inside else 'mac')+'-'+uuid.uuid4().hex[:7]
    path=folder/name
    path.mkdir()
    root=name if inside else str(path.resolve())
    env=dict(RUN=name,CASE=case,RATE=str(rate),SECONDS_K6=str(seconds),PRE='20',MAXVU='50',
             PORT='18082' if inside else '28082',K6_NO_USAGE_REPORT='true',
             TRACE='pairs.json' if inside else str((folder/'pairs.json').resolve()),RECORD=root+'/metrics.json')
    cmd=['k6','run','-q','--out','json='+root+'/points.json.gz','bench/v2/load.js']
    if inside:
        cmd=SSH+['cd scene-live-v2 && mkdir '+name+' && '+' '.join(k+'='+v for k,v in env.items())+' python3 generator.py '+name]
    watch.check()
    start=time.time()
    with (path/'samples.jsonl').open('w') as sink,(path/'log').open('w') as log:
        proc=subprocess.Popen(cmd,env=dict(os.environ,**env),stdin=subprocess.PIPE,stdout=log,stderr=log)
        try:
            while proc.poll() is None:
                sample=watch.check()
                if inside:
                    proc.stdin.write(b'.\n')
                    proc.stdin.flush()
                try: u=usage(proc.pid)
                except subprocess.CalledProcessError:
                    proc.wait(timeout=1)
                    break
                print(json.dumps(dict(time=time.time(),client=u,**sample)),file=sink,flush=True)
                if u['cpu']>600 or u['rss']>1500000: raise RuntimeError('generator')
                try: proc.wait(timeout=.5)
                except subprocess.TimeoutExpired: pass
        finally:
            proc.stdin.close()
            if proc.poll() is None: proc.terminate()
            proc.wait(timeout=8)
    end=time.time()
    if inside:
        with (path/'points.json.gz').open('wb') as out:
            subprocess.run(SSH+['cat scene-live-v2/'+name+'/points.json.gz'],stdout=out,check=True)
        (path/'metrics.json').write_text(remote('cat '+name+'/metrics.json'))
    (path/'nginx').write_text(remote("grep ' "+name+"-' bench/v2/log/timing.log || true"))
    d=json.loads((path/'metrics.json').read_text())
    m=d['http_reqs']['values']
    result=dict(case=case,rate=rate,phase=phase,inside=inside,start=start,end=end,
                sent=d['data_sent']['values']['count'],**summarize(d,rate,seconds,m['count']/m['rate']))
    save(path/'result.json',result)
    print(name,result['ok'],result['dropped'],round(result['p95'],2),result['reason'],flush=True)
    if proc.returncode or result['reason']: raise RuntimeError(name)

def get(path,encoding='gzip',trace='check'):
    with urlopen(Request(base+path,headers={'Accept-Encoding':encoding,'X-Trace':trace}),timeout=3) as res:
        data=res.read()
        assert res.headers.get('Content-Encoding','identity')==encoding
        if path!='/__payload': assert 'Accept-Encoding' in res.headers.get('Vary','')
        raw=gzip.decompress(data) if encoding=='gzip' else data
        return raw,dict(headers=dict(res.headers),size=len(data),sha=hashlib.sha256(raw).hexdigest())

def static(folder,watch):
    route='/api/v1/'+json.loads((folder/'routes.json').read_text())['B'][5]
    remote("curl -fsS 'http://127.0.0.1:18082"+route+"' >bench/v2/log/fixed && chmod 644 bench/v2/log/fixed")
    raw,meta=get(route,'identity')
    records=[meta]
    for path,encoding,expected in [('/__payload','identity',bytes(66071)),('/__fixed','identity',raw),('/__fixed','gzip',raw)]:
        body,meta=get(path,encoding)
        assert body==expected
        records.append(meta)
    save(folder/'static.json',records)
    pairs=dict(S=['/__payload'],I=['/__fixed'],Z=['/__fixed'])
    save(folder/'pairs.json',pairs)
    for file,content in [('load.js',Path('bench/v2/load.js').read_text()),('generator.py',Path('bench/v2/generator.py').read_text()),('pairs.json',json.dumps(pairs))]:
        remote('cat >'+file,content)
    assert (len(raw)+1024)*50*120<1.5e9
    for inside in [False,True]: window(folder,watch,'S',10,15,'pilot',inside)
    for i in range(4):
        for inside in [False,True]:
            window(folder,watch,'S',50,30 if i else 15,'main' if i else 'warm',inside)
    for c in 'IZ': window(folder,watch,c,10,15,'pilot')

if __name__=='__main__':
    with session('static') as args: static(*args)
