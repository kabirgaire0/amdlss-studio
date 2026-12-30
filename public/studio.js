'use strict';
const $ = id => document.getElementById(id);
const icons = {
  folder:'M3 6q0-2 2-2h5l2 3h7q2 0 2 2v9q0 2-2 2H5q-2 0-2-2z M3 10h18',
  clock:'M3 4v5h5 M3.4 9a9 9 0 1 1 .7 8 M12 7v5l3 2',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 5 2.2c-1 .8-2 1.1-2 2.3 M12 17h.01',
  image:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2 M3 17l5-5 4 4 3-3 6 6 M16 7a1.5 1.5 0 1 0 .1 0',
  film:'M4 3h16q2 0 2 2v14q0 2-2 2H4q-2 0-2-2V5q0-2 2-2 M7 3v18 M17 3v18 M2 8h5 M17 8h5 M2 16h5 M17 16h5 M7 12h10',
  upload:'M12 16V3 M7 8l5-5 5 5 M3 15v4q0 2 2 2h14q2 0 2-2v-4',
  download:'M12 3v13 M7 11l5 5 5-5 M3 16v3q0 2 2 2h14q2 0 2-2v-3',
  splitArrows:'M8 8l-4 4 4 4 M16 8l4 4-4 4',
  photo:'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2 M3 16l5-5 4 4 3-3 6 6 M15 8h.1',
  split:'M9 4H5q-2 0-2 2v12q0 2 2 2h4 M15 4h4q2 0 2 2v12q0 2-2 2h-4 M12 2v20',
  sparkles:'M10 4C9 10 8 11 2 12c6 1 7 2 8 8 1-6 2-7 8-8-6-1-7-2-8-8z M19 2v6 M16 5h6 M19 16v5 M16.5 18.5h5',
  minus:'M5 12h14',plus:'M5 12h14 M12 5v14',x:'M6 6l12 12 M18 6 6 18',
  expand:'M3 9V4a1 1 0 0 1 1-1h5 M15 3h5q1 0 1 1v5 M21 15v5q0 1-1 1h-5 M9 21H4q-1 0-1-1v-5',
  drop:'M9 3H5q-2 0-2 2v4 M15 3h4q2 0 2 2v4 M3 15v4q0 2 2 2h4 M21 15v4q0 2-2 2h-4 M8 12l4 4 4-4 M12 6v10',
  settings:'M3 6h3 M10 6h11 M3 12h11 M18 12h3 M3 18h4 M11 18h10 M10 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M18 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M11 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  reset:'M3 4v6h6 M3 10a9 9 0 1 1 1 7',
  cpu:'M6 5h12q1 0 1 1v12q0 1-1 1H6q-1 0-1-1V6q0-1 1-1 M9 9h6v6H9z M9 2v3 M15 2v3 M9 19v3 M15 19v3 M2 9h3 M2 15h3 M19 9h3 M19 15h3',
  file:'M6 3h8l5 5v12q0 1-1 1H6q-1 0-1-1V4q0-1 1-1 M14 3v6h5 M9 13h6 M9 17h4',
  down:'M6 9l6 6 6-6', arrow:'M6 18 18 6 M7 6h11v11',play:'M6 4l14 8-14 8z'
};
const icon = name => '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+icons[name]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));

