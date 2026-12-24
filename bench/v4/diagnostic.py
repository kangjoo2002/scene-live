"""Same generator budget. Do not classify diagnostic traffic as completed maps."""
from perf import *
with session('diagnostic') as (d,w):
    data=setup(d)
    window(d,w,data,'S',100,8,'static')
    # Repeat in reverse order for encoding comparison.
    for k in 'BF':assert window(d,w,data,k,10,15,'reverse')
    # Same static response plus B body extraction and parsing. No map throughput claim.
    js=Path('bench/v4/load.js').read_text()
    js=js.replace("const starts=", """const maps=new SharedArray('maps',()=>JSON.parse(open(__ENV.INPUT)).B);
const starts=""").replace("if(kind!=='S')JSON.parse(r.body);","if(!JSON.parse(maps[i%maps.length].body).pins.length)exec.test.abort('empty');")
    try:
        remote('cat >load.js',js)
        window(d,w,data,'S',100,8,'staticDecode')
    finally:
        remote('cat >load.js',Path('bench/v4/load.js').read_text())
