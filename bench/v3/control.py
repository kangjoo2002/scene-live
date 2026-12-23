"""Run on the experiment host only. No management port passes through Nginx."""
import json, time, uuid, sys
from urllib.parse import urlencode
from urllib.error import HTTPError
from host import sql, containers, guard, opener, Request, get

guard()
nodes=containers()
apps={n:'http://'+v['addr']+':8080' for n,v in nodes.items() if n.startswith('node')}
assert len(set(apps.values()))==3

def head():
    return int(sql("SELECT coalesce(version,0) FROM head"))

def publish(action,expected=None,op=None,node='node3',fail=False):
    args=dict(action=action,expected=head() if expected is None else expected,operationId=op or uuid.uuid4(),fail=str(fail).lower())
    start=time.monotonic_ns()
    try:
        with opener.open(Request(apps[node]+'/internal/publish?'+urlencode(args),method='POST'),timeout=3) as r:
            result=json.load(r)
            status=r.status
    except HTTPError as ex:
        result={}
        status=ex.code
    end=time.monotonic_ns()
    return dict(result,status=status,node=node,action=action,start=start,end=end,ms=(end-start)/1e6)

def state():
    return json.loads(sql("""SELECT json_build_object(
    'head',(SELECT version FROM head),'revision',(SELECT revision FROM spatial_generation),
    'source',(SELECT place_id FROM slots WHERE slot_id='transfer-slot'),
    'path',(SELECT place_id FROM slots WHERE slot_id='path-slot'),
    'success',(SELECT count(*) FROM operations),'versions',(SELECT count(*) FROM published),
    'refs',(SELECT count(*) FROM manifest),'bodies',(SELECT count(*) FROM tile_body),
    'bodyBytes',(SELECT sum(pg_column_size(content)) FROM tile_body),
    'oldOnlyBytes',(SELECT coalesce(sum(pg_column_size(content)),0) FROM tile_body
       WHERE id NOT IN (SELECT body FROM manifest JOIN head USING(version))),
    'relationBytes',(SELECT sum(pg_total_relation_size(relid)) FROM pg_stat_user_tables
        WHERE relname IN ('published','head','manifest','tile_body','operations')))"""))

if __name__=='__main__':
    action=sys.argv[1]
    if action=='state': print(json.dumps(state()))
    elif action=='writer':
        version=head()
        for i,line in enumerate(sys.stdin):
            result=publish(line.strip(),version)
            print(json.dumps(result),flush=True)
            assert result['status']==200
            version=result['version']
    else: print(json.dumps(publish(action)))
