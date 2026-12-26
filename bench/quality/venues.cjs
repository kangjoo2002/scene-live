const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');

async function verify(browser, width) {
  const page = await browser.newPage({
    viewport: {width, height: 850},
    baseURL: process.env.SCENE_URL || 'http://127.0.0.1:18080'
  });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('https://tile.openstreetmap.org/**', route => route.abort());
  await page.goto('/?demo=venues');
  const pin = page.locator('.pin');
  await pin.waitFor();
  assert.equal(await pin.count(), 1);
  for (const name of ['웅부홀', '백조홀', '웅부홀']) {
    await pin.click();
    assert.equal(await page.locator('article.active b').textContent(), name);
  }
  await page.locator('article button').last().click();
  assert.equal(await pin.locator('b').textContent(), '백조홀');
  await page.getByText('성남', {exact:true}).click();
  assert.equal(await pin.count(), 0);
  assert.equal(await page.locator('article').count(), 2);
  assert.match(await page.locator('#list').textContent(), /탄천/);
  await page.getByText('안동', {exact:true}).click();
  await pin.waitFor();
  await page.goto('/');
  await pin.first().waitFor();
  assert.equal(await pin.count(), 6);
  await page.locator('#euljiro').click();
  await page.locator('#list article:only-child').waitFor();
  assert.equal(await pin.count(), 1);
  assert.deepEqual(errors, []);
  console.log(width, 'OK');
  await page.close();
}

(async () => {
  const browser = await chromium.launch({channel:'chrome', args:['--enable-unsafe-swiftshader']});
  try {
    for (const width of [1280,390]) await verify(browser, width);
  } finally {
    await browser.close();
  }
})();
