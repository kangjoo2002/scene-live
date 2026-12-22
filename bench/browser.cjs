// Inject only inside this browser. Keep the production moveend, load and render paths.
const {chromium} = require('playwright-core');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const output = process.env.V1B_DIR || 'results/raw';
const base = process.env.V1B_DIR ? 'http://127.0.0.1:28081' : 'http://127.0.0.1:18081';
const boxes = JSON.parse(fs.readFileSync(output+'/routes.json')).B.map(path =>
    new URL(path,base).searchParams.get('bbox').split(',').map(Number));

async function run(browser, rapid=false) {
  const page = await browser.newPage({viewport:{width:1020,height:900}});
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*', route => route.request().url().startsWith(base+'/')
    ? route.continue() : route.abort());
  if (process.env.V1B_DIR) {
    const res = await page.request.get(base+'/__scene',{maxRedirects:0});
    assert.equal(await res.text(),'scene-v1b');
  }
  await page.goto(base);
  await page.locator('.pin').nth(5).waitFor();
  const requests = [];
  const responses = [];
  if (process.env.V1B_DIR && !rapid)
    page.on('response',r=>{if(r.url().includes('/api/v1/map?')) responses.push(r);});
  page.on('request', r=>{ if (r.url().includes('/api/v1/map?')) requests.push(r.url()); });
  await page.evaluate(()=>map.panBy([20,0],{duration:0}));
  assert.equal(requests.length,0);
  await page.click('#euljiro');
  await page.locator('.pin[aria-label="축제"]').waitFor();
  await page.evaluate(()=>{
    performance.setResourceTimingBufferSize(5000);
    window.samples = [];
    const original = render;
    const add = maplibregl.Marker.prototype.addTo;
    const remove = maplibregl.Marker.prototype.remove;
    maplibregl.Marker = new Proxy(maplibregl.Marker,{
      construct(target,args) {
        const t = performance.now();
        const marker = Reflect.construct(target,args);
        current.createMs += performance.now()-t;
        return marker;
      }
    });
    const fetchOriginal = window.fetch;
    let current;
    window.fetch = async (url,opts)=>{
      const row = current;
      if (!row || typeof url !== 'string' || !url.startsWith('/api/v1/map?')) return fetchOriginal(url,opts);
      row.url = new URL(url,location.href).href;
      try {
        const response = await fetchOriginal(url,opts);
        const decode = response.json.bind(response);
        response.json = async ()=>{
          const data = await decode();
          row.decoded = performance.now()-row.start;
          row.response = data;
          row.ids = data.pins.map(p=>[p.id,...p.programs.map(s=>s.eventId+'/'+s.id)]);
          return data;
        };
        return response;
      } catch (e) {
        row.cancelled = e.name==='AbortError';
        throw e;
      }
    };
    maplibregl.Marker.prototype.addTo = function(...args) {
      const t = performance.now();
      const marker = add.apply(this,args);
      current.addMs += performance.now()-t;
      return marker;
    };
    maplibregl.Marker.prototype.remove = function(...args) {
      const attached = this.getElement().isConnected;
      const t = performance.now();
      const result = remove.apply(this,args);
      if (attached) current.removeMs += performance.now()-t;
      return result;
    };
    render = pins=>{
      const row = current;
      const t = performance.now();
      original(pins);
      row.renderMs = performance.now()-t;
      row.pins = markers.length;
      row.list = document.querySelectorAll('.place').length;
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        row.paintMs = performance.now()-row.start;
        const entry = performance.getEntriesByName(row.url).at(-1);
        row.networkMs = entry?.duration;
        row.bytes = entry?.transferSize;
        row.body = entry?.encodedBodySize;
        row.displayed = current===row;
      }));
    };
    map.off('moveend',refresh);
    map.on('moveend',()=>{
      current = {start:performance.now(),createMs:0,addMs:0,removeMs:0,cancelled:false};
      samples.push(current);
      refresh();
    });
    $('time').value = '2030-01-05T20:00';
  });
  const path = [boxes.at(-1),...boxes];
  for (let i=0;i<path.length;i++) {
    await page.evaluate(box=>{
      const [w,s,e,n] = box;
      map.fitBounds([[w,s],[e,n]],{duration:0,padding:0});
    },path[i]);
    if (!rapid || i===path.length-1)
      await page.waitForFunction(i=>window.samples[i]?.paintMs>0,i);
    else await page.waitForTimeout(5);
  }
  const data = await page.evaluate(()=>window.samples);
  assert.deepEqual(errors,[]);
  assert.equal(data.length,path.length);
  assert.equal(requests.length,path.length+1);
  if (responses.length) {
    assert.equal(responses.length,data.length+1);
    for (const [i,response] of responses.slice(1).entries()) {
      const body = await response.body();
      assert.equal(body.length,data[i].body);
      assert.deepEqual(JSON.parse(body),data[i].response);
      data[i].bodyBase64 = body.toString('base64');
    }
  }
  const labels = await page.evaluate(()=>[
    Array.from(document.querySelectorAll('.place b'),el=>el.textContent),
    Array.from(document.querySelectorAll('.pin'),el=>el.getAttribute('aria-label'))]);
  const expected = data.at(-1).response.pins.map(p=>p.label);
  assert.deepEqual(labels,[expected,expected]);
  for (const row of rapid ? data.slice(-1) : data) {
    assert.equal(row.pins,row.list);
    assert.equal(row.pins,row.ids.length);
    assert.ok(row.pins>0 && row.bytes>0 && row.displayed,JSON.stringify({...row,ids:undefined}));
  }
  await page.close();
  return data;
}

(async()=>{
  const browser = await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
  try {
    console.log(browser.version());
    for (let i=1;i<=3;i++) {
      const data = await run(browser);
      fs.writeFileSync(output+'/browser-'+i+'.json',JSON.stringify(data));
      console.log(i,data.length,data[1].pins,data[1].paintMs);
    }
    if (process.env.V1B_DIR) {
      const data = await run(browser,true);
      fs.writeFileSync(output+'/rapid.json',JSON.stringify(data));
      console.log('rapid',data.length,data.filter(r=>r.cancelled).length,data.at(-1).pins);
    }
  } finally { await browser.close(); }
})();
