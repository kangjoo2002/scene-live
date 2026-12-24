import subprocess,os,sys,time,select,json
from pathlib import Path
proc=subprocess.Popen(['taskset','-c','3','./k6','run','-q','load.js'],stdin=subprocess.DEVNULL)
try:
    cg=Path('/sys/fs/cgroup')/Path('/proc',str(proc.pid),'cgroup').read_text().strip().split('::')[1][1:]
    while proc.poll() is None:
        if not select.select([sys.stdin],[],[],3)[0] or not sys.stdin.readline(): raise RuntimeError('lost monitor')
        raw=subprocess.run(['ps','-o','%cpu=,rss=','-p',str(proc.pid)],capture_output=True,text=True)
        if raw.returncode: break
        cpu,rss=map(float,raw.stdout.split())
        throttle=int(dict(l.split() for l in (cg/'cpu.stat').read_text().splitlines()).get('throttled_usec',0))
        print(json.dumps(dict(cpu=cpu,rss=rss,throttle=throttle)),flush=True)
        if rss>1500000: raise RuntimeError('memory')
    sys.exit(proc.wait(timeout=4))
finally:
    if proc.poll() is None: proc.terminate()