const controls={};
let style=0, overrides={}, editPass=1, panel='neural', activePreset='Default', dirty=false;
const mainRanges=[
  ['intensity','Intensity',80,0,200,'Overall strength of the neural edit.'],
  ['tone','Local tone',100,0,200,'Broad lighting and shadow changes.'],
  ['structure','Local structure',100,0,200,'Texture, surfaces and fine contrast.']
];
const skinOptions=[
  ['mask','Automatic skin mask',true],['linkSkin','Match local structure',true],
  ['skin','Skin structure',100,0,200,'Independent structure in skin regions.']
];
const groups={
  network:mainRanges,
  styleOptions:[...skinOptions,['grade','Style grading',true],['accelerate','Accelerated grading',true]],
  motion:[['temporal','Estimate motion',false],['preHistory','Use previous frame as input',true],
    ['history','History strength',80,0,100,'Blend with motion-compensated output.'],
    ['halfHistory','Half precision history',true],['detectCuts','Reset on scene cuts',true],
    ['cut','Cut threshold',28,1,100,'Lower values reset history on smaller changes.'],
    ['varyNoise','Vary noise each frame',false]],
  repeat:[['repeatTone','Repeat local tone',true],['retention','Intensity retained per pass',100,0,100,
    'At 50%, each subsequent pass uses half the previous intensity.']],
  perPass:[...mainRanges,...skinOptions],
  blend:[['mix','Final mix',100,0,100],['light','Luminance transfer',100,0,200],
    ['colour','Color transfer',100,0,400],['protect','Highlight guard',false],
    ['guard','Max brightness ratio',200,100,800,'200% limits luma changes to a factor of two.']],
  basic:[['sharpness','Sharpness',45,0,100],['denoise','Noise reduction',10,0,100],
    ['contrast','Contrast',0,-80,100],['brightness','Brightness',0,-50,50],['saturation','Saturation',100,0,250],
    ['gamma','Gamma',100,20,300],['hue','Hue',0,-180,180]],
  workingControls:[['sourceSize','Base on input resolution',false],
    ['working','Working scale',100,25,200,'Adjust the size fed to the network independently of the final output.'],
    ['fullPreview','Full model resolution in preview',false]],
  qualityRow:[['quality','Export quality',92,1,100]],
  audioRow:[['audio','Keep audio',true]]
};
const passKeys=['style',...groups.perPass.map(r=>r[0])];
function fillTrack(el) {
  el.style.setProperty('--val',(Number(el.value)-el.min)/(el.max-el.min)*100+'%');
}
function set(id,v) {
  const el=$(id);
  if(el.type==='checkbox')el.checked=v;
  else {el.value=v; $(id+'Num').value=el.value;fillTrack(el);}
}
function get(id) {return $(id).type==='checkbox'?$(id).checked:Number($(id).value);}
for(const [group,rows] of Object.entries(groups)) for(const [key,title,value,min,max,hint] of rows) {
  const override=group==='perPass', id=override?'edit_'+key:key;
  if(!override) controls[id]=value;
  const toggle=typeof value==='boolean', div=document.createElement('div');
  div.className=toggle?'toggleRow':'range';
  div.id=id+'RowControl';
  if(hint)div.title=hint;
  div.innerHTML=toggle?'<label class="switch">'+title+'<input type="checkbox" id="'+id+'"></label>':
    '<div class="row"><label for="'+id+'">'+title+'</label><div class="numeric"><input type="number" id="'+id+'Num" aria-label="'+title+' value" min="'+min+'" max="'+max+'"><span>'+(key==='hue'?'°':'%')+'</span></div></div>'+
    '<input type="range" id="'+id+'" min="'+min+'" max="'+max+'">';
  $(group).append(div);set(id,value);
  const update=()=>{
    if(!toggle)set(id,get(id));
    if(override)overrides[editPass][key]=get(id);
    changed();
  };
  $(id).oninput=update;
  if(!toggle){
    $(id+'Num').onchange=e=>{set(id,Math.max(min,Math.min(max,Math.round(Number(e.target.value)))));update();};
    $(id).ondblclick=()=>{set(id,value);update();};
  }
}
const looks={
  Default:['Balanced single pass with the original studio settings.',{}],
  Portrait:['Natural light with independent, softer skin detail.',{style:1,intensity:95,structure:115,linkSkin:false,skin:40,sharpness:24}],
  Cinematic:['Two passes with a cinematic grade and gentler second pass.',{style:2,passes:2,intensity:110,retention:55,repeatTone:false,mix:87,contrast:6}],
  Relight:['Stronger light and shadow changes with restrained texture.',{passes:2,intensity:150,tone:180,structure:75,retention:65,colour:85,guard:250}],
  Extreme:['Five high-strength passes. Expect stylized detail and possible distortion.',{style:2,passes:5,intensity:170,tone:145,structure:165,retention:88,sharpness:20}]
};
for(const [name,[description,values]] of Object.entries(looks)){
  const button=document.createElement('button');
  button.textContent=name;button.title=description;button.dataset.name=name;
  button.onclick=()=>applySettings({...values,engine:'nr',model:$('model').value,scale,format:$('format').value,audio:get('audio')},name);
  $('presets').append(button);
}

