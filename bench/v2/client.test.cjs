const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const src = require('node:fs').readFileSync('src/main/resources/static/app.js','utf8');

function fixture() {
  const queue = [], shown = [];
  const ctx = {URLSearchParams, location:{search:'?mode=delta'}, AbortController,
    render:p=>shown.push(p), fetch:(url,opts)=>new Promise(resolve=>queue.push({
      url, signal:opts.signal, reply:data=>resolve({ok:true,json:async()=>data})
    }))};
  vm.runInNewContext('let request;'+src.slice(src.indexOf('const mode ='),src.indexOf('function refresh')),ctx);
  return {queue, shown, send:ctx.viewport};
}
const target = {bbox:'1,2,3,4',at:'T',kind:'ALL'};
const full = id=>({version:'1',base:null,view:{pins:[{id,lon:2,lat:3}]}});
const delta = {...full('b'),base:'1|1,2,3,4|T|ALL'};

test('late full and delta cannot win, cancelled requests never advance base',async()=>{
  const {queue:q,shown,send}=fixture();
  const slow=send(target), first=send(target);
  q[1].reply(full('a')); await first;
  assert.ok(q[0].signal.aborted);
  q[0].reply(full('old')); await slow;
  const older=send({...target,bbox:'2,2,3,4'}), latest=send(target);
  assert.equal(new URL(q[3].url,'http://localhost').searchParams.get('previous'),target.bbox);
  q[3].reply(delta); await latest;
  q[2].reply(delta); await older;
  assert.deepEqual(shown.map(p=>p.map(x=>x.id).join()),['a','a,b']);
});

for (const bad of [{...delta,version:'0'},{...delta,base:'other'}, {...delta,view:full('a').view}]) {
  test('bad base, version or duplicate forces one full retry',async()=>{
    const {queue:q,shown,send}=fixture();
    const first=send(target);
    q[0].reply(full('a')); await first;
    const second=send(target);
    q[1].reply(bad); await second;
    assert.equal(q.length,3);
    assert.ok(!q[2].url.includes('previous'));
    q[2].reply(full('c'));
    await new Promise(setImmediate);
    assert.equal(shown.at(-1)[0].id,'c');
  });
}
