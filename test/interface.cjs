/* Optional DOM integration test. Run against a fresh server with Node 22+ and jsdom. */
const {JSDOM}=require('jsdom');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const host=process.env.STUDIO_URL||'http://127.0.0.1:8765';
const sleep=ms=>new Promise(done=>setTimeout(done,ms));
async function until(test,message) {
  for(let i=0;i<1800;i++) {if(test())return;await sleep(50);}
  throw new Error('Timed out: '+message);
}
(async()=>{
  const dom=new JSDOM(await (await fetch(host)).text(),{url:host,runScripts:'outside-only'});
  const w=dom.window;
  const el=id=>w.document.getElementById(id);
  const errors=[];
  w.addEventListener('error',e=>errors.push(e.message));
  w.fetch=(p,options)=>fetch(new URL(p,host),options);
  w.HTMLMediaElement.prototype.load=w.HTMLMediaElement.prototype.pause=()=>{};
  w.HTMLImageElement.prototype.decode=async function() {
    const res=await fetch(this.src);
    assert(res.ok);
    assert((await res.arrayBuffer()).byteLength>0);
  };
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;};
  w.eval(await (await fetch(host+'/studio.js')).text());
  await until(()=>el('after').src.includes('/api/jobs/'),'sample preview');
  assert.equal(el('size').textContent,'3172 × 1984 px');
  el('more').click();
  assert.equal(el('zoom').textContent,'150%');
  el('zoom').click();
  el('handle').dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight'}));
  assert.equal(el('handle').getAttribute('aria-valuenow'),'52');
  el('scales').querySelector('[data-scale="5"]').click();
  assert.equal(el('size').textContent,'7930 × 4960 px');
  el('reset').click();
  el('setup').click();
  assert(el('dialog').open);
  el('close').click();
  el('autoPreview').click();
  el('openLocal').click();
  if(!el('mountPicker').hidden){
    const sampleButton=()=>Array.from(el('inputEntries').children).find(node=>node.textContent==='alpine.png');
    await until(()=>sampleButton(),'mounted inputs (mount public/ as inputs for this test)');
    sampleButton().click();
  }else{
    el('diskPath').value=path.resolve(__dirname,'../public/alpine.png');
    el('diskForm').dispatchEvent(new w.Event('submit',{cancelable:true}));
  }
  await until(()=>!el('dialog').open||!el('fileError').hidden,'local file');
  assert.equal(el('sample').textContent,'Local file');
  assert(el('meta').textContent.includes('1586'));
  if(el('engine').value==='nr'){
    el('presets').querySelector('[data-name=Extreme]').click();
    assert.equal(el('passes').value,'5');
    el('passes').value=30;
    el('passes').dispatchEvent(new w.Event('input'));
    el('editStack').click();
    assert.equal(el('passList').children.length,30);
    el('passList').lastChild.click();
    el('custom').click();
    el('edit_toneNum').value='185';
    el('edit_toneNum').dispatchEvent(new w.Event('change'));
    el('manage').click();
    el('presetName').value='Thirty';
    el('presetForm').dispatchEvent(new w.Event('submit',{cancelable:true}));
    el('close').click();
    el('reset').click();
    el('manage').click();
    el('presetList').querySelector('button').click();
    el('editStack').click();
    el('passList').lastChild.click();
    assert(el('custom').checked);
    assert.equal(el('edit_tone').value,'185');
    el('reset').click();
  }
  const sample=fs.readFileSync(path.resolve(__dirname,'../public/alpine.png'));
  el('openLocal').click();
  el('close').click();
  const drop=new w.Event('drop');
  drop.dataTransfer={files:[new w.File([sample],'My studio image.png',{type:'image/png'})]};
  w.dispatchEvent(drop);
  await until(()=>el('name').textContent==='My studio image.png'||!el('error').hidden,'drop');
  assert(el('error').hidden, el('error').textContent);
  assert.equal(el('name').textContent,'My studio image.png');
  el('sharpness').value='70';
  el('sharpness').dispatchEvent(new w.Event('input'));
  assert.equal(el('sharpnessNum').value,'70');
  el('format').value='jpg';
  el('format').dispatchEvent(new w.Event('change'));
  assert(!el('qualityRow').hidden);
  el('run').click();
  await until(()=>!el('save').hidden||!el('error').hidden,'render');
  assert(el('error').hidden, el('error').textContent);
  const download=await fetch(el('save').href);
  assert.equal(download.headers.get('content-type'),'image/jpeg');
  assert((await download.arrayBuffer()).byteLength>2000);
  el('history').click();
  assert(el('contents').querySelector('.entry'));
  el('contents').querySelector('.entry button').click();
  assert(!el('dialog').open);
  assert.equal(el('format').value,'jpg');
  assert(!el('save').hidden);
  if(process.env.STUDIO_CLIP){
    el('openLocal').click();
    el('diskPath').value=el('mountPicker').hidden?path.resolve(process.env.STUDIO_CLIP):process.env.STUDIO_CLIP;
    el('diskForm').dispatchEvent(new w.Event('submit',{cancelable:true}));
    await until(()=>!el('dialog').open||!el('fileError').hidden,'local clip');
    el('outputLink').click();
    assert(!el('clipRange').hidden);
    el('testClip').click();
    assert.equal(el('length').value,'5');
    el('fullClip').click();
    el('start').value='0.25';
    el('length').value='0.5';
    el('length').dispatchEvent(new w.Event('change'));
    el('run').click();
    await until(()=>!el('save').hidden||!el('error').hidden,'clip');
    assert(el('error').hidden,el('error').textContent);
    assert(!el('watch').hidden);
    assert(!el('player').hasAttribute('src'));
    assert(el('before').src.endsWith('/original'));
    assert(el('after').src.endsWith('/frame'));
    w.HTMLMediaElement.prototype.play=async()=>{};
    el('watch').click();
    assert(el('player').src.endsWith('/output'));
  }
  assert.deepEqual(errors,[]);
  console.log('Sample, zoom, split, scale, local path, available presets, upload, settings, export, download and history passed.');
  dom.window.close();
})().catch(error=>{console.error(error);process.exitCode=1;});
