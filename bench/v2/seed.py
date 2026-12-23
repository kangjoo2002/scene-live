"""Re-seed only the dedicated project, outside request windows."""
import json, sys, time
from run import session, remote, save

with session('seed'+sys.argv[1]+'x'+sys.argv[2]) as (folder,watch):
    slots,hot=map(int,sys.argv[1:])
    watch.check()
    stats=remote(f'python3 host.py seed {slots} {hot}')
    watch.check()
    state=json.loads(remote('python3 host.py state'))
    assert stats.strip().split('|')[2]==str(slots)
    save(folder/'seed.json',dict(counts=stats,tables=state['db']))
    print(stats)
