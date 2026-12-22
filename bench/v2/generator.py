"""Terminate the OCI generator on lost heartbeat or resource guard."""
import json, select, subprocess, sys, time
from pathlib import Path

with subprocess.Popen(['./k6','run','-q','--out','json='+sys.argv[1]+'/points.json.gz','load.js'],
                      stdin=subprocess.DEVNULL) as proc:
    try:
        while proc.poll() is None:
            if not select.select([sys.stdin],[],[],3)[0] or not sys.stdin.readline():
                raise RuntimeError('missing heartbeat')
            status=Path('/proc',str(proc.pid),'status')
            try:
                cpu,rss=map(float,subprocess.check_output(['ps','-o','%cpu=,rss=','-p',str(proc.pid)]).split())
            except (ValueError,subprocess.CalledProcessError):
                break
            print(json.dumps(dict(time=time.time(),cpu=cpu,rss=rss)),flush=True)
            if cpu>600 or rss>1500000: raise RuntimeError('generator')
        sys.exit(proc.wait(timeout=2))
    finally:
        if proc.poll() is None: proc.terminate()
