"""Prepare plan inputs locally. All DB and experimental controls stay on the server."""
import json, re, sys, time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from run import get, remote, save, session, window
from api import fresh, verify, validate

def internal(expression):
    code="""from host import *
guard()
nodes = containers()
addresses = [v['addr'] for n,v in nodes.items() if n.startswith('node')]
assert len(addresses)==1
app='http://'+addresses[0]+':8080/internal/'
"""+expression
    return remote('python3 -',code)

def clear():
    return int(internal("print(opener.open(Request(app+'cold',method='POST'),timeout=3).read().decode())"))

def plans(folder,pairs):
    for case,source in [('G','MapController'),('D','SpatialController')]:
        java=Path('src/main/java/live/scene/'+source+'.java').read_text()
        maps=Path('src/main/java/live/scene/MapController.java').read_text()
        sql=re.findall('"""(.*?)"""',maps,re.S)[0]+re.findall(r'db.sql\(PLACES \+ """(.*?)"""',java,re.S)[0]
        sql+=re.search('String ORDER = "([^"]+)"',maps)[1]
        args=parse_qs(urlsplit(pairs[case][5]).query)
        sql=sql.replace(':at',"TIMESTAMPTZ '2030-01-05 20:00+09'").replace(':kind',"'ALL'")
        for key,names in [('bbox','wsen'),('previous','xyuv')]:
            if key in args:
                for k,v in zip(names,args[key][0].split(',')): sql=sql.replace(':'+k,str(float(v)))
        (folder/(case+'.sql')).write_text(sql)
        plan=internal('print(sql('+repr('EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) '+sql)+'))')
        save(folder/(case+'-plan.json'),json.loads(plan)[0])
    costs=internal('pairs='+repr(pairs)+'''
for trial in range(4):
    for i in range(20):
        for mode in 'GDT':
            path='cost/'+mode+'?'+pairs[mode][i].split('?')[1]
            data=get(app+path)[0]
            print(json.dumps(dict(case=mode,trial=trial,step=i,**data)))
''')
    (folder/'cost.jsonl').write_text(costs)

def sequence(folder,watch,name,pairs):
    records=[]
    for i,(g,t) in enumerate(zip(pairs['G'],pairs['T'])):
        watch.check()
        if name=='uncached': clear()
        result={}
        bodies={}
        for c,path in ([('G',g),('T',t)] if i%2==0 else [('T',t),('G',g)]):
            start=time.monotonic()
            bodies[c],meta=get(path,trace=folder.name+'-'+name+c+str(i))
            result[c]=dict(meta,ms=(time.monotonic()-start)*1000)
        assert bodies['G']==bodies['T']
        result['rows']=sum(len(p['programs']) for p in json.loads(bodies['G'])['pins'])
        records.append(result)
    save(folder/(name+'.json'),records)

def compare(folder,watch,n):
    routes=json.loads((folder/'routes.json').read_text())
    routes['D']=fresh()
    remote('cat >routes.json',json.dumps(routes))
    before=verify(folder,'before')
    assert 'slots|'+str(n+2)+'|' in json.loads((folder/'state.json').read_text())['db']
    pairs,records=validate(folder,watch,routes['B'],'checks')
    save(folder/'pairs.json',pairs)
    plans(folder,pairs)
    clear()
    sequence(folder,watch,'uncached',pairs)
    clear()
    sequence(folder,watch,'cold',pairs)
    sequence(folder,watch,'warm',pairs)
    sizes={'corridor':clear()}
    if n==100000:
        sequence(folder,watch,'repeat',pairs)
        new,_=validate(folder,watch,routes['D'],'new')
        save(folder/'fresh.json',new)
        sequence(folder,watch,'unseen',new)
        sizes['extended']=clear()
        assert (max(r['F']['size'] for r in records)+2048)*10*106<1.5e9
        for i,order in enumerate(['GT','GT','TG','GT']):
            for case in order:
                window(folder,watch,case,10,30 if i else 15,'main' if i else 'warm')
    save(folder/'sizes.json',sizes)
    assert verify(folder,'after')==before

if __name__=='__main__':
    with session('tiles'+sys.argv[1]) as args: compare(*args,int(sys.argv[1]))
