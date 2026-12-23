import contextlib, gzip, hashlib, json, os, subprocess, sys, time, uuid
from pathlib import Path
from urllib.request import urlopen, Request

sys.path.insert(0,'bench/v1b')
import measure, oci
from measure import SSH, save, usage, summarize

SSH.insert(-1,'-oCompression=no')
measure.ROOT=Path('results/raw/v4')
base='http://127.0.0.1:28084'
def remote(cmd, data=None):
    return subprocess.check_output(SSH+['cd scene-live-v4 && '+cmd],text=True,input=data,timeout=600)

@contextlib.contextmanager
def session(name):
    folder=measure.setup(name)
    with subprocess.Popen(SSH[:-1]+['-N','-oExitOnForwardFailure=yes','-L','127.0.0.1:28084:127.0.0.1:18084',SSH[-1]]) as tunnel:
        try:
            time.sleep(1)
            assert tunnel.poll() is None and urlopen(base+'/__scene',timeout=3).read()==b'scene-v4'
            with oci.Watch(folder,tunnel,'scene-live-v4') as watch:
                watch.check()
                state=json.loads(remote('python3 host.py state'))
                jar=hashlib.sha256(Path('build/libs/scene-live.jar').read_bytes()).hexdigest()
                hashes=remote('for i in $(docker ps -q --filter label=com.docker.compose.project=scene-v4 --filter label=com.docker.compose.service=app); do docker exec $i sha256sum /app/app.jar; done')
                assert [l.split()[0] for l in hashes.splitlines()]==[jar]*(len(state['images'])-2)
                save(folder/'state.json',dict(state,jar=jar))
                remote('cat >routes.json',(folder/'routes.json').read_text())
                oci.check.base=base+'/api/v1/'
                oci.check.verify()
                yield folder,watch
                watch.check()
        finally:
            tunnel.terminate()

def check_private():
    from urllib.error import HTTPError
    for path,method in [('/internal/publish','POST'),('/internal/tile/55872','GET'),('/actuator/health','GET')]:
        try: urlopen(Request(base+path,method=method),timeout=3)
        except HTTPError as e: assert e.code==404
        else: raise AssertionError(path)

def upload():
    for name in ('control.py','contract.py','orders.py'):
        remote('cat >'+name,Path('bench/v4',name).read_text())

def proxy(path):
    with urlopen(Request(base+path,headers={'Accept-Encoding':'gzip'}),timeout=3) as r:
        assert r.headers['Content-Encoding']=='gzip'
        return json.loads(gzip.decompress(r.read())),r.headers['X-Instance']

def control(action):
    return json.loads(remote('python3 control.py '+action))
