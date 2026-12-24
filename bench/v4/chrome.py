from run import *
from urllib.parse import parse_qs, urlsplit,urlencode

def run(folder,watch):
    with (folder/'browser.log').open('w') as log:
        p=subprocess.Popen(['node','bench/v4/browser.cjs'],env=dict(os.environ,RUN_DIR=str(folder)),stdout=log,stderr=log)
        try:
            while p.poll() is None:
                watch.check()
                time.sleep(.5)
            assert p.returncode==0
        finally:
            if p.poll() is None: p.terminate()
            p.wait(timeout=6)
    oracle={}
    traces=[]
    for mode in 'GRP':
        for trial in '012r':
            record=json.loads((folder/(mode+trial+'.json')).read_text())
            calls=record['calls']
            traces.extend(c['trace'] for c in calls)
            frames=record['draws']
            for i,frame in enumerate(frames[-1:] if trial=='r' else frames):
                q=parse_qs(urlsplit(calls[-1 if trial=='r' else record['rows'][i]['startIndex']]['path']).query)
                path='map?'+urlencode({k:q[k][0] for k in ('bbox','at','kind')})
                if path not in oracle: oracle[path]=proxy('/api/v1/'+path)[0]['pins']
                assert oracle[path]==frame['pins']
    watch.check()
    remote('cat >routes.json',json.dumps(dict(B=list(oracle),D=[],G=[])))
    save(folder/'extent.json',json.loads(remote('python3 host.py verify')))
    for path in folder.glob('move-*.json'):
        traces.extend(c['trace'] for c in json.loads(path.read_text())['calls'])
    (folder/'nginx').write_text(remote("grep -F -f - bench/v4/log/timing.log",'\n'.join(traces)))

if __name__=='__main__':
    with session('browser') as args: run(*args)
