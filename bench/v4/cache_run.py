from run import *
with session('cache') as (folder,watch):
    with (folder/'cache.jsonl').open('w') as out:
        p=subprocess.Popen(SSH+['cd scene-live-v4 && timeout 100 python3 -'],stdin=Path('bench/v4/cache.py').open(),stdout=out)
        try:
            while p.poll() is None:
                watch.check()
                time.sleep(.4)
            assert p.returncode==0
        finally:
            if p.poll() is None: p.terminate()