let src, studio, scale=2, busy=false, job=null, previewTask=null, timer, current=null;
let zoom=1, split=50, x=0, y=0, gesture=null;
const stage=$('stage');
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const bytes=n=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n<1048576?Math.max(1,Math.round(n/1024))+' KB':(n/1048576).toFixed(1)+' MB';
const dims=(w,h)=>w+' × '+h;
const duration=s=>Math.floor(s/60)+':'+String(Math.floor(s)%60).padStart(2,'0');
const url=j=>'/api/jobs/'+j.id+'/output';
const engineNames={nr:'DLSSNR-AMD',amf:'AMD Video SR 1.1',lanczos:'Lanczos + CAS'};
function describe(o){
  if(o.engine!=='nr')return engineNames[o.engine];
  return (o.model==='silver'?'Silver':'Small FP8')+' · '+o.passes+(o.passes===1?' pass':' passes');
}
const clamp=(n,a,b)=>Math.min(b,Math.max(n,a));
function error(message='') {
  $('error').textContent=message;
  $('error').hidden=!message;
}
async function api(path,body,method=body?'POST':'GET') {
  const response=await fetch('/api/'+path,{method,headers:{'X-FrameLift':'1','Content-Type':'application/json'},
    body:body?JSON.stringify(body):undefined});
  const result=await response.json();
  if(!response.ok) throw new Error(result.error || 'Request failed.');
  return result;
}
function pressed(group, prop, value) {
  for(const button of $(group).children) button.setAttribute('aria-pressed',button.dataset[prop]===String(value));
}
function settings() {
  const passes=Number($('passSlider').value);
  const o={engine:$('engine').value,scale,format:$('format').value,model:$('model').value,
    start:src.video?get('start'):0,length:src.video?get('length'):0,
    filter:$('filter').value,passes,style,difference:$('difference').checked,
    overrides:Object.fromEntries(Object.entries(overrides).filter(([i])=>Number(i)<=passes)),
    ...Object.fromEntries(Object.keys(controls).map(id=>[id,get(id)]))};
  if(!o.protect)o.guard=0;
  delete o.protect;
  return o;
}
function effective(o,i){
  return {...o,intensity:Math.round(o.intensity*(o.retention/100)**(i-1)),
    tone:i>1&&!o.repeatTone?0:o.tone,...o.overrides[i]};
}
function changePanel(id){
  panel=id;
  for(const item of $('sections').children)item.hidden=item.id!==panel;
  pressed('panels','panel',panel);
  $('sections').scrollTop=0;
}
function showEditor(o){
  editPass=clamp(editPass,1,o.passes);
  const pass=effective(o,editPass), custom=!!overrides[editPass];
  $('stackCount').textContent=o.passes+' neural pass'+(o.passes===1?'':'es');
  $('passTitle').textContent='Pass '+editPass;
  $('passDescription').textContent=editPass===1?'Edit the base settings on the Neural tab.':custom?'Independent settings for this pass.':'Following the base settings and repeat controls.';
  $('customRow').hidden=editPass===1;
  $('custom').checked=custom;
  $('overrideControls').disabled=!custom;
  $('clearOverrides').disabled=!Object.keys(overrides).length;
  $('repeat').hidden=o.passes===1;
  $('passList').replaceChildren();
  for(let i=1;i<=o.passes;i++){
    const button=document.createElement('button');
    button.textContent=i;button.className=overrides[i]?'custom':'';
    button.setAttribute('aria-pressed',i===editPass);
    button.title='Pass '+i+' · '+effective(o,i).intensity+'% intensity';
    button.onclick=()=>{editPass=i;showEditor(settings());};
    $('passList').append(button);
  }
  $('overrideStyle').value=pass.style;
  for(const [key] of groups.perPass)set('edit_'+key,pass[key]);
  $('edit_linkSkinRowControl').hidden=!pass.mask;
  $('edit_skinRowControl').hidden=!pass.mask||pass.linkSkin;
}
function passes(n){
  const count=clamp(Math.round(Number(n)||1),1,30);
  $('passes').value=$('passSlider').value=count;
  fillTrack($('passSlider'));
}
function updateNeural(o){
  pressed('styleChoice','style',o.style);
  pressed('presets','name',activePreset);
  $('presetInfo').textContent=looks[activePreset]?.[0]||'Custom settings · '+describe(o);
  $('nrNote').textContent=describe(o)+' · '+['Standard','Natural','Cinematic'][o.style];
  $('passLess').disabled=o.passes===1;
  $('passMore').disabled=o.passes===30;
  $('passHint').textContent=o.passes>4?'High cost · detail can distort':'1–30 passes per frame';
  $('passHint').classList.toggle('warn',o.passes>4);
  $('linkSkinRowControl').hidden=!o.mask;
  $('skinRowControl').hidden=!o.mask||o.linkSkin;
  const grading=o.style||Object.values(o.overrides).some(p=>p.style);
  $('gradeRowControl').hidden=!grading;
  $('accelerateRowControl').hidden=!grading||!o.grade;
  $('guardRowControl').hidden=!get('protect');
  $('videoGroup').hidden=!src.video;
  for(const id of ['history','halfHistory','preHistory','detectCuts','cut'])
    $(id+'RowControl').hidden=!o.temporal||(id==='cut'&&!o.detectCuts);
  const factor=(o.sourceSize?1:scale)*o.working/100;
  const capped=Math.min(factor,3840/Math.max(src.width,src.height));
  const size=n=>Math.max(256,Math.ceil(Math.round(n*capped)/32)*32);
  $('workSize').textContent='Model input ≈ '+dims(size(src.width),size(src.height))+' px. The neural stage runs at up to 3,840 px per side. Output scale is separate.';
  showEditor(o);
}
function refresh() {
  const nr=$('engine').value==='nr';
  for(const el of [$('nrNote'),$('looks'),$('diffRow'),$('blendGroup'),$('workGroup'),...$('panels').querySelectorAll('button[data-panel=neural],button[data-panel=stack]')])el.hidden=!nr;
  $('filterRow').hidden=$('engine').value==='amf';
  if(!nr&&(panel==='neural'||panel==='stack'))changePanel('finish');
  $('qualityRow').hidden=$('format').value==='png';
  pressed('scales','scale',scale);
  $('controls').disabled=$('reset').disabled=$('upload').disabled=$('history').disabled=$('openLocal').disabled=busy;
  for(const button of document.querySelectorAll('#scales button,#looks button,#outputLink,#update,#autoPreview,#difference'))button.disabled=busy;
  $('progress').hidden=!busy;
  $('run').hidden=busy || !!current;
  $('save').hidden=$('saveLocal').hidden=$('saved').hidden=!current;
  $('update').disabled=busy||!!current;
  if(!src) return;
  const opts=settings();
  if(nr)updateNeural(opts);
  $('audioRow').hidden=!src.video||!src.audio;
  $('clipRange').hidden=!src.video;
  if(src.video){
    const remaining=Math.max(0,src.duration-opts.start);
    const len=Math.min(remaining,opts.length||remaining);
    $('clipNote').textContent='Rendering '+Number(len.toFixed(2))+' s. Set length to 0 to render through the end.';
  }
  $('outputLink').textContent=opts.format.toUpperCase()+' ›';
  const edge=n=>src.video?Math.ceil(n*scale/2)*2:n*scale;
  const w=edge(src.width),h=edge(src.height);
  $('size').textContent=dims(w,h)+' px';
  $('run').disabled=false;
  $('run').querySelector('span').textContent=src.video&&(opts.start||opts.length)?'Render clip':
    (scale===1?'Enhance ':'Upscale ')+(src.video?'video':'image');
}
function showSource(source,options) {
  cancelPreview();
  src=source;
  $('start').value=options?.start??0;
  $('length').value=options?.length??0;
  current=null;
  error();
  $('fileIcon').innerHTML=icon(src.video?'film':'image');
  $('name').textContent=src.name;
  $('sample').hidden=src.id!=='sample'&&!src.local;
  $('sample').textContent=src.local?'Local file':'Sample';
  $('meta').textContent=[dims(src.width,src.height)+' px',bytes(src.bytes),...(src.video?[duration(src.duration)]:[])].join('  ·  ');
  $('before').src=$('after').src='/api/original/'+src.id;
  $('format').replaceChildren(...(src.video?['mp4','webm']:['png','jpg','webp']).map(ext=>
    new Option(({mp4:'MP4 · H.264',webm:'WebM · VP9',jpg:'JPEG',webp:'WebP'})[ext] || 'PNG',ext)));
  setZoom(1);setSplit(50);mode('split');
  applySettings(options,options?'':'Default');
}
function applySettings(options={},preset='') {
  scale=options.scale??2;
  $('engine').value=options.engine??(studio.nr?'nr':studio.amf?'amf':'lanczos');
  $('format').value=options.format??(src.video?'mp4':'png');
  $('model').value=options.model??'small';
  $('filter').value=options.filter??'lanczos';
  style=options.style??0;overrides=JSON.parse(JSON.stringify(options.overrides??{}));
  editPass=(options.passes??1)>1?2:1;
  passes(options.passes??1);
  for(const [id,value] of Object.entries(controls))set(id,options[id]??value);
  set('protect',!!options.guard);
  if(!options.guard)set('guard',200);
  $('difference').checked=false;
  changePanel($('engine').value==='nr'?'neural':'finish');
  changed(0,preset);
}
function showOriginal(result){
  if(result.originalUnavailable){
    mode('after');
    error('The original comparison frame is unavailable at this time. The processed frame is shown.');
  }else{
    const path=result.settings.start?'/api/jobs/'+result.id+'/original':'/api/original/'+src.id;
    if($('before').getAttribute('src')!==path)$('before').src=path;
  }
}
function changed(delay=400,preset='') {
  if(!src) return;
  activePreset=preset;
  $('engine').dataset.last=$('engine').value;
  cancelPreview();
  current=null;
  $('watch').hidden=true;
  if(stage.dataset.mode==='video') mode('split');
  $('player').removeAttribute('src');
  $('player').load();
  dirty=true;
  $('viewLabel').textContent='Preview pending';
  error();refresh();
  if($('autoPreview').checked) timer=setTimeout(preview,delay);
}
function cancelPreview() {
  clearTimeout(timer);
  if(previewTask) {
    previewTask.stopped=true;
    if(previewTask.id) api('jobs/'+previewTask.id,null,'DELETE').catch(()=>{});
    previewTask=null;
  }
  $('previewWait').hidden=true;
}
async function poll(task,preview=false,active=null) {
  let result=active||await api('jobs',{source:src.id,settings:settings(),preview,autoSave:!preview&&$('autoSave').checked});
  task.id=result.id;
  while(['queued','running','finishing'].includes(result.state)) {
    if(task.stopped) {
      await api('jobs/'+task.id,null,'DELETE');
      return;
    }
    if(!preview) {
      $('cancel').disabled=result.state==='finishing';
      loading(({queued:'Queued…',finishing:'Saving…'})[result.state]||'Processing…',result.percent);
    }
    await wait(preview?130:350);
    result=await api('jobs/'+task.id);
  }
  if(result.state!=='done') throw new Error(result.error||'Render stopped.');
  return result;
}
async function preview() {
  if(busy||!src||current)return;
  cancelPreview();
  const task=previewTask={};
  const delay=setTimeout(()=>{if(task===previewTask)$('previewWait').hidden=false;},450);
  try {
    const result=await poll(task,true);
    if(task!==previewTask||!result) return;
    const image=new Image();
    image.src=url(result);
    await image.decode();
    if(task===previewTask) {
      showOriginal(result);
      $('after').src=image.src;dirty=false;
      $('viewLabel').textContent=result.settings.difference&&result.settings.engine==='nr'?'Changes ×4':src.video?'Frame preview':'Preview';
    }
  } catch(e) {
    if(!task.stopped) { error(e.message); $('viewLabel').textContent='Preview unavailable'; }
  } finally {
    clearTimeout(delay);
    if(task===previewTask) {previewTask=null;$('previewWait').hidden=true;}
  }
}
function loading(label,percent=0) {
  $('status').textContent=label+(percent?' '+percent+'%':'');
  const bar=document.querySelector('progress');
  if(percent) bar.value=percent;
  else bar.removeAttribute('value');
}
function showResult(result) {
  cancelPreview();
  current=result;
  $('save').href=url(result)+'?download';
  $('save').querySelector('span').textContent='Download '+result.settings.format.toUpperCase();
  $('saved').textContent=result.savedName?'Saved to exports/'+result.savedName:
    result.saveError||bytes(result.bytes)+' · '+describe(result.settings);
  $('saveLocal').disabled=!!result.savedName;
  $('difference').checked=false;
  $('viewLabel').textContent=result.settings.scale+'× output';
  if(result.frameUnavailable){
    error('Export complete. The comparison frame is unavailable. Save the full result below.');
    $('viewLabel').textContent='Frame unavailable';
  }else $('after').src='/api/jobs/'+result.id+'/frame';
  if(src.video) {
    $('watch').hidden=false;
    $('player').preload='none';
  }
  mode(result.frameUnavailable?'before':'split');
  showOriginal(result);
  refresh();
}
async function runExport(active=null){
  if(busy||!src) return;
  cancelPreview();error();busy=true;job={};refresh();loading('Preparing…');
  try {
    const result=await poll(job,false,active);
    if(result&&!job.stopped) {
      showResult(result);
      studio.history.unshift(result);
      studio.history=studio.history.slice(0,12);count();
    }
  } catch(e){if(!job.stopped)error(e.message);}
  finally {
    busy=false;job=null;$('cancel').disabled=false;refresh();
    if(!current&&$('autoPreview').checked&&$('error').hidden)preview();
  }
}
$('run').onclick=()=>runExport();
$('cancel').onclick=()=>{
  if(!job) return;
  job.stopped=true;
  if(job.xhr)job.xhr.abort();
  if(job.id)api('jobs/'+job.id,null,'DELETE').catch(()=>{});
  loading('Cancelling…');
};
function sendFile(file) {
  return new Promise((resolve,reject)=>{
    const xhr=job.xhr=new XMLHttpRequest();
    xhr.open('POST','/api/upload?name='+encodeURIComponent(file.name));
    xhr.setRequestHeader('X-FrameLift','1');
    xhr.responseType='json';
    xhr.upload.onprogress=e=>e.loaded===e.total?loading('Reading file…'):loading('Uploading…',Math.round(e.loaded/e.total*100));
    xhr.onload=()=>xhr.status===201?resolve(xhr.response):reject(new Error(xhr.response?.error||'Upload failed.'));
    xhr.onerror=()=>reject(new Error('Upload failed. Check that the server is running.'));
    xhr.onabort=()=>reject(new Error('Upload cancelled.'));
    xhr.send(file);
  });
}
async function upload(file,localBody) {
  if((!file&&!localBody)||busy||!studio)return;
  const old=settings(), previous=current;
  cancelPreview();busy=true;current=null;job={};error();refresh();loading('Opening file…');
  const picker=localBody&&$('browse'), warning=localBody&&$('fileError');
  function pickerBusy(value){
    if(!picker)return;
    if(value)warning.textContent='';
    warning.hidden=true;
    picker.disabled=$('diskForm').querySelector('button').disabled=$('diskPath').disabled=value;
    picker.textContent=value?(localBody.browse?'Waiting for file selection…':'Reading from disk…'):
      studio.mounted?'Refresh folder':'Browse this computer';
    for(const button of $('mountPicker').querySelectorAll('button'))button.disabled=value;
  }
  pickerBusy(true);
  try {
    const source=await (localBody?api('local',localBody):sendFile(file));
    if(source.cancelled||job.stopped){current=previous;return;}
    if(picker&&$('dialog').open)$('dialog').close();
    delete old.start;delete old.length;
    if(source.video!==src.video) delete old.format;
    showSource(source,old);
  } catch(e) {
    current=previous;
    if(!job.stopped){
      if(warning&&$('dialog').open)warning.textContent=e.message;
      else error(e.message);
    }
  } finally {
    busy=false;job=null;refresh();
    if(picker&&picker===$('browse')){
      pickerBusy(false);
      warning.hidden=!warning.textContent;
    }
    if(!current&&dirty&&$('autoPreview').checked&&!previewTask&&$('error').hidden){clearTimeout(timer);timer=setTimeout(preview,0);}
  }
}
function browseInputs(){
  const box=$('inputEntries'), warning=$('fileError');
  $('mountPicker').hidden=false;
  $('localIntro').textContent='Choose a file from the shared inputs folder. Docker reads the original directly from disk.';
  $('browse').textContent='Refresh folder';
  $('diskLabel').textContent='Or enter a path inside inputs';
  $('diskPath').placeholder='videos/clip.mp4';
  let folder='',offset=0;
  async function list(path,page=0){
    if(busy||$('browse').disabled)return;
    warning.hidden=true;
    $('browse').disabled=true;
    try{
      const data=await api('local',{browse:true,folder:path,offset:page});
      if($('inputEntries')!==box)return;
      folder=path;offset=page;
      $('folderName').textContent='/inputs/'+path;
      $('upFolder').hidden=!path;
      $('prevFolder').hidden=!page;
      $('nextFolder').hidden=!data.more;
      box.replaceChildren();
      if(!data.entries.length){
        const empty=document.createElement('p');
        empty.textContent='No supported files here. Add media to the shared folder and refresh.';
        box.append(empty);
      }
      for(const item of data.entries){
        const button=document.createElement('button');
        button.innerHTML=icon(item.directory?'folder':'file');
        button.append(document.createTextNode(item.name));
        const child=path?path+'/'+item.name:item.name;
        button.onclick=()=>item.directory?list(child):upload(null,{path:child});
        box.append(button);
      }
      box.scrollTop=0;
    }catch(e){warning.textContent=e.message;warning.hidden=false;}
    finally{if($('inputEntries')===box)$('browse').disabled=false;}
  }
  $('upFolder').onclick=()=>list(folder.split('/').slice(0,-1).join('/'));
  $('prevFolder').onclick=()=>list(folder,Math.max(0,offset-100));
  $('nextFolder').onclick=()=>list(folder,offset+100);
  $('browse').onclick=()=>list(folder,offset);
  list('');
}
$('openLocal').onclick=()=>{
  dialog('Open local file','localPicker');
  if(studio.mounted)browseInputs();
  else $('browse').onclick=()=>upload(null,{browse:true});
  $('diskForm').onsubmit=e=>{e.preventDefault();upload(null,{path:$('diskPath').value.trim()});};
};
$('saveLocal').onclick=async()=>{
  const result=current;
  if(!result)return;
  $('saveLocal').disabled=true;
  $('saved').textContent='Saving to disk…';
  try {
    const {path,name}=await api('jobs/'+result.id+'/save',{});
    result.savedName=name;
    if(result===current)$('saved').textContent='Saved to '+path;
  }catch(e){
    if(result===current){$('saved').textContent=e.message;$('saveLocal').disabled=false;}
  }
};
$('upload').onclick=()=>$('picker').click();
$('picker').onchange=()=>{upload($('picker').files[0]);$('picker').value='';};
document.addEventListener('paste',e=>{if(!$('dialog').open)upload(e.clipboardData?.files[0]);});
window.addEventListener('dragover',e=>{e.preventDefault();if(!busy && e.dataTransfer.types.includes('Files'))$('drop').hidden=false;});
window.addEventListener('dragleave',e=>{if(!e.relatedTarget)$('drop').hidden=true;});
window.addEventListener('drop',e=>{e.preventDefault();$('drop').hidden=true;if(!$('dialog').open)upload(e.dataTransfer.files[0]);});
$('scales').onclick=e=>{const n=Number(e.target.dataset.scale);if(n&&scale!==n){scale=n;changed();}};
$('reset').onclick=()=>{$('start').value=$('length').value=0;applySettings({},'Default');};
$('engine').onchange=()=>{
  if($('engine').value==='nr'&&!studio.nr){$('engine').value=$('engine').dataset.last;engineInfo();return;}
  changePanel($('engine').value==='nr'?'neural':'finish');
  changed();
};
for(const id of ['format','filter','model'])$(id).onchange=()=>changed();
for(const id of ['start','length'])$(id).onchange=e=>{
  e.target.value=Math.max(0,Number(e.target.value));
  changed(0,activePreset);
};
$('fullClip').onclick=()=>{$('start').value=$('length').value=0;changed(0,activePreset);};
$('testClip').onclick=()=>{$('length').value=5;changed(0,activePreset);};
$('update').onclick=()=>{error();preview();};
$('autoPreview').onchange=()=>{
  if(!$('autoPreview').checked)cancelPreview();
  else if(dirty)preview();
};
$('difference').onchange=()=>{changed(0,activePreset);if(!$('autoPreview').checked)preview();};
$('panels').onclick=e=>{if(e.target.dataset.panel)changePanel(e.target.dataset.panel);};
$('styleChoice').onclick=e=>{if(e.target.dataset.style){style=Number(e.target.dataset.style);changed();}};
function setCount(n){passes(n);changed();}
$('passSlider').oninput=e=>setCount(e.target.value);
$('passes').onchange=e=>setCount(e.target.value);
$('passes').oninput=e=>{if(e.target.value&&e.target.validity.valid)setCount(e.target.value);};
$('passMore').onclick=()=>setCount(Number($('passSlider').value)+1);
$('passLess').onclick=()=>setCount(Number($('passSlider').value)-1);
$('editStack').onclick=()=>{if(editPass===1&&settings().passes>1)editPass=2;showEditor(settings());changePanel('stack');};
$('backPass').onclick=()=>{changePanel('neural');$('passes').focus();};
$('outputLink').onclick=()=>changePanel('output');
$('custom').onchange=()=>{
  if($('custom').checked){
    const pass=effective(settings(),editPass);
    overrides[editPass]=Object.fromEntries(passKeys.map(k=>[k,pass[k]]));
  }else delete overrides[editPass];
  changed();
};
$('overrideStyle').onchange=e=>{overrides[editPass].style=Number(e.target.value);changed();};
$('clearOverrides').onclick=()=>{overrides={};changed();};

