from run import *
from contract import regression

regression()
with session('consistency') as (folder,watch):
    check_private()
    upload()
    remote('cat >races.py',Path('bench/v3/races.py').read_text())
    for task in ('orders','races'):
        watch.check()
        with (folder/(task+'.jsonl')).open('w') as out:
            p=subprocess.run(SSH+['cd scene-live-v3 && python3 -u '+task+'.py'],timeout=240,stdout=out)
        p.check_returncode()
        lines=[json.loads(l) for l in (folder/(task+'.jsonl')).read_text().splitlines()]
        assert len(lines)==(18 if task=='orders' else 10)
        print(task,len(lines),flush=True)
    save(folder/'end.json',control('state'))
