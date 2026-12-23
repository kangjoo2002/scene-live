const {chromium}=require('playwright-core'),assert=require('node:assert/strict'),fs=require('fs');
const base='http://127.0.0.1:28084',dir=process.env.RUN_DIR;
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:['--enable-unsafe-swiftshader']});
 try {
 for(const mode of ['G','default','first']){
  const page=await browser.newPage({viewport:{width:1020,height:900}});
  let fail=mode==='first';
  await page.route('**/*',r=>{
    if(!r.request().url().startsWith(base+'/'))return r.abort();
    if(fail&&r.request().url().includes('/api/v1/map?')){fail=false;return r.fulfill({status:503});}
    return r.continue();
  });
  await page.goto(base+(mode==='G'?'/?mode=G':''));
  await page.locator('.pin').nth(5).waitFor();
  await page.click('#euljiro');
  const shot=async name=>{
    const state=await page.evaluate(()=>({count:$('count').textContent,pins:markers.length,list:document.querySelectorAll('.place').length,text:$('list').innerText,notice:$('publication').innerText}));
    console.log(mode,name,state);
    await page.screenshot({path:dir+'/'+mode+name+'.png'});
    return state;
  };
  if(mode!=='first'){
    await page.locator('.pin[aria-label="축제"]').waitFor();
    await shot('ok');
    fail=true;await page.evaluate(()=>refresh());
  }
  await page.waitForFunction(()=>document.body.innerText.includes('실패'));
  const s=await shot('error');
  assert.equal(s.pins,mode==='first'?0:1);
  assert.equal(s.list,s.pins);
  assert.ok(!s.count.includes('0곳'));
  if(mode==='G')continue;
  await page.click('#retry');
  await page.locator('.pin').waitFor();
  fail=true;
  await page.click('[data-kind=LIVE]');
  await page.waitForFunction(()=>document.body.innerText.includes('실패'));
  const changed=await shot('changed');
  assert.equal(changed.pins,0);
  assert.ok(!changed.count.includes('0곳'));
  await page.evaluate(()=>{$('time').value='2026-12-13T02:00';refresh()});
  await page.waitForFunction(()=>$('count').textContent.includes('0곳')&&$('list').innerText.includes('없습니다'));
  assert.ok(!(await page.locator('body').innerText()).includes('실패'));
 }
 } finally {await browser.close()}
})();
