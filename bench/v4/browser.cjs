const fs=require('node:fs');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {chromium}=require('playwright-core');
const root=process.env.RUN_DIR;
const base='http://127.0.0.1:28084';
const boxes=JSON.parse(fs.readFileSync(root+'/routes.json')).B.map(path=>
  new URL(path,base).searchParams.get('bbox').split(',').map(Number));
function save(name,value) { fs.writeFileSync(root+'/'+name+'.json',JSON.stringify(value)); }
function publish(place) {
  assert.ok(['ff','prism'].includes(place));
  const result=JSON.parse(execFileSync('ssh',['-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes',
    '-oCompression=no','-oUpdateHostKeys=no',process.env.SCENE_HOST,'cd scene-live-v4 && python3 control.py '+place]));
  const ack=Date.now();
  assert.equal(result.status,200);
  return {...result,ack};
}

async function open(browser,mode,demo=false) {
  const page=await browser.newPage({viewport:{width:1020,height:900}});
  page.setDefaultTimeout(10000);
  page.on('pageerror',err=>{throw err;});
  await page.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());
  await page.goto(base+'/?mode='+mode+(demo?'&demo=transfer':''));
  if (!demo) {
    await page.locator('.pin').nth(5).waitFor();
    await page.click('#euljiro');
  }
  await page.waitForFunction(()=>applied?.pins.length===1);
  await page.evaluate(()=>{
    window.draws=[];
    window.calls=[];
    window.rows=[];
    window.stamp=()=>performance.timeOrigin+performance.now();
    const draw=render, network=fetch;
    let row;
    map.off('moveend',refresh);
    map.on('moveend',()=>{
      row={start:stamp(),startIndex:calls.length};
      rows.push(row);
      refresh();
    });
    window.fetch=async (path,opts)=>{
      if (typeof path!=='string'||!path.startsWith('/api/')) return network(path,opts);
      const record={path,start:stamp(),trace:opts.headers['X-Trace']};
      calls.push(record);
      try {
        if (window.failAll) throw Error('test failure');
        const res=await network(path,opts);
        record.status=res.status;
        record.node=res.headers.get('x-instance');
        const decode=res.json.bind(res);
        res.json=async()=>{
          const value=await decode();
          record.version=value.version;
          record.received=stamp();
          if (window.hold) {
            window.hold=false;
            await new Promise(done=>window.resume=done);
            if (window.lateError) throw Error('test late error');
          }
          return value;
        };
        return res;
      } catch(e) {
        record.error=e.name;
        throw e;
      }
    };
    render=pins=>{
      const item={time:stamp(),pins};
      const current=row;
      draw(pins);
      item.renderMs=stamp()-item.time;
      item.labels=[...document.querySelectorAll('.place b')].map(x=>x.textContent);
      item.markers=[...document.querySelectorAll('.pin')].map(x=>x.getAttribute('aria-label'));
      draws.push(item);
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        item.paint=stamp();
        if(current) current.paintMs=item.paint-current.start;
      }));
    };
  });
  return page;
}

async function trial(browser,mode,round,rapid=false) {
  const p=await open(browser,mode);
  await p.evaluate(()=>{ $('time').value='2030-01-05T20:00'; });
  const path=rapid?[boxes.at(-1),...boxes]:boxes;
  for (const [i,box] of path.entries()) {
    await p.evaluate(([w,s,e,n])=>{map.fitBounds([[w,s],[e,n]],{duration:0,padding:0});},box);
    if (!rapid||i===path.length-1)
      await p.waitForFunction(i=>rows[i]?.paintMs>0,i);
    else await p.waitForTimeout(5);
  }
  const record=await p.evaluate(()=>({draws,rows,calls,latest:applied.screen}));
  assert.equal(record.rows.length,path.length);
  if(!rapid) assert.equal(record.draws.length,20);
  assert.ok(record.calls.at(-1).trace.startsWith(record.latest));
  for (const item of record.draws) {
    assert.deepEqual(item.labels,item.markers);
    assert.deepEqual(item.labels,item.pins.map(x=>x.label));
  }
  save(mode+round,record);
  await p.close();
  console.log(mode,round,record.draws.length,record.calls.length);
}

