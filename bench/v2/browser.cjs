const {chromium} = require('playwright-core');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const output = process.env.RUN_DIR;
const base = 'http://127.0.0.1:28082';
const boxes = JSON.parse(fs.readFileSync(output+'/routes.json')).B.map(path =>
  new URL(path,base).searchParams.get('bbox').split(',').map(Number));
const modes = {F:'full',G:'full',D:'delta',T:'tiles'};

async function trial(browser, mode, round, rapid=false) {
  const page = await browser.newPage({viewport:{width:1020,height:900}});
  page.setDefaultTimeout(10000);
  const id = process.env.PREFIX+'-'+mode+round;
  const errors = [];
  page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*',route=>{
    if (!route.request().url().startsWith(base+'/')) return route.abort();
    const headers={...route.request().headers(),'accept-encoding':mode==='F'?'identity':'gzip'};
    return route.continue({headers});
  });
  await page.goto(base+'/?mode='+modes[mode]);
  await page.locator('.pin').nth(5).waitFor();
  await page.click('#euljiro');
  await page.locator('.pin[aria-label="축제"]').waitFor();
  const responses = new Map();
  page.on('response',r=>{
    const trace=r.request().headers()['x-trace'];
    if (trace) responses.set(trace,r);
  });
  await page.evaluate(({prefix,identity})=>{
    applied = null;
    performance.clearResourceTimings();
    window.samples=[];
    const draw = render, send = window.fetch;
    let current;
    window.fetch = async (url,opts)=>{
      if (typeof url!=="string" || !url.startsWith("/api/")) return send(url,opts);
      if (identity) url=url.replace("/api/v1/map?","/__full?");
      const row = current;
      const trace = prefix+'-'+samples.length+'-'+row.requests.length;
      const rec = {trace,url};
      row.requests.push(rec);
      try {
        const res = await send(url,{...opts,headers:{'X-Trace':trace}});
        const decode = res.json.bind(res);
        res.json = async ()=>{
          try {
            const data = await decode();
            rec.body = data;
            return data;
          } catch(e) {
            rec.cancelled = e.name==='AbortError';
            throw e;
          }
        };
        return res;
      } catch(e) {
        rec.cancelled = e.name==='AbortError';
        throw e;
      }
    };
    render = pins=>{
      const row = current, start=performance.now();
      draw(pins);
      row.renderMs=performance.now()-start;
      row.pins=pins;
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        row.paintMs=performance.now()-row.start;
        row.displayed=current===row;
        const item=row.requests.at(-1);
        const entry=performance.getEntriesByName(new URL(item.url,location.href).href).at(-1);
        if (entry) {
          row.transfer=entry.transferSize;
          row.encoded=entry.encodedBodySize;
          row.decoded=entry.decodedBodySize;
        }
        row.labels=[...document.querySelectorAll('.place b')].map(el=>el.textContent);
        row.markers=[...document.querySelectorAll('.pin')].map(el=>el.getAttribute('aria-label'));
      }));
    };
    map.off('moveend',refresh);
    map.on('moveend',()=>{
      current={start:performance.now(),requests:[]};
      samples.push(current);
      refresh();
    });
    $('time').value='2030-01-05T20:00';
  },{prefix:id,identity:mode==='F'});
  const path = rapid ? [boxes.at(-1),...boxes] : boxes;
  for (const [i,box] of path.entries()) {
    await page.evaluate(([w,s,e,n])=>map.fitBounds([[w,s],[e,n]],{duration:0,padding:0}) && true,box);
    if (!rapid || i===path.length-1)
      await page.waitForFunction(i=>window.samples[i]?.markers,i);
    else await page.waitForTimeout(5);
  }
  const rows=await page.evaluate(()=>samples);
  assert.equal(rows.length,path.length);
  assert.deepEqual(errors,[]);
  for (const r of rapid ? rows.slice(-1) : rows) {
    const req=r.requests.at(-1);
    const res=responses.get(req.trace);
    assert.ok(res,req.trace);
    const raw=await res.body();
    assert.equal(r.decoded,raw.length);
    assert.deepEqual(req.body,JSON.parse(raw));
    assert.equal(res.headers()['content-encoding'] || 'identity',mode==='F'?'identity':'gzip');
    r.node=res.headers()['x-instance'];
    r.stats=res.headers()['x-stats'];
    assert.ok(r.displayed && r.transfer && r.encoded && r.pins.length);
    assert.deepEqual(r.labels,r.pins.map(p=>p.label));
    assert.deepEqual(r.markers,r.labels);
  }
  if (!rapid && mode==='D') {
    assert.equal(rows[0].requests[0].body.base,null);
    assert.ok(rows.slice(1).every(r=>r.requests[0].body.base));
    await page.evaluate(()=>{
      document.querySelector('.pin').click();
      refresh();
    });
    await page.waitForFunction(()=>samples.at(-1).requests.at(-1).body);
    assert.ok(await page.evaluate(()=>document.querySelectorAll('article.active,.pin.active').length===2));
    for (const option of ['kind','time']) {
      await page.evaluate(option=>{
        if (option==='kind') kind='LIVE';
        else $('time').value='2030-01-05T21:00';
        refresh();
      },option);
      await page.waitForFunction(()=>samples.at(-1).requests.at(-1).body);
      assert.equal(await page.evaluate(()=>samples.at(-1).requests.at(-1).body.base),null);
    }
  }
  // Separate recovery exercise. Delay only delivery of an already decoded response.
  if (!rapid && mode==='D' && round===0) {
    const recovery=await page.evaluate(async()=>{
      const fetchWithTrace=window.fetch;
      let resume, decoded;
      const gate=new Promise(resolve=>resume=resolve);
      const ready=new Promise(resolve=>decoded=resolve);
      const old={bbox:applied.bbox,kind:applied.kind,at:'2030-01-05T19:00:00+09:00'};
      const next={bbox:applied.bbox,at:'2030-01-05T20:00:00+09:00',kind:'ALL'};
      const start=samples.at(-1).requests.length;
      let first=true;
      window.fetch=async (...args)=>{
        const response=await fetchWithTrace(...args);
        if (first) {
          first=false;
          const body=await response.json();
          response.json=async()=>{decoded(); await gate; return body;};
        }
        return response;
      };
      const late=viewport(old);
      await ready;
      await viewport(next);
      const winner=applied;
      resume();
      await late;
      if (winner!==applied || winner.at!==next.at) throw Error('stale view');
      // Invalidate the local base while a valid patch is in flight.
      const waiting=viewport(next);
      applied=null;
      await waiting;
      const deadline=performance.now()+3000;
      while (!applied && performance.now()<deadline) await new Promise(requestAnimationFrame);
      window.fetch=fetchWithTrace;
      const reqs=samples.at(-1).requests.slice(start);
      return {requests:reqs.map(r=>({trace:r.trace,base:r.body.base})),
              same:JSON.stringify(winner.pins)===JSON.stringify(applied.pins)};
    });
    assert.ok(recovery.same);
    assert.equal(recovery.requests.length,4);
    assert.ok(recovery.requests[2].base);
    assert.equal(recovery.requests[3].base,null);
    fs.writeFileSync(output+'/recovery.json',JSON.stringify(recovery));
  }
  fs.writeFileSync(output+'/'+mode+round+'.json',JSON.stringify(rows));
  console.log(mode,round,rows.length,rows.at(-1).pins.length);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
  try {
    console.log(browser.version());
    const cases=process.env.CASES;
    for (let i=0;i<3;i++)
      for (const c of cases.slice(i%cases.length)+cases.slice(0,i%cases.length)) await trial(browser,c,i);
    if (cases.includes('D')) for (const c of cases) await trial(browser,c,'r',true);
  } finally { await browser.close(); }
})();
