from run import *
with session('ui') as (d,w):
    check_private()
    subprocess.run(['node','bench/v4/ui.cjs'],env=dict(os.environ,RUN_DIR=str(d)),check=True,timeout=70)