async function transition(browser,mode,first,expire=false) {
  publish('prism');
  const p=await open(browser,mode,true);
  if(mode==='R'&&first==='a') await p.screenshot({path:root+'/before.png'});
  await p.evaluate(first=>{
    window.target={bbox:'126.91,37.54,126.93,37.56',at:'2031-01-01T12:00:00+09:00',kind:'ALL',first};
    window.hold=true;
    window.running=consistent(target);
  },first);
  await p.waitForFunction(()=>window.resume!==undefined);
  const commit=publish('ff');
  if(expire) {publish('ff');publish('ff');}
  await p.evaluate(async()=>{resume();await running;});
  await p.waitForFunction(()=>draws.at(-1)?.paint);
  const firstState=await p.evaluate(()=>({id:applied.pins[0].id,recovered:applied.recovered,version:applied.version}));
  assert.equal(firstState.id,mode==='R'||expire?'ff':'prism');
  assert.equal(firstState.recovered,mode==='R'||expire);
  if(mode==='R'&&first==='a') await p.screenshot({path:root+'/after.png'});
  await p.evaluate(()=>consistent(target));
  await p.waitForFunction(()=>draws.length>=2 && draws.at(-1)?.paint);
  const record=await p.evaluate(()=>({draws,calls,version:applied.version,status:$('publication').textContent}));
  assert.equal(record.draws.length,2);
  for(const frame of record.draws){
    assert.equal(frame.pins.length,1);
    assert.deepEqual(frame.labels,frame.markers);
    assert.deepEqual(frame.labels,[frame.pins[0].label]);
    assert.deepEqual(frame.pins.flatMap(pin=>pin.programs.map(t=>t.id)),['transfer-slot']);
  }
  assert.equal(record.draws.at(-1).pins[0].id,'ff');
  if(expire) assert.equal(record.calls[1].status,410);
  save('move-'+mode+first+(expire?'-expire':''),{commit,firstState,...record});
  await p.close();
}

async function stale(browser) {
  const p=await open(browser,'P',true);
  const result=await p.evaluate(async()=>{
    const target={bbox:'126.91,37.54,126.93,37.56',at:'2031-01-01T12:00:00+09:00',kind:'ALL'};
    for(const error of [false,true]){
      window.lateError=error;
      window.resume=undefined;
      window.hold=true;
      const old=consistent({...target,kind:'POPUP'});
      while(!window.resume) await new Promise(requestAnimationFrame);
      await consistent(target);
      const winner=applied, status=$('publication').textContent;
      resume();
      await old;
      if(winner!==applied||status!==$('publication').textContent) throw Error('stale');
    }
    const winner=applied;
    window.failAll=true;
    const start=calls.length;
    await consistent(target);
    return {retained:applied===winner,text:$('publication').textContent,attempts:calls.length-start,
      markers:markers.length,list:document.querySelectorAll('.place').length,draws:draws.length};
  });
  assert.deepEqual(result,{retained:true,text:'갱신 실패 · 이전 화면 유지',attempts:2,markers:1,list:1,draws:2});
  save('stale',result);
  await p.close();
}

(async()=>{
  const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
  try {
    console.log(browser.version());
    for (const [i,order] of ['GRP','RPG','PGR'].entries())
      for (const mode of order) await trial(browser,mode,i);
    for (const mode of 'GRP') await trial(browser,mode,'r',true);
    for(const mode of 'RP') for(const first of 'ab') await transition(browser,mode,first);
    await transition(browser,'P','a',true);
    await stale(browser);
  } finally {await browser.close();publish('prism');}
})();
