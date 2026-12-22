"""Check Chrome coordinates separately in a quiet gap after load."""
from measure import ROOT, SSH, save
from pathlib import Path
from urllib.parse import urlsplit
import csv, json, shlex, subprocess, sys, time

folder=ROOT/sys.argv[1]
rows=list(csv.DictReader(open('results/summary/browser.csv')))[:20]
routes=['map?'+urlsplit(row['url']).query for row in rows]
script="""
import host, json, sys
host.guard()
size=host.sql("select count(*) from slots where event_id like 'sim-%';")
assert int(size)==int(sys.argv[1])
trace=json.load(sys.stdin)
print(json.dumps(host.verify(dict(B=trace,D=[],G=[]))['views']['B']))
"""
if '--wait' in sys.argv:
    for _ in range(1200):
        if len(list(folder.glob('B-10-main-*/result.json')))==3: break
        time.sleep(.25)
    else: raise TimeoutError('load did not finish')
data=json.loads(subprocess.check_output(SSH+['cd scene-live-v1b && python3 -c '+shlex.quote(script)+' '+str(int(sys.argv[2]))],
    input=json.dumps(routes),text=True,timeout=30))
save(folder/'extent.json',data)
print([r['pins'] for r in data])
