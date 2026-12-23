import json
from pathlib import Path

BOX='126.91,37.54,126.93,37.56'
AT='2031-01-01T12:00:00+09:00'
PRE=['prism']
POST=['ff']
orders={'ABW':PRE,'BAW':PRE,'WAB':POST,'WBA':POST,'AWB':['prism','ff'],'BWA':[]}
def expected(order,mode):
    if mode=='V2': return orders[order]
    if mode=='R': return PRE if order.endswith('W') else POST
    if mode=='P': return POST if order.startswith('W') else PRE
    raise ValueError(mode)
def regression():
    rows=json.loads(Path('results/summary/v2/orders.json').read_text())[1:]
    assert len(rows)==6
    for row in rows:
        assert row['merged']==[[p,'transfer-event','transfer-slot'] for p in expected(row['order'],'V2')]
        assert row['before']==[['prism','transfer-event','transfer-slot']]
        assert row['after']==[['ff','transfer-event','transfer-slot']]
if __name__=='__main__':
    regression()
    print({k:[expected(k,c) for c in ('V2','R','P')] for k in orders})
