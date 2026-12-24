const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const input=require('readline').createInterface({input:process.stdin})[Symbol.asyncIterator]();
const base='http://127.0.0.1:28084';
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try {
 const pages=[];
 for(const mode of 'RP'){
   const page=await browser.newPage({viewport:{width:1020,height:900}});
   await page.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
   await page.goto(base+'/?mode='+mode+'&demo=transfer');
   await page.waitForFunction(()=>applied?.pins[0]?.id==='prism');
   pages.push(page);
 }
 console.log('ready');
 for(const page of pages){
   assert.equal((await input.next()).value,'prism');
   await page.evaluate(()=>{
     window.framesSeen=[]; window.calls=[];
     const draw=render,send=fetch;
     render=pins=>{
       draw(pins);
       const frame={pins,labels:[...document.querySelectorAll('.pin')].map(x=>x.getAttribute('aria-label')),
         list:[...document.querySelectorAll('.place b')].map(x=>x.textContent)};
       framesSeen.push(frame);
       requestAnimationFrame(()=>requestAnimationFrame(()=>frame.paint=performance.now()));
     };
     window.fetch=async (url,o)=>{
       if(!String(url).startsWith('/api/'))return send(url,o);
       if(url.startsWith('/api/v3/b?'))await new Promise(done=>window.nextB=done);
       const res=await send(url,o);
       calls.push({trace:o.headers['X-Trace'],status:res.status,at:performance.now()});
       return res;
     };
     window.q={bbox:'126.91,37.54,126.93,37.56',at:'2031-01-01T12:00:00+09:00',kind:'ALL'};
     window.pending=consistent(q);
   });
   await page.waitForFunction(()=>window.nextB);
   console.log(JSON.stringify(await page.evaluate(()=>({calls,ok:calls[0].status===200&&!framesSeen.length}))));
   assert.equal((await input.next()).value,'ff');
   await page.evaluate(async()=>{nextB();await pending});
   await page.waitForFunction(()=>framesSeen.at(-1)?.paint,{},{timeout:1500});
   const record=await page.evaluate(()=>({calls,framesSeen,recovered:applied.recovered}));
   const ref=await page.request.get(base+'/api/v1/map?bbox=126.91,37.54,126.93,37.56&at=2031-01-01T12:00:00%2B09:00&kind=ALL');
   const pins=(await ref.json()).pins;
   assert.deepEqual(record.framesSeen[0].pins,pins);
   assert.deepEqual(record.framesSeen[0].labels,record.framesSeen[0].list);
   assert.equal(pins[0].id,'ff');
   assert.equal(pins.length,1);
   const {calls,framesSeen}=record;
   console.log(JSON.stringify({calls,paintAfterFailure:framesSeen[0].paint-calls[1].at,
     ok:record.recovered&&calls.length===3&&calls[1].status>=500&&calls[2].status===200&&framesSeen.length===1}));
 }
 } finally {await browser.close();process.stdin.destroy();}
})();
