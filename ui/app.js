'use strict';
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const icons={
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  angles:'M3 6h4l2-3h6l2 3h4a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  brush:'M9 13 18 3a2 2 0 0 1 3 3L11 15M11 16C11 21 6 21 2 21c3-2 1-6 4-8 2-1 5 0 5 3Z',
  printer:'M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6zM17 11h1',
  raise:'M4 19h16M6 10l6-6 6 6M12 5v10',
  lower:'M4 20h16M6 10l6 6 6-6M12 15V4',
  smooth:'M3 7q4-4 9 0t9 0M3 12q4-4 9 0t9 0M3 17q4-4 9 0t9 0',
  erase:'M3 14 14 3l7 7-10 10H9l-6-6ZM8 9l7 7M10 20h11',
  restore:'M12 2a10 10 0 1 0 .01 0M7 12h10M12 7v10',
  undo:'M9 5 3 11l6 6M3 11h12q6 0 6 7',
  redo:'M15 5l6 6-6 6M21 11H9q-6 0-6 7',
  question:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4.5 2.6C12 12.3 12 13 12 14M12 17h.01',
  upload:'M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4M12 15V3m-5 5 5-5 5 5',
  download:'M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4M12 3v12m-5-5 5 5 5-5',
  cube:'M12 2 3 7v10l9 5 9-5V7L12 2ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5',
  vector:'M3 9 8 4l12 5 1 12-12-1ZM6 6l6 6m5 8v-3h3M15 13a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  crop:'M6 3v13a2 2 0 0 0 2 2h13M3 6h1m6 0h6a2 2 0 0 1 2 2v6m0 4v3',
  image:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM3 17l5-5 5 5 3-3 5 5M17 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  expand:'M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5',
  collapse:'M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5',
  reset:'M4 5v6h6M4 11a8.3 8.3 0 1 1 2 7',
  lock:'M6 10h12q1 0 1 1v9q0 1-1 1H6q-1 0-1-1v-9q0-1 1-1M8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  center:'M3 8V5q0-2 2-2h3m8 0h3q2 0 2 2v3M3 16v3q0 2 2 2h3m8 0h3q2 0 2-2v-3M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  plus:'M5 12h14M12 5v14',minus:'M5 12h14',close:'M5 5l14 14m0-14L5 19',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2m0-16-2 2M6 18l-2 2'
};
function icon(name,size=18){
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
}
$$('[data-icon]').forEach(i=>i.innerHTML=icon(i.dataset.icon,i.closest('.link,footer,#example')?15:18));

const defaults={...personalDefaults,shape:'circle',backing:true,height:120,base:1.8,relief:3.2,hole:4,detail:75,levels:12,
  style:'portrait',face_detail:75,smoothing:55,rim:'plain',rim_width:6};
const rims={plain:'Без узора',braid:'Плетёнка',knit:'Вязаная косичка',cord:'Витой шнур',
  pearls:'Жемчуг',laurel:'Лавровый венок',snow:'Снежинки',flowers:'Ромашки'};