function mode(value) {
  const player=$('player');
  if(value!=='video') player.pause();
  stage.dataset.mode=value;
  player.hidden=value!=='video';
  $('picture').hidden=!player.hidden;
  $('watch').setAttribute('aria-pressed',!player.hidden);
  $('watch').innerHTML=icon(player.hidden?'play':'split')+(player.hidden?' Play':' Frame');
  pressed('modes','mode',value);
  for(const id of ['less','more','zoom'])$(id).disabled=!player.hidden;
  if(!player.hidden)setZoom(1);
}
$('modes').onclick=e=>{const item=e.target.closest('button');if(item)mode(item.dataset.mode);};
$('watch').onclick=()=>{
  if(!current)return;
  if($('player').hidden) {
    if(!$('player').hasAttribute('src'))$('player').src=url(current);
    mode('video');
    $('player').play().catch(()=>error('Playback unavailable in this browser. Save or download the exported video.'));
  }
  else mode('split');
};
function setSplit(value) {
  split=clamp(value,0,100);
  stage.style.setProperty('--pos',split+'%');
  $('handle').setAttribute('aria-valuenow',Math.round(split));
}
function setZoom(value) {
  zoom=clamp(value,1,8);
  const boundX=stage.clientWidth*(zoom-1)/2, boundY=stage.clientHeight*(zoom-1)/2;
  x=clamp(x,-boundX,boundX);y=clamp(y,-boundY,boundY);
  stage.style.setProperty('--x',x+'px');stage.style.setProperty('--y',y+'px');
  stage.style.setProperty('--zoom',zoom);
  stage.classList.toggle('zoomed',zoom>1);
  $('zoom').textContent=Math.round(zoom*100)+'%';
}
$('more').onclick=()=>setZoom(zoom*1.5);
$('less').onclick=()=>setZoom(zoom/1.5);
$('zoom').onclick=()=>setZoom(1);
$('expand').onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await $('viewer').requestFullscreen();}
  catch{error('Fullscreen is unavailable in this browser.');}
};
function drag(e) {
  if(!gesture||gesture.id!==e.pointerId)return;
  if(gesture.slider) {
    const bounds=stage.getBoundingClientRect();
    setSplit((e.clientX-bounds.left)/bounds.width*100);
  } else {
    x=e.clientX-gesture.dx;y=e.clientY-gesture.dy;setZoom(zoom);
  }
}
stage.onpointerdown=e=>{
  if(e.button!==0||stage.dataset.mode==='video')return;
  const slider=stage.dataset.mode==='split'&&(zoom===1||e.target.closest('#line'));
  if(!slider&&zoom===1)return;
  gesture={id:e.pointerId,slider,dx:e.clientX-x,dy:e.clientY-y};
  stage.setPointerCapture(e.pointerId);drag(e);
};
stage.onpointermove=drag;
stage.onlostpointercapture=()=>gesture=null;
$('handle').onkeydown=e=>{
  const v={ArrowLeft:split-2,ArrowRight:split+2,Home:0,End:100}[e.key];
  if(v!==undefined){e.preventDefault();setSplit(v);}
};
document.addEventListener('keydown',e=>{
  if(e.ctrlKey||e.altKey||e.metaKey||$('dialog').open||['INPUT','SELECT'].includes(e.target.tagName))return;
  const key=e.key.toLowerCase();
  if(['1','2','3'].includes(key))mode(['before','split','after'][Number(key)-1]);
  if(key==='f')$('expand').click();
  if(['+','='].includes(key))$('more').click();
  if(key==='-')$('less').click();
  if(key==='0')$('zoom').click();
});

