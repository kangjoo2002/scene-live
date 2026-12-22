"""Replay the actual controller SELECT with bound values as SQL literals."""
from pathlib import Path
import re, subprocess, textwrap
from check import routes

controller = Path('src/main/java/live/scene/MapController.java').read_text()
places, where, _ = re.findall('"""(.*?)"""',controller,re.S)
order = re.search('String ORDER = "([^"]+)"',controller)[1]
template = textwrap.dedent(places+where).strip()+order
for name in 'ACFW':
    sql = template.replace(':at',"TIMESTAMPTZ '2030-01-05 20:00:00+09'").replace(':kind',"'ALL'")
    for var,value in zip('wsen', routes()[name][0]):
        sql = sql.replace(':'+var,str(value))
    assert sql.startswith('SELECT ') and 'ST_Intersects' in sql
    Path(f'results/raw/{name}.sql').write_text(sql)
    cmd = ['docker','compose','-f','bench/compose.yaml','exec','-T','db','psql','-X',
           '-U','scene','scene_bench','-qAt','-v','ON_ERROR_STOP=1']
    explain = 'EXPLAIN (ANALYZE, BUFFERS) '+sql+';\n'
    plans = subprocess.check_output(cmd,input=explain*4,text=True)
    Path(f'results/raw/{name}.plans').write_text(plans)
    last = plans.split('Execution Time:')[-2].split(' ms\n',1)[-1]
    Path(f'results/summary/plan-{name}.txt').write_text(sql+';\n'+last+
        'Execution Time:'+plans.split('Execution Time:')[-1])
