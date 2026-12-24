"""Independent ordered reference for fixed V4 fixtures, plus low-rate V1 routes."""
from run import *
from urllib.parse import parse_qs,urlsplit
import datetime

def rows(at):
    stamp=datetime.datetime.fromisoformat(at).isoformat()
    sql=f"""SELECT json_build_array(p.place_id,label,address,lon,lat,also_listed_as,address_source,
      slot_id,t.event_id,title,kind,start_inclusive,end_exclusive,source_url)
      FROM slots t JOIN places p USING(place_id) JOIN events e USING(event_id)
      JOIN stops s USING(place_id,event_id)
      WHERE start_inclusive<='{stamp}' AND end_exclusive>'{stamp}'
      ORDER BY p.place_id,start_inclusive,slot_id"""
    return [json.loads(l) for l in remote('python3 -','from control import sql\nprint(sql('+repr(sql)+'))').splitlines()]

def utc(t):
    return datetime.datetime.fromisoformat(t).astimezone(datetime.timezone.utc).isoformat().replace('+00:00','Z')

def reference(data,at,bbox):
    w,s,e,n=map(float,bbox.split(','))
    pins={}
    for p,label,address,x,y,alias,source,slot,event,title,kind,a,b,url in data:
        if w<=x<=e and s<=y<=n:
            pin=pins.setdefault(p,dict(id=p,label=label,address=address,lon=x,lat=y,alias=alias,source=source,programs=[]))
            pin['programs'].append(dict(id=slot,eventId=event,title=title,kind=kind,start=utc(a),end=utc(b),source=url))
    return dict(at=utc(at),pins=list(pins.values()))

if __name__=='__main__':
    with session('oracle') as (folder,w):
        at='2030-01-05T20:00:00+09:00'
        data=rows(at)
        def expected(path):
            params=parse_qs(urlsplit(path).query)
            assert params['at']==[at] and params['kind']==['ALL']
            return reference(data,at,params['bbox'][0])
        checks=[]
        for f in sorted(folder.parent.glob('*/*json')):
            if f.name=='oracle.json':
                for kind,items in json.loads(f.read_text()).items():
                    if kind=='S': continue
                    for item in items: assert expected(item['path'])==json.loads(item['body'])
                    checks.append([f.parent.name,kind,len(items)])
            if f.name=='truth.json' and (f.parent/'requests.json').exists():
                assert expected(json.loads((f.parent/'routes.json').read_text())['B'][5])==json.loads(f.read_text())
                checks.append([f.parent.name,'B5',1])
        routes=oci.check.routes()
        routes['A']*=3
        routes['T']=[[126.992,37.558,126.995,37.561]]
        report=[]
        for case,boxes in routes.items():
            for box in boxes:
                path='/api/v1/'+oci.check.query(box)
                w.check()
                start=time.monotonic()
                obj,node=proxy(path)
                ms=1000*(time.monotonic()-start)
                assert obj==expected(path)
                report.append(dict(case=case,bbox=box,pins=len(obj['pins']),rows=sum(len(p['programs']) for p in obj['pins']),ms=ms))
        start=time.monotonic()
        guide=oci.check.get(oci.check.guide)[0]
        assert len(guide)==6
        report.append(dict(case='guide',bbox=None,pins=len(guide),rows=None,ms=1000*(time.monotonic()-start)))
        save(folder/'routesChecked.json',report)
        at='2031-01-01T12:00:00+09:00'
        for action in ['ff','prism']:
            assert control(action)['status']==200
            q='126.91,37.54,126.93,37.56'
            target=reference(rows(at),at,q)
            assert target==proxy('/api/v1/'+oci.check.query(q.split(','),at))[0]
            assert [(p['id'],t['id']) for p in target['pins'] for t in p['programs']]==[(action,'transfer-slot')]
            checks.append([folder.name,action,1])
        save(folder/'checked.json',checks)
