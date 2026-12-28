// node --test render.test.js
// The layout tests use an optional local playwright-core with Chromium
// installed. Set NODE_PATH to its node_modules if it lives outside this project.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { build } from 'esbuild';
import { visibleText } from './render.js';

const markdown = '## Example\n\n~~~py title=demo\n  print("<test>&")\n\tpass\n~~~\n';
const answer = {
  role:'assistant', content:'hidden fallback',
  output:[
    {type:'reasoning', content:[{type:'output_text',text:'hidden analysis'}]},
    {type:'function_call', arguments:'hidden arguments'},
    {type:'function_call_output', output:'hidden result'},
    {type:'message',role:'assistant',content:[{type:'output_text',text:markdown}]}
  ]
};

test('reply copy retains original Markdown and excludes private output', () => {
  assert.equal(visibleText(answer), markdown);
  assert.equal(visibleText({...answer,output:answer.output.slice(0,3)}), '');
  assert.equal(visibleText({role:'tool',content:'hidden'}), '');
  assert.equal(visibleText({content:'<details type="tool_calls">hidden</details>OK<think>unfinished'}), 'OK');
  assert.equal(visibleText({role:'user',content:'<think>literal'}), '<think>literal');
});

const require = createRequire(import.meta.url);
let chromium;
try {
  ({chromium} = require('playwright-core'));
} catch (error) {
  if (error.code !== 'MODULE_NOT_FOUND') throw error;
}

test('handset answer in an isolated browser', {
  skip:!chromium && 'Install playwright-core and Chromium for the local browser tests.'
}, async t => {
  const browser = await chromium.launch({headless:true});
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:320,height:720},offline:true});
  const requests = [];
  page.on('request', request => requests.push(request.url()));
  await page.setContent('<main class="phone"><div class="feed"><div class="thread"><article class="answer"><div class="prose"></div></article></div></div></main>');
  const path = name => fileURLToPath(new URL(name,import.meta.url));
  const bundle = async (entry, options = {}) => (await build({
    entryPoints:[path(entry)],bundle:true,write:false,...options
  })).outputFiles[0].text;
  await page.addStyleTag({content:await bundle('mobile.css')});
  await page.addScriptTag({content:await bundle('render.js',{globalName:'renderer',format:'iife'})});
  await page.evaluate(()=>renderer.prepareMarkup());
  const prose = page.locator('.prose');
  const render = (message, stream=false) => prose.evaluate((el,[m,s]) =>
    window.renderer.renderMessage(el,m,s), [message,stream]);

  await t.test('streaming stays inert, and ordinary answers acquire no decorations', async () => {
    await render(answer,true);
    assert.equal(await prose.locator('p.plain').textContent(),markdown);
    assert.equal(await prose.locator('button,pre,a,img').count(),0);
    await render({content:'A simple reply.'});
    assert.equal((await prose.textContent()).trim(),'A simple reply.');
    assert.equal(await prose.locator('button').count(),0);
  });

  await t.test('only final assistant prose links verified markers, including repeated markers',async () => {
    const url = 'https://docs.test/read?q=1&x=3';
    const m = {role:'assistant',content:'See [1] [2][2] and [3], [0], [99].\n\n' +
        '\x60code [2]\x60 and [text [2]](https://other.test/)\n\n~~~\n[2]\n~~~',
      sources:[{document:['file','doc','unsafe'],metadata:[
        {source:'file-id'}, {source:url, url}, {source:'javascript:alert(1)'}]}]};
    await render(m,true);
    assert.equal(await prose.locator('a').count(),0);
    await render({...m, role:'user'});
    assert.equal(await prose.locator('a').count(),0);
    await render(m);
    const links = prose.locator('a');
    assert.deepEqual(await links.evaluateAll(items => items.map(item=>item.href)),[url,url,'https://other.test/']);
    assert.equal(await links.first().getAttribute('target'),'_blank');
    assert.match(await links.first().getAttribute('rel'),/noopener noreferrer nofollow/);
    assert.match(await links.first().getAttribute('aria-label'),/docs\.test/);
    assert.equal(await prose.locator('code a, a a').count(),0);
    assert.match(await prose.textContent(),/See \[1\] \[2\]\[2\] and \[3\], \[0\], \[99\]/);
    assert.equal(await page.evaluate(m=>renderer.visibleText(m),m),m.content);
    await render({role:'assistant',content:'No retained source [2]'});
    assert.equal(await prose.locator('a').count(),0);
    assert.deepEqual(requests,[]);
  });

  await t.test('copy action sends exactly the code and gives accessible feedback', async () => {
    await page.evaluate(() => Object.defineProperty(navigator,'clipboard',{
      configurable:true, value:{writeText:async text => { window.copied=text; }}
    }));
    await render(answer);
    assert.equal(await prose.locator('.codeLanguage').textContent(),'Python');
    assert.doesNotMatch(await prose.textContent(),/hidden|title=demo/);
    const copy = prose.getByRole('button',{name:'Copy Python code'});
    await copy.click();
    assert.equal(await page.evaluate(() => window.copied),'  print("<test>&")\n\tpass');
    assert.equal(await copy.textContent(),'Copied');
    assert.match(await prose.getByRole('status').textContent(),/copied/);
    assert.equal(await page.evaluate(m => renderer.visibleText(m),answer), markdown);
    await page.evaluate(() => {navigator.clipboard.writeText=async () => {throw Error('denied');};});
    await copy.click();
    assert.equal(await copy.textContent(),'Copy manually');
    assert.equal(await page.evaluate(() => window.getSelection().toString()),'  print("<test>&")\n\tpass');
  });

  await t.test('raw HTML, untrusted fence metadata and remote images stay inert',async () => {
    await render({content:'~~~bad"><img\n<script>bad()</script>\n~~~\n\n<img src="https://invalid.test/x">\n\n![tracking](https://invalid.test/x) [bad](javascript:bad()) [safe](https://example.test/)'});
    assert.equal(await prose.locator('.codeLanguage').textContent(),'Code');
    assert.equal(await prose.locator('img,script,iframe').count(),0);
    assert.equal(await prose.locator('a').count(),1);
    assert.match(await prose.locator('a').getAttribute('rel'),/noreferrer/);
    assert.deepEqual(requests,[]);
  });

  await t.test('wide code and tables scroll locally, in both palettes', async () => {
    const col = 'Measurement'.repeat(3);
    await render({content:'| First | Second | Third |\n|---|---|---|\n| '+col+' | '+col+' | '+col+' |\n\n~~~\n'+'x'.repeat(200)+'\n~~~'});
    for (const dark of [false,true]) {
      await page.locator('.phone').evaluate((el,on) => el.classList.toggle('night',on),dark);
      assert.equal(await prose.getByRole('region').count(),2);
      assert.ok(await prose.getByRole('region').evaluateAll(nodes => nodes.every(node => {
        node.scrollLeft=40;
        return node.tabIndex===0 && node.scrollLeft>0 && node.getBoundingClientRect().right<=innerWidth;
      })));
      assert.ok(await page.locator('.feed').evaluate(el => el.scrollWidth <= el.clientWidth));
      const wrap=prose.getByRole('button',{name:'Wrap lines'});
      await wrap.click();
      assert.equal(await wrap.getAttribute('aria-pressed'),'true');
      assert.ok(await prose.locator('pre').evaluate(el=>el.scrollWidth<=el.clientWidth));
      assert.equal(await prose.locator('pre code').textContent(),'x'.repeat(200));
      await wrap.click();
    }
  });
});
