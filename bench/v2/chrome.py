import json, os, subprocess, sys, time, uuid
from run import session, remote, get, save
from api import verify

def browser(folder,watch,cases):
    tag='web'+uuid.uuid4().hex[:7]
    before=verify(folder,'before')
    env=dict(os.environ,RUN_DIR=str(folder),PREFIX=tag,CASES=cases)
    with (folder/'browser.log').open('w') as log:
        proc=subprocess.Popen(['node','bench/v2/browser.cjs'],env=env,stdout=log,stderr=log)
        try:
            while proc.poll() is None:
                watch.check()
                time.sleep(.5)
            assert not proc.returncode
        finally:
            if proc.poll() is None: proc.terminate()
            proc.wait(timeout=10)
    (folder/'nginx').write_text(remote("grep ' "+tag+"-' bench/v2/log/timing.log"))
    assert before==verify(folder,'after')
    routes={}
    for case in cases:
        for trial in ('012r' if 'D' in cases else '012'):
            rows=json.loads((folder/(case+trial+'.json')).read_text())
            for row in rows[-1:] if trial=='r' else rows:
                watch.check()
                path=row['requests'][0]['url']
                query=path.split('?')[1].split('&previous=')[0]
                if query not in routes:
                    routes[query]=json.loads(get('/api/v1/map?'+query)[0])['pins']
                assert row['pins']==routes[query]
    paths=['map?'+q for q in routes]
    remote('cat >routes.json',json.dumps(dict(B=paths,D=[],G=[])))
    verify(folder,'extent')
    save(folder/'verified.json',paths)

if __name__=='__main__':
    cases=sys.argv[1]
    with session('chrome'+cases) as args:
        browser(*args,cases)