function dialog(title,template) {
  $('dialogTitle').textContent=title;
  $('contents').replaceChildren(...(template?[$(template).content.cloneNode(true)]:[]));
  $('dialog').showModal();
}
function engineInfo() {
  dialog('Engine setup','engineInfo');
  if(studio?.mounted){
    $('contents').innerHTML='<h3>Docker · Local processing</h3><p>FFmpeg handles image and video processing in the container. The shared inputs folder is read-only. Save results to the exports folder to keep them on your computer.</p><p id="dockerEngines"></p>';
    $('dockerEngines').textContent=studio.nr?'DLSSNR-AMD is available through the Radeon helper.':'Use Lanczos + CAS for CPU rendering. The Windows Radeon helper can enable DLSSNR-AMD on a compatible PC. See the Docker instructions in README.md.';
    return;
  }
  $('availability').textContent=studio?.nr?'DLSSNR-AMD passed the local verification render.':'DLSSNR-AMD is not set up. Select another engine to export now.';
  if(!studio?.amf)$('amfAbout').textContent='AMD Video SR needs a compatible AMD GPU, driver and an FFmpeg build with sr_amf. The local hardware test failed.';
}
$('help').onclick=()=>dialog('Using FrameLift','guide');
$('setup').onclick=$('local').onclick=engineInfo;
$('close').onclick=()=>$('dialog').close();
$('dialog').onclick=e=>{if(e.target===$('dialog')) {
  const b=$('dialog').getBoundingClientRect();
  if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)$('dialog').close();
}};
function count() {
  $('count').hidden=!studio.history.length;
  $('count').textContent=studio.history.length;
}
$('manage').onclick=()=>{
  dialog('My presets');
  const box=$('contents'), key='framelift.presets.v1';
  box.innerHTML='<p>Save the current neural, pass and finish settings in this browser. Loading a preset keeps your current output scale and format.</p>'+
    '<form id="presetForm"><input required id="presetName" aria-label="Preset name" placeholder="Preset name" maxlength="48"><button class="secondary">Save</button></form>'+
    '<p role="alert" id="presetError"></p><div id="presetList"></div>';
  let profiles=[];
  try {profiles=JSON.parse(localStorage.getItem(key)||'[]');if(!Array.isArray(profiles))throw Error();}
  catch {box.textContent='Cannot read presets. Allow local storage in this browser.';return;}
  function save(next){
    try {localStorage.setItem(key,JSON.stringify(next));}
    catch {$('presetError').textContent='Cannot save this preset. Check browser storage.';return;}
    $('presetError').textContent='';
    profiles=next;list();
  }
  function list(){
    $('presetList').replaceChildren();
    for(const profile of profiles){
      const row=document.createElement('div');
      row.className='entry';
      row.innerHTML='<button><b></b><small></small></button><button class="plain icon" aria-label="Delete preset">'+icon('x')+'</button>';
      row.querySelector('b').textContent=profile.name;
      row.querySelector('small').textContent=describe(profile.options);
      row.firstChild.onclick=()=>{
        $('dialog').close();
        applySettings({...profile.options,scale,format:$('format').value});
        $('presetInfo').textContent=profile.name+' · '+describe(settings());
      };
      row.lastChild.onclick=()=>save(profiles.filter(p=>p!==profile));
      $('presetList').append(row);
    }
  }
  $('presetForm').onsubmit=e=>{
    e.preventDefault();
    const name=$('presetName').value.trim();
    if(!name||profiles.some(p=>p.name===name)){$('presetError').textContent='Enter a unique preset name.';return;}
    save([{name,options:settings()},...profiles]);
    $('presetName').value='';
  };
  list();
};
$('history').onclick=()=>{
  dialog('Render history');
  if(!studio?.history.length) {
    $('contents').innerHTML='<p>No exports yet. Your last 12 renders will appear here until you stop the server.</p>';
    return;
  }
  for(const j of studio.history) {
    const row=document.createElement('div');
    row.className='entry';
    row.innerHTML='<img alt=""><button><b></b><small></small></button><a download aria-label="Download">'+icon('download')+'</a>';
    row.querySelector('img').src='/api/original/'+j.source.id;
    row.querySelector('b').textContent=j.source.name;
    row.querySelector('small').textContent=j.settings.scale+'× · '+describe(j.settings)+' · '+bytes(j.bytes);
    row.querySelector('a').href=url(j)+'?download';
    row.querySelector('button').onclick=()=>{
      $('dialog').close();showSource(j.source,j.settings);showResult(j);
    };
    $('contents').append(row);
  }
};
async function init() {
  busy=true;refresh();
  try {
    studio=await api('studio');count();
    $('model').options[1].disabled=!studio.models?.includes('silver');
    if(!studio.nr)$('engine').options[1].textContent='DLSS 5 NR · Setup required';
    else $('setup').textContent='Engine info';
    if(!studio.amf)$('engine').options[2].disabled=true;
    if(studio.mounted){
      $('local').innerHTML='<i class="dot"></i> Docker · Local';
      $('setup').textContent='Engine info';
      if(!studio.nr)$('engine').options[1].textContent='DLSS 5 NR · Requires Radeon helper';
    }
    busy=false;
    if(studio.active){
      $('autoSave').checked=!!studio.active.autoSave;
      showSource(studio.active.source,studio.active.settings);
      runExport(studio.active);
    }else showSource(studio.sample);
  } catch(e) {error('Could not start the studio. Start server.py and reload this page.');}
}
init();
