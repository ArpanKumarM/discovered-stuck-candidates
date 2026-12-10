const fs = require('node:fs');
const { chromium } = require('/Users/arpanmahapatra/.npm/_npx/9833c18b2d85bc59/node_modules/playwright');
const dir = '/private/tmp/stuck-adversarial-23fpbzw4';
(async () => {
  const browser = await chromium.launch({headless:true, executablePath:'/Users/arpanmahapatra/Library/Caches/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-mac-arm64/chrome-headless-shell'});
  const context = await browser.newContext();
  const page = await context.newPage();
  const requests=[], errors=[];
  page.on('request', r => {if(!r.url().startsWith('file:')) requests.push(r.url());});
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('file://'+dir+'/browser-payloads.html');
  const initial = await page.evaluate(() => ({
    pwned: window.__pwned || null,
    scriptCount: document.scripts.length,
    images: document.images.length,
    messages: Array.from(document.querySelectorAll('textarea')).map(t => t.value),
    subjects: Array.from(document.querySelectorAll('input[readonly]')).map(t => t.value),
    reviews: document.querySelectorAll('#needs-review .item').length,
  }));
  await page.evaluate(() => {
    window.__copies=[];
    Object.defineProperty(navigator,'clipboard',{configurable:true,
      value:{writeText: async text => {window.__copies.push(text);}}});
  });
  await page.locator('[data-target="msg-1"]').click();
  await page.waitForFunction(() => document.querySelector('[data-target="msg-1"]').textContent.includes('Copied'));
  const copied=await page.evaluate(() => window.__copies[0]);
  await page.locator('[data-filter="missing_manager"]').click();
  const filtered=await page.locator('#needs-review .item:visible').count();
  await page.locator('[data-filter="all"]').click();
  const restored=await page.locator('#needs-review .item:visible').count();
  await page.evaluate(() => {
    Object.defineProperty(navigator,'clipboard',{configurable:true,
      value:{writeText: async () => {throw new Error('clipboard deliberately denied')}}});
    window.__fallback=[];
    document.execCommand = cmd => {
      window.__fallback.push({command:cmd,text:document.activeElement.value,
        selected:document.activeElement.value.slice(document.activeElement.selectionStart,document.activeElement.selectionEnd)});
      return true;
    };
  });
  await page.locator('[data-target="msg-2"]').click();
  await page.waitForFunction(() => window.__fallback.length===1);
  const fallback=await page.evaluate(() => window.__fallback[0]);
  const result={
    pwned:initial.pwned, scriptCount:initial.scriptCount, images:initial.images,
    requests, errors,
    danaContainsOtherManagerData:/MIKE_ONLY|REVIEW_ONLY|also applied/.test(initial.messages[0]),
    mikeContainsOtherManagerData:/Dana|REVIEW_ONLY|also applied/.test(initial.messages[1]),
    clipboardPreservesText:copied===initial.messages[0],
    fallbackPreservesText:fallback.text===initial.messages[1]&&fallback.selected===initial.messages[1],
    filterVisible:filtered, resetVisible:restored,
    messages:initial.messages,
  };
  fs.writeFileSync(dir+'/browser-results.json',JSON.stringify(result,null,2));
  console.log(JSON.stringify({...result,messages:undefined}));
  await page.goto('file://'+dir+'/same-name.html');
  console.log('SAME_NAME_MESSAGE',await page.locator('textarea').inputValue());
  await page.goto('file://'+dir+'/sample.html');
  const sampleReviews=await page.locator('#needs-review .item:visible').count();
  const openConflicts=await page.locator('#needs-review .item.conflict[open]').count();
  await page.locator('[data-filter="missing_manager"]').click();
  const missingManagerReviews=await page.locator('#needs-review .item:visible').count();
  await page.locator('[data-filter="all"]').click();
  const allReviews=await page.locator('#needs-review .item:visible').count();
  await page.locator('a[href="#accounting"]').click();
  const accountingOpen=await page.locator('#accounting details').getAttribute('open');
  console.log('SAMPLE_BROWSER',JSON.stringify({sampleReviews,openConflicts,missingManagerReviews,allReviews,accountingOpen:accountingOpen!==null}));
  await page.screenshot({path:dir+'/sample-independent-browser.png',fullPage:true});
  await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
