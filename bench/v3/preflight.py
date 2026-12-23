from run import *
from contract import regression,BOX,AT
from urllib.parse import urlencode
regression()
with session('preflight') as (folder,watch):
    check_private()
    upload()
    q=dict(screen='first',bbox=BOX,at=AT,kind='ALL')
    ref=proxy('/api/v1/map?'+urlencode(q))[0]
    for mode in 'RP':
        if mode=='P':
            receipt=control('init')
            print(receipt)
            assert receipt['status']==200
        pieces=[]
        for i,p in enumerate('ab'):
            body,node=proxy('/api/v3/'+p+'?'+urlencode(dict(q,mode=mode)))
            assert node=='node'+str(i+1)
            pieces.append(body)
        assert pieces[0]['version']==pieces[1]['version']
        assert pieces[0]['pins']+pieces[1]['pins']==ref['pins']
        print(mode,len(ref['pins']),pieces[0]['version'])
        save(folder/(mode+'.json'),pieces)
    print(control('state'))
