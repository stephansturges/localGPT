// Relative URLs let Open WebUI and the phone client share one origin.
import {build} from 'esbuild';
import {copyFileSync, mkdirSync, writeFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';

const record = {};
const target = ['safari16', 'chrome110'];
mkdirSync('dist', {recursive:true});

async function emit(file, format, define={}) {
  const {outputFiles:[output]} = await build({
    entryPoints:[file], bundle:true, platform:'browser', write:false, target, minify:true,
    legalComments:'inline', external:['./lg-phone-*.js'], format, define
  });
  const hash=createHash('sha256').update(output.contents).digest('hex');
  const name='lg-phone-'+hash.slice(0,16)+'.'+file.split('.').pop();
  writeFileSync('dist/'+name,output.contents);
  record[file]={name,hash};
  return './'+name;
}

const useASR=Boolean(process.env.TINYASR_DIR);
let worker='', license='';
if (useASR) {
  const assets=JSON.parse(execFileSync('python3',['pack_asr.py', process.env.TINYASR_DIR], {encoding:'utf8'}));
  worker=await emit('tiny-worker.js','iife',{__ASR_ASSETS__:JSON.stringify(assets)});
  license='<link rel="license" href="./'+assets.notice.name+'">';
}
const css=await emit('mobile.css');
const formatter=await emit('formatter.js','esm');
const socket=await emit('socket.js','esm');
const research=await emit('research.js','esm',{__LOCALGPT_FORMATTER__:JSON.stringify(formatter)});
const researchCSS=await emit('research.css');
const app=await emit('mobile.js','iife',{
  __ASR_ENABLED__:JSON.stringify(useASR),
  __ASR_WORKER__:JSON.stringify(worker),
  __LOCALGPT_FORMATTER__:JSON.stringify(formatter),
  __LOCALGPT_SOCKET__:JSON.stringify(socket),
  __RESEARCH_JS__:JSON.stringify(research),
  __RESEARCH_CSS__:JSON.stringify(researchCSS)
});

copyFileSync('THIRD-PARTY-NOTICES.txt','dist/THIRD-PARTY-NOTICES.txt');
writeFileSync('dist/release.json', JSON.stringify(record,null,2)+'\n');
writeFileSync('dist/index.html', [
  '<!doctype html>', '<html lang="en">', '<head>',
  '<meta charset="UTF-8">',
  '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
  '<meta name="theme-color" content="#fafbfc">',
  '<meta name="referrer" content="no-referrer">',
  '<title>localGPT</title>',
  '<link rel="license" href="./THIRD-PARTY-NOTICES.txt">',
  license,
  '<link rel="stylesheet" href="'+css+'">',
  '<script defer src="'+app+'"></script>',
  '</head>',
  '<body><p>Opening localGPT… <a href="/">Open the full app</a></p></body>',
  '</html>', ''
].join('\n'));
console.log('Built dist/index.html with '+(useASR?'server and on-device':'server')+' recognition.');
