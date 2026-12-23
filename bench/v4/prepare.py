from run import *
s=Path('bench/v1b/host.py').read_text().replace('v1b','v4').replace('18081','18084')
s=s.replace('            data=dict(zip(nodes,executor.map(sample,nodes,nodes.values())))','''            if Path('.planned').exists():
                nodes.pop('node2',None)
            elif 'node2' not in nodes:
                nodes=containers()
            data=dict(zip(nodes,executor.map(sample,nodes,nodes.values())))
            if Path('.armed').exists(): Path('.heartbeat').touch()''').replace('if previous:',"if name in previous:").replace('busy=busy,nodes=data','busy=busy,steal=cpu[7],nodes=data')
remote('cat >host.py',s)
for name in ('control','contract','orders','races'):
    remote('cat >'+name+'.py',Path('bench/v3',name+'.py').read_text().replace('scene-v3','scene-v4'))
remote('cat >interrupt.py',Path('bench/v4/interrupt.py').read_text())
remote('docker exec scene-v4-db-1 psql -Xq -U scene scene_bench -c "CREATE EXTENSION IF NOT EXISTS pg_stat_statements"')
with session('prepare') as (folder,w):
    check_private()
    print(control('init'))
    assert control('state')['source']=='prism'
    print(remote('python3 interrupt.py dry'))
