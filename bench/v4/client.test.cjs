const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../../src/main/resources/static/screens.js');
for(const mode of ['R','P']){
  test(mode+' discards A if B and full both fail',async()=>{
    const q={mode,screen:'test',bbox:'126.91,37.54,126.93,37.56',at:'2031-01-01T12:00:00+09:00',kind:'ALL'};
    const calls=[];
    await assert.rejects(Screens.read(q,async(part,version)=>{
      calls.push([part,version]);
      if(part!=='a')throw Error(part+' failed');
      return {...q,part,version:7,tiles:Screens.keys(q.bbox).filter(t=>Number(t.split('/')[1])%2===0),
        pins:[{id:'prism',lon:126.9175924,lat:37.5516443,programs:[{id:'transfer-slot',eventId:'transfer-event'}]}]};
    },()=>true),/full failed/);
    assert.deepEqual(calls,[['a',undefined],['b',mode==='P'?7:undefined],['full',undefined]]);
  });
}