const controls=[
  ['height','Высота с ушком',50,170,1,'мм'],
  ['base','Толщина основы',1.2,4,.1,'мм'],
  ['relief','Высота рельефа',.6,6,.1,'мм'],
  ['hole','Диаметр отверстия',2,8,.5,'мм'],
  ['face_detail','Черты лица',0,100,1,'%'],
  ['detail','Фактура',0,100,1,'%'],
  ['smoothing','Сглаживание',0,100,1,'%'],
  ['rim_width','Ширина ободка',4,8,.5,'мм']
];
const group=key=>key==='rim_width'?'rim':['face_detail','detail','smoothing'].includes(key)?'relief':'sizes';
const stage=$('#stage'), scene=$('#scene'), viewer=new Viewer($('#canvas'));
let settings={...defaults}, crop=null, mode='model', photo=false, layers=false, isDemo=true;
let loaded=false, lastGood=null, working=false, queue=false, timer, toastTimer, spinnerTimer;
let drag=null,zoom=1,panX=0,panY=0;
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
const fmt=x=>String(+Number(x).toFixed(1)).replace('.',',');
const progress=el=>el.style.setProperty('--progress', (el.value-el.min)*100/(el.max-el.min)+'%');
const bridge=q=>window.webkit.messageHandlers.engine.postMessage(q);
let removeBackground=true, autoCrop=true, activeCrop=null, hasMesh=false;
const state=()=>({settings:{...settings},crop,auto:autoCrop,view:mode,layers,remove:removeBackground,...studioState()});
function toast(text,ms=3800){
  $('#toast').textContent=text;
  $('#toast').hidden=false;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('#toast').hidden=true,ms);
}
function busy(text,delay=0){
  clearTimeout(spinnerTimer);
  $('#busy').hidden=true;
  if(text) spinnerTimer=setTimeout(()=>{
    $('#status').textContent=text;
    $('#busy').hidden=false;
  },delay);
}
function showState(){
  $$('[data-shape]').forEach(b=>b.ariaPressed=String(b.dataset.shape===settings.shape));
  $('#auto').checked=autoCrop;
  $('#reliefStyle').value=settings.style;
  const classic=settings.style==='classic';
  $('#face_detail').disabled=$('#n-face_detail').disabled=!hasMesh||classic;
  $('#face_detail').parentElement.hidden=$('#smoothing').parentElement.hidden=classic;
  $('#faceHint').hidden=!loaded;
  $('#faceHint').textContent=classic?'Прежний рельеф по глубине и контрасту фото. Для исходного кадра выключите автокадр.':
    hasMesh?'Сетка лица · 478 точек':'Общая карта глубины · без сетки лица';
  $('#backing').checked=settings.backing;
  $('#backingHint').hidden=settings.backing;
  const plain=settings.rim==='plain';
  $('#backingHint').textContent=settings.shape!=='silhouette'?'Вокруг портрета сквозные вырезы':
    plain?'Контур портрета без бортика':'По краю силуэта останется узор';
  $$('[data-rim]').forEach(b=>b.ariaPressed=String(b.dataset.rim===settings.rim));
  $('#rim_width').parentElement.hidden=plain;
  $('#rimHint').hidden=!plain;
  $('#rimHint').textContent='Выберите узор, чтобы настроить ширину ободка.';
  $('#remove').checked=!settings.backing||removeBackground;
  $('#remove').disabled=!settings.backing;
  $('#removeRow').title=settings.backing?'':'Для вырезов нужен контур человека';
  $('label[for=base]').textContent=settings.backing?'Толщина основы':'Толщина у края';
  $$('[data-tab]').forEach(b=>b.ariaPressed=String(b.dataset.tab===mode));
  stage.dataset.view=mode;
  for(const [key] of controls){
    if(key==='height')continue;
    const range=$('#'+key);
    range.value=settings[key]; progress(range);
    const numeric=$('#n-'+key);
    if(numeric!==document.activeElement)numeric.value=fmt(settings[key]);
  }
  $('#levels').value=settings.levels;
  $('#style').value=layers?'height':'tone';
  $('#example').hidden=!isDemo;
  $('#crop').disabled=!photo||working;
  $('#upload').disabled=working;
  $('#variants').disabled=$('#export3mf').disabled=$('#exportSVG').disabled=!loaded||working;
  studioStatus();
  personalState();
}
function resetCamera(){
  zoom=1; panX=0; panY=0;viewer.home(); setZoom(1);
}
function setZoom(value){
  zoom=clamp(value,.45,5);
  $('#percent').textContent=Math.round(zoom*100)+'%';
  $$('.plane').forEach(el=>el.style.transform=`translate(${panX}px,${panY}px) scale(${zoom})`);
  arrangeEditor();viewer.zoom=zoom; viewer.draw();
}
function renderSoon(ms=130){
  clearTimeout(timer);
  timer=setTimeout(()=>run(),ms);
}
async function run(cmd='preview',extra={}){
  if(working){
    if(cmd==='preview') queue=true;
    return;
  }
  clearTimeout(timer); timer=null;
  working=true;
  const fresh=['demo','open','drop'].includes(cmd), saving=['3mf','svg','layers'].includes(cmd);
  const q={...state(),cmd,...extra};
  if(fresh){q.crop=null;q.view='model';q.strokes=[]}
  showState();
  const status=saving?'Сохраняем файл…':fresh||cmd==='crop'?'Строим рельеф…':'Обновляем модель…';
  busy(status,cmd==='preview'?570:80);
  try{
    const res=await bridge(q);
    if(res.error) throw Error(res.error);
    if(res.cancelled) return;
    if(res.saved){toast('Сохранено — '+res.saved);return}
    if(res.source){
      photo=true;
      isDemo=(cmd==='demo');
      $('#thumb').src=$('#photo').src=$('#original').src='data:image/jpeg;base64,'+res.source;
      $('#fileName').textContent=isDemo?'Пример · зимний портрет':res.name||extra.name||'Ваша фотография';
      $('#fileName').title=$('#fileName').textContent;
      mode='model';crop=null;resetCamera();
    }
    loaded=true;
    activeCrop=res.activeCrop??null;
    hasMesh=!!res.mesh;
    lastGood={settings:q.settings,crop:q.crop,auto:q.auto,remove:q.remove,strokes:q.strokes};
    if(res.svg){
      $('#vector').src='data:image/svg+xml;base64,'+res.svg;
    }
    if(res.dims) $('#dims').textContent=res.dims.map(fmt).join(' × ')+' мм';
    if(res.vertices){
      viewer.update(res);
    }
    studioResult(q,res);
    $('#letterHint').textContent=res.letterWarning||'';
    $('#letterHint').hidden=!res.letterWarning;
    const warning=res.warning||(res.letterHeight>0&&res.letterHeight<2.9?res.letterWarning:'');
    $('#alert').hidden=!warning;
    $('#alert').textContent=warning;
  }catch(err){
    if($('#angleDialog').open)$('#viewFeedback').textContent=err.message||String(err);
    toast(err.message||String(err),6500);
    if(lastGood&&!queue){
      settings={...lastGood.settings};crop=lastGood.crop;
      removeBackground=lastGood.remove;autoCrop=lastGood.auto;
      if(q.strokes!==lastGood.strokes&&!fresh){
        strokes=lastGood.strokes;
        if(past.at(-1)===strokes)past.pop();
        clearMarks();
      }
    }
  }finally{
    busy(null);working=false;
    showState();
    if(queue){queue=false;run()}
  }
}
function setMode(tab){
  if(pendingStroke)return;
  if(tab==='edit'&&mode!=='edit'){frame=null;brushMode=null;clearMarks()}
  mode=tab;resetCamera();showState();
  if(tab!=='photo') run();
}
for(const [key,label,min,max,step,suffix] of controls){
  const box=document.createElement('div');
  box.className='slider';
  box.dataset.group=group(key);
  box.innerHTML=`<div class="row"><label for="${key}">${label}</label><label class="value"><input id="n-${key}" aria-label="${label}, ${suffix}" inputmode="decimal">${suffix}</label></div>
    <input id="${key}" type="range" min="${min}" max="${max}" step="${step}" aria-label="${label}">`;
  if(key==='height')$('#sizeControl').prepend(box);
  else $('#sliders').append(box);
  const slider=$('#'+key), numeric=$('#n-'+key);
  slider.oninput=()=>{
    settings[key]=+slider.value;progress(slider);
    numeric.value=fmt(settings[key]);
    if(key==='height')syncHeight();
    if(mode==='photo'){mode='model';resetCamera();showState()}
    renderSoon();
  };
  numeric.onchange=()=>{
    const v=Number(numeric.value.replace(',','.'));
    if(!numeric.value.trim()||!Number.isFinite(v)){numeric.value=fmt(settings[key]);return}
    slider.value=clamp(v,min,max);slider.oninput();
  };
  numeric.onfocus=()=>numeric.select();
  numeric.onkeydown=e=>{
    if(e.key==='Enter') numeric.blur();
    if(e.key==='Escape'){numeric.value=fmt(settings[key]);numeric.blur()}
  };
}
function syncHeight(){
  const mm=settings.height;
  for(const button of $$('#heightPresets button'))button.ariaPressed=String(+button.value===mm);
  $('#height').value=mm;progress($('#height'));
  if(document.activeElement!==$('#n-height'))$('#n-height').value=fmt(mm);
  $('#printHeight').value=mm;progress($('#printHeight'));
  $('#printHeightText').textContent=fmt(mm)+' мм';
}
$('#n-height').title='Введите высоту с ушком от 50 до 170 мм';
$('#n-height').inputMode='numeric';
for(const mm of [80,100,120,140,160]){
  const button=document.createElement('button');
  button.value=mm;
  button.textContent=mm;
  button.ariaLabel=mm+' мм';
  button.title=mm===120?'120 мм · рекомендуем для портрета':mm+' мм с ушком';
  button.onclick=()=>{
    $('#height').value=mm;
    $('#height').oninput();
  };
  $('#heightPresets').append(button);
}
for(const count of [4,6,8,12,16,24,32]){
  $('#levels').add(new Option(count+' ур.',count));
  $('#exportLevels').add(new Option(String(count),count));
}
$('#levels').onchange=e=>{settings.levels=+e.target.value;run()};
$('#style').onchange=e=>{layers=e.target.value==='height';run()};
$$('[data-tab]').forEach(b=>b.onclick=()=>setMode(b.dataset.tab));
for(const [id,title] of Object.entries(rims)){
  const button=document.createElement('button');
  button.dataset.rim=id;
  button.innerHTML='<img alt="" draggable="false" src="rims/'+id+'.png"><span>'+title+'</span>';
  button.onclick=()=>{
    settings.rim=id;
    if(mode==='photo'){mode='model';resetCamera()}
    showState();run();
  };
  $('#rims').append(button);
}
$$('[data-section]').forEach(b=>b.onclick=()=>{
  $('#settings').dataset.panel=b.dataset.section;
  $$('[data-section]').forEach(other=>other.ariaPressed=String(other===b));
});
$$('[data-shape]').forEach(b=>b.onclick=()=>{
  settings.shape=b.dataset.shape;setMode(mode==='photo'?'model':mode);
});
$('#reset').onclick=()=>{
  const panel=$('#settings').dataset.panel;
  for(const [key] of controls) if(group(key)===panel) settings[key]=defaults[key];
  if(panel==='relief')settings.style=defaults.style;
  if(panel==='rim')settings.rim=defaults.rim;
  showState();resetCamera();run();
};
$('#auto').onchange=e=>{
  autoCrop=e.target.checked;setMode(mode==='photo'?'model':mode);
};
$('#reliefStyle').onchange=e=>{
  settings.style=e.target.value;
  if(mode==='photo')mode='model';
  showState();run();
};
$('#remove').onchange=e=>{removeBackground=e.target.checked;run('preview')};
$('#backing').onchange=e=>{
  settings.backing=e.target.checked;
  if(mode==='photo')mode='model';
  showState();run();
};
$('#help').onclick=()=>$('#guide').showModal();
$$('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('#upload').onclick=()=>run('open');
$('#export3mf').onclick=()=>run('3mf');
$('#exportSVG').onclick=()=>{
  $('#exportLevels').value=settings.levels;
  $('input[name="mode"][value="'+(layers?'height':'tone')+'"]').checked=true;
  $('#svgDialog').showModal();
};
function exportOptions(){
  settings.levels=+$('#exportLevels').value;
  layers=$('input[name="mode"]:checked').value==='height';
  $('#svgDialog').close();
}
$('#inspect').onclick=()=>{exportOptions();setMode('vector')};
$('#saveSVG').onclick=async()=>{
  exportOptions();await run(layers?'layers':'svg');if(mode==='vector')run();
};
$('#full').onclick=()=>{
  const aside=$('aside');aside.hidden=!aside.hidden;
  $('#full').innerHTML=icon(aside.hidden?'collapse':'expand');
};
$('#fit').onclick=resetCamera;
$('#percent').onclick=()=>setZoom(1);
$('#plus').onclick=()=>setZoom(zoom+.15);
$('#minus').onclick=()=>setZoom(zoom-.15);
scene.ondblclick=()=>{if(mode!=='edit')resetCamera()};
scene.onwheel=e=>{e.preventDefault();setZoom(zoom*Math.exp(-e.deltaY*.0025))};
scene.onpointerdown=e=>{
  if(mode==='edit'&&!e.shiftKey&&e.button===0){startPaint(e);return}
  scene.setPointerCapture(e.pointerId);
  drag={x:e.clientX,y:e.clientY,shift:e.shiftKey||e.button!==0};
};
scene.onpointermove=e=>{
  if(mode==='edit'){moveCursor(e);if(pendingStroke){paintPoint(e);return}}
  if(!drag)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(mode==='model'||mode==='print'){
    if(drag.shift){viewer.dx+=dx;viewer.dy+=dy}
    else {viewer.ry+=dx*.009;viewer.rx+=dy*.009}
    viewer.draw();
  }else{panX+=dx;panY+=dy;setZoom(zoom)}
  drag.x=e.clientX;drag.y=e.clientY;
};
scene.onlostpointercapture=e=>{drag=null;endPaint(e)};
const swatches=[['Слоновая кость','#ffeed2'],['Тёплая охра','#edb768'],['Шалфей','#a4c6b7'],['Сирень','#b6adf0']];
for(const [title,hex] of swatches){
  const b=document.createElement('button');
  b.className='swatch';b.style.backgroundColor=hex;b.title=title+' · только предпросмотр';
  b.ariaLabel=title;
  b.onclick=()=>{
    $$('.swatch').forEach(item=>item.ariaPressed=String(item===b));
    viewer.color=[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255);viewer.draw();
  };
  $('#palette').append(b);
}
$('.swatch').click();
$('#sun').onclick=()=>$('#lighting').hidden=!$('#lighting').hidden;
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#finish'))$('#lighting').hidden=true});
$('#light').oninput=e=>{viewer.light=+e.target.value;progress(e.target);viewer.draw()};
progress($('#light'));
const cropBox=$('#cropBox'), outline=$('#bounds');
let rect,action;
function showCrop(next){
  rect=next;
  const [x,y,x2,y2]=next;
  Object.assign(outline.style,{left:x*100+'%',top:y*100+'%',width:(x2-x)*100+'%',height:(y2-y)*100+'%'});
}
function point(e){
  const box=cropBox.getBoundingClientRect();
  return [clamp((e.clientX-box.x)/box.width,0,1),clamp((e.clientY-box.y)/box.height,0,1)];
}
$('#crop').onclick=()=>{
  showCrop((autoCrop?activeCrop:crop)||[0,0,1,1]);
  $('#cropDialog').showModal();
};
cropBox.onpointerdown=e=>{
  cropBox.setPointerCapture(e.pointerId);
  const [x,y]=point(e);
  let op=e.target.dataset.handle;
  if(!op)op=(e.target===outline&&rect.join()!=='0,0,1,1')?'move':'draw';
  action={op,x,y,start:rect.slice()};
};
cropBox.onpointermove=e=>{
  if(!action)return;
  let [x,y]=point(e);
  let {op,x:ox,y:oy,start:[a,b,c,d]}=action;
  if(op==='draw'){
    if(Math.abs(x-ox)>.06&&Math.abs(y-oy)>.06)showCrop([Math.min(ox,x),Math.min(oy,y),Math.max(ox,x),Math.max(oy,y)]);
  }else if(op==='move'){
    const dx=clamp(x-ox,-a,1-c),dy=clamp(y-oy,-b,1-d);
    showCrop([a+dx,b+dy,c+dx,d+dy]);
  }else{
    if(op.includes('n')) b=Math.min(y,d-.06);else d=Math.max(y,b+.06);
    if(op.includes('w')) a=Math.min(x,c-.06);else c=Math.max(x,a+.06);
    showCrop([a,b,c,d]);
  }
};
cropBox.onlostpointercapture=()=>action=null;
$('#uncrop').onclick=()=>showCrop([0,0,1,1]);
$('#apply').onclick=()=>{
  crop=rect.join()==='0,0,1,1'?null:rect;
  autoCrop=false;
  mode='model';resetCamera();$('#cropDialog').close();run('crop');
};
let dropTimeout;
document.ondragover=e=>{
  e.preventDefault();clearTimeout(dropTimeout);
  if($('#angleDialog').open){
    $('#angleDialog').classList.add('receiving');
    dropTimeout=setTimeout(()=>$('#angleDialog').classList.remove('receiving'),300);
    return;
  }
  if($('dialog[open]'))return;
  $('#dropbox').hidden=false;dropTimeout=setTimeout(()=>$('#dropbox').hidden=true,300);
};
document.ondrop=e=>{
  e.preventDefault();$('#dropbox').hidden=true;
  if($('#angleDialog').open){
    $('#angleDialog').classList.remove('receiving');
    if(!working)dropViews(Array.from(e.dataTransfer.files));
    return;
  }
  if(working||$('dialog[open]'))return;
  const file=e.dataTransfer.files[0]; if(!file)return;
  if(file.size>50*1024*1024)return toast('Выберите фото размером до 50 МБ.');
  const reader=new FileReader();
  reader.onload=()=>run('drop',{data:reader.result.split(',')[1],name:file.name});
  reader.onerror=()=>toast('Не удалось прочитать файл.');
  reader.readAsDataURL(file);
};
document.onkeydown=e=>{
  if(e.metaKey&&e.key==='o'&&!working&&!$('dialog[open]')){e.preventDefault();run('open')}
};
setupStudio();
setupPersonal();
setupVariants();
showState();
run('demo');
