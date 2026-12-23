const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../../src/main/resources/static/screens.js');
const q={screen:'s',bbox:'126.91,37.54,126.93,37.56',kind:'ALL',at:'2031-01-01T12:00:00+09:00',mode:'R'};
const part=(name,v=1)=>({...q,part:name,tiles:Screens.keys(q.bbox).filter(t=>name==='full'||Number(t.split('/')[1])%2===(name==='a'?0:1)),version:v,pins:[]});
test('empty fragments still need version, complete keys and exact context',()=>{
  const a=part('a'), b=part('b');
  assert.deepEqual(Screens.assemble(q,[a,b]).pins,[]);
  for (const bad of [null,{...b,tiles:[]},{...b,screen:'x'},{...b,version:2},{...b,kind:'LIVE'},a])
    assert.throws(()=>Screens.assemble(q,[a,bad]));
});
test('a relocated slot cannot appear twice',()=>{
  const a=part('a'), b=part('b');
  const programs=[{id:'fixed',eventId:'e'}];
  a.pins=[{id:'prism',lon:126.9175924,lat:37.5516443,programs}];
  b.pins=[{id:'ff',lon:126.922326,lat:37.5502751,programs}];
  assert.throws(()=>Screens.assemble(q,[a,b]),/program/);
});
test('one full retry on mixed version or expiry, never retry an old request',async()=>{
  for(const mode of ['R','P']){
    const calls=[];
    const result=await Screens.read({...q,mode},async(k,v)=>{
      calls.push([k,v]);
      if(k==='b'&&mode==='P') throw Error('410');
      return part(k,k==='a'?1:2);
    },()=>true);
    assert.equal(result.recovered,true);
    assert.deepEqual(calls,[['a',undefined],['b',mode==='P'?1:undefined],['full',undefined]]);
  }
  let count=0;
  await Screens.read(q,async()=>{count++;throw Error()},()=>false);
  assert.equal(count,1);
  await assert.rejects(Screens.read(q,async()=>{count++;throw Error()},()=>true));
  assert.equal(count,3);
});
test('a first empty B fixes the version of A',async()=>{
  const calls=[];
  const result=await Screens.read({...q,mode:'P',first:'b'},async(name,version)=>{
    calls.push([name,version]);
    return part(name,9);
  },()=>true);
  assert.deepEqual(calls,[['b',undefined],['a',9]]);
  assert.equal(result.version,9);
});
