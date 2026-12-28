// node --test lightbox.test.js with optional playwright-core on NODE_PATH.
// LIGHTBOX_WEBKIT=1 adds the same offline tests in WebKit.
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import test from 'node:test';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {build} from 'esbuild';
import {installLightbox} from './lightbox.js';

test('one delegated handler per thread, safe to close before opening', () => {
  const handlers = [];
  const thread = {addEventListener:type => handlers.push(type)};
  const close = installLightbox({},thread);
  assert.equal(installLightbox({},thread),close);
  close();
  close();
  assert.deepEqual(handlers,['click']);
});

let engines;
try {
  engines = createRequire(import.meta.url)('playwright-core');
} catch (error) {
  if (error.code !== 'MODULE_NOT_FOUND') throw error;
}

const file = '/api/v1/files/'+randomUUID()+'/content';
const origin = 'https://chat.test';
const bundle = async (entry, options = {}) => (await build({
  entryPoints:[fileURLToPath(new URL(entry,import.meta.url))],bundle:true,write:false,...options
})).outputFiles[0].text;

for (const name of process.env.LIGHTBOX_WEBKIT ? ['chromium','webkit'] : ['chromium']) {
  test(name+' image viewer', {skip:!engines && 'Install playwright-core and a local browser.'}, async t => {
    const browser = await engines[name].launch({headless:true});
    t.after(() => browser.close());
    const page = await browser.newPage({viewport:{width:360,height:720},hasTouch:true,isMobile:true,offline:true});
    page.setDefaultTimeout(2500);
    const png = await page.evaluate(() => {
      const canvas = document.createElement('canvas');
      canvas.width=900; canvas.height=600;
      canvas.getContext('2d').fillRect(0,0,900,600);
      return canvas.toDataURL().split(',')[1];
    });
    const requests = [];
    await page.route('**/*', route => {
      const url = route.request().url();
      if (url === origin + '/') return route.fulfill({contentType:'text/html',body:
        '<meta name="viewport" content="width=device-width,initial-scale=1"><main class="phone"><div class="feed"><div class="thread"></div></div></main>'});
      requests.push(url);
      if (url !== origin+file) return route.abort();
      return route.fulfill({contentType:'image/png',headers:{'Cache-Control':'no-store'},body:Buffer.from(png,'base64')});
    });
    await page.goto(origin+'/');
    await page.addStyleTag({content:await bundle('lightbox.css')});
    await page.addStyleTag({content:await bundle('mobile.css')});
    await page.addScriptTag({content:await bundle('lightbox.js',{format:'iife',globalName:'viewer'})});
    await page.evaluate(async path => {
      const app = document.querySelector('.phone'), thread = document.querySelector('.thread');
      window.dismissImage = viewer.installLightbox(app,thread);
      thread.innerHTML='<a class="attachment" target="_blank"><img loading="lazy" alt="Photo" data-mime="image/png"></a>';
      const a = thread.firstElementChild, image = a.firstElementChild;
      a.href=path;
      await new Promise(resolve => { image.onload=resolve; image.src=path; });
      window.source = image;
    },file);
    const attachment = page.locator('a.attachment');
    const dialog = page.getByRole('dialog',{name:'Image viewer'});
    const stage = dialog.locator('.lightboxStage');
    const control = label => dialog.getByRole('button',{name:label});
    const offset = () => stage.locator('img').evaluate(img => {
      const a = new DOMMatrix(getComputedStyle(img).transform);
      return [a.a,Math.round(a.e),Math.round(a.f)];
    });

    await t.test('untrusted URLs, non-raster files and modified clicks stay native', async () => {
      const cancelled = await attachment.evaluate(link => {
        function tryOpen(options) {
          let handled;
          document.addEventListener('click', e => {handled=e.defaultPrevented; e.preventDefault();},{once:true});
          link.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,...options}));
          return handled;
        }
        const path=link.href;
        link.href='https://invalid.test'+link.pathname;
        const rejected=[tryOpen()];
        link.href=path+'?query=1';
        rejected.push(tryOpen());
        link.href=path;
        source.dataset.mime='image/svg+xml';
        rejected.push(tryOpen());
        source.dataset.mime='image/png';
        rejected.push(tryOpen({metaKey:true}),tryOpen({ctrlKey:true}));
        return rejected;
      });
      assert.deepEqual(cancelled,[false,false,false,false,false]);
      assert.equal(await dialog.count(),0);
    });
    await t.test('tap opens existing pixels, double-tap zooms, drag pans, close restores focus',async () => {
      const before = await attachment.boundingBox();
      await attachment.locator('img').tap();
      await dialog.waitFor();
      assert.equal(await dialog.locator('img').evaluate(el => el===window.source),true);
      assert.equal(await dialog.getByRole('link').getAttribute('target'),'_blank');
      assert.equal(await dialog.getByRole('link').evaluate(el => el.href),origin+file);
      const rect = await stage.boundingBox(), x=rect.x+rect.width/2, y=rect.y+rect.height/2;
      await page.touchscreen.tap(x,y);
      await page.touchscreen.tap(x,y);
      assert.equal((await offset())[0],2);
      await page.mouse.move(x,y);
      await page.mouse.down();
      await page.mouse.move(x+72,y+15,{steps:5});
      await page.mouse.up();
      assert.equal((await offset())[1],72);
      await control('Fit image to screen').tap();
      assert.deepEqual(await offset(),[1,0,0]);
      await control('Close image').tap();
      assert.equal(await dialog.count(),0);
      assert.equal(await attachment.evaluate(a => a.firstElementChild===source && document.activeElement===a),true);
      assert.deepEqual(await attachment.boundingBox(),before);
    });
    await t.test('Enter, keyboard pan, bounded zoom, Escape and navigation close',async () => {
      await attachment.focus();
      await page.keyboard.press('Enter');
      await dialog.waitFor();
      await control('Zoom in').click();
      for (let i=0;i<4;i++) await page.keyboard.press('=');
      assert.equal((await offset())[0],4);
      assert.equal(await control('Zoom in').isDisabled(),true);
      await page.keyboard.press('ArrowRight');
      assert.equal((await offset())[1],-48);
      await page.keyboard.press('Escape');
      await dialog.waitFor({state:'detached'});
      await attachment.tap();
      await dialog.waitFor();
      await page.evaluate(() => {dismissImage(); dismissImage();});
      assert.equal(await dialog.count(),0);
      assert.deepEqual(requests,[origin+file]);
    });
  });
}
