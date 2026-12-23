"""Only exact instance 2. Recovery child survives SSH loss."""
from host import *
import os,signal,select
guard()
name='scene-v4-app-2'
def target():
    assert Path('bench/.scene-v4').is_file()
    image=command('docker','image','inspect','-f','{{.Id}}','scene-v4-app')
    fmt='{{.Id}} {{.Image}} {{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}} {{index .Config.Labels "com.docker.compose.container-number"}} {{.State.OOMKilled}} {{.RestartCount}}'
    ident,img,project,service,index,oom,restarts=command('docker','inspect','-f',fmt,name).split()
    assert (img,project,service,index,oom,restarts)==(image,'scene-v4','app','2','false','0')
    return ident

marker=Path('.planned')
def recover(ident):
    assert ident==target()
    if command('docker','inspect','-f','{{.State.Running}}',ident)=='false':
        command('docker','start',ident,timeout=20)

if sys.argv[1]=='rescue':
    deadline=time.monotonic()+14
    while marker.exists() and time.monotonic()<deadline: time.sleep(.2)
    if marker.exists(): recover(sys.argv[2])
elif sys.argv[1]=='dry':
    ident=target()
    assert subprocess.run(['timeout','0.2','sleep','4']).returncode==124
    recover(ident)
    print('timeout and idempotent recovery checked')
else:
    ident=target()
    initial=containers()
    assert 'node2' in initial
    assert get('http://'+initial['node2']['addr']+':8080/actuator/health')[0]['status']=='UP'
    marker.touch(exist_ok=False)
    subprocess.Popen(['python3','interrupt.py','rescue',ident],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    try:
        time.sleep(1.3)
        assert ident==target()
        print('stopping',time.time(),flush=True)
        command('docker','stop','--time','30',ident,timeout=35)
        assert command('docker','inspect','-f','{{.State.Status}}',ident)=='exited'
        print('down',time.time(),flush=True)
        select.select([sys.stdin],[],[],8)
    finally:
        recover(ident)
    print('started',time.time(),flush=True)
    for i in range(180):
        if command('docker','inspect','-f','{{.State.Health.Status}}',ident)=='healthy': break
        time.sleep(.4)
    else: raise RuntimeError('not ready')
    assert target()==ident and containers()['node2']['addr']==initial['node2']['addr']
    marker.unlink()
    print('ready',time.time(),flush=True)
