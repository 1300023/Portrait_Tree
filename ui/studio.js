'use strict';
// Coordinates are normalized against the original photo, not the current
// viewport. A new crop, outline or zoom can therefore reuse the same strokes.
let strokes=[], past=[], future=[], frame=null, pendingStroke=null, brush='raise';
let references=[], usedViews=0, simulation=null, brushMode=null;
const masking=()=>['restore','erase'].includes(brush);
function studioState(){
  return {strokes, maskMode:masking(), nozzle:+$('#nozzle').value, layer:+$('#layer').value,
    firstLayer:+$('#firstLayer').value||+$('#layer').value,
    referenceCount:references.length,viewStrength:+$('#mix').value};
}
function studioStatus(){
  $('aside').dataset.view=mode;
  $('#angles').disabled=!photo||working;
  $('#angles span').textContent=references.length?'Ракурсы · '+references.length:'Ракурсы';
  $('#angles').classList.toggle('hasViews',references.length>0);
  $('#addViews').disabled=working||references.length>=4||!hasMesh;
  $('#angleDialog .viewState').textContent=working?'Обработка…':usedViews?'Учтено ракурсов · '+usedViews:'Основное фото';
  $('#mixBox').hidden=!references.length||settings.style==='classic';
  $('#mixText').textContent=$('#mix').value+' %'; progress($('#mix'));
  $$('#viewRows button').forEach(button=>button.disabled=working);
  if(usedViews) $('#faceHint').textContent='Сетка лица · дополнительных ракурсов '+usedViews;
  $('#undo').disabled=!past.length;
  $('#redo').disabled=!future.length;
  $('#clearPaint').disabled=!strokes.length;
  $('#strokeCount').textContent='Штрихов · '+strokes.length;
  $('#editSurface').hidden=!frame;
  syncHeight();
  $('#printRelief').value=settings.relief;progress($('#printRelief'));
  $('#printReliefText').textContent=fmt(settings.relief)+' мм';
  if(mode!=='edit') $('#brushCursor').hidden=true;
}
function studioResult(q,res){
  if(res.source){
    strokes=[];past=[];future=[];frame=null;simulation=null;
    $('#mix').value=80;$('#viewFeedback').textContent='';
    $('#editImage').removeAttribute('src');
  }
  references=res.references||[];
  usedViews=res.usedViews||0;
  if(res.editorImage){
    frame=res.editFrame;
    brushMode=q.maskMode;
    const img=$('#editImage');
    img.src='data:image/jpeg;base64,'+res.editorImage;
    if(!pendingStroke&&q.strokes===strokes) clearMarks();
    arrangeEditor();
  }
  if(res.simulation){
    simulation=res.simulation;
    const a=simulation, slice=$('#slice');
    slice.disabled=false;slice.max=a.layers;slice.value=a.layers;
    viewer.highlight=$('#showRisks').checked;
    const area=n=>n===0?'—':(n<.1?'< 0,1':fmt(n))+' мм²';
    $('#riskDetail').textContent=area(a.detailMM2);
    $('#riskThin').textContent=area(a.thinMM2);
    const tips=[];
    if(a.weak) tips.push('Есть узкое соединение. Проверьте его по слоям или включите подложку.');
    else if(a.thinMM2>0) tips.push(settings.height<170?'Проверьте красные участки. Попробуйте увеличить игрушку.':'Проверьте красные участки и крепление.');
    if(a.layers-a.baseLayers<14) tips.push('Мало слоёв на лице. Увеличьте рельеф или уменьшите слой.');
    else if(a.detailMM2>0) tips.push(a.nozzle>0.2?'Для мелких деталей попробуйте меньшее сопло.':'Проверьте мелкие детали по слоям.');
    if(a.pitch>a.nozzle/2) tips.push('Шаг сетки крупный для этого сопла. Оценка менее точна.');
    $('#printAdvice').textContent=tips.join(' ')||'При этих параметрах явных проблем не найдено.';
    updateSlice();
  }
  renderViews(res.viewMessages||[]);
}
function renderViews(messages){
  const root=$('#viewRows');root.replaceChildren();
  function add(name,caption,url,id){
    const row=document.createElement('div'); row.className='viewRow';
    const img=document.createElement('img');img.src=url;img.alt='';
    const content=document.createElement('div'), label=document.createElement('b'), desc=document.createElement('span');
    label.textContent=name;label.title=name;desc.textContent=caption;
    content.append(label,desc);row.append(img,content);
    if(id!==undefined){
      const remove=document.createElement('button');remove.className='icon';remove.title='Убрать ракурс';remove.ariaLabel=remove.title;
      remove.innerHTML=icon('close');remove.onclick=()=>run('rmView',{index:id});
      row.append(remove);
    }
    root.append(row);
  }
  add($('#fileName').textContent,'Основной снимок',$('#thumb').src);
  references.forEach((v,i)=>add(v.name,v.error||('Поворот относительно основного ≈ '+v.angle+'°'),'data:image/jpeg;base64,'+v.thumb,i));
  if(!hasMesh) messages.push('На основном фото не удалось определить черты лица. Попробуйте изменить кадр.');
  else if(settings.style==='classic') messages.push('Для учёта ракурсов выберите «Портрет» или «Барельеф».');
  $('#viewFeedback').textContent=messages.join('\n');
}
async function dropViews(files){
  if(!files.length)return;
  const feedback=$('#viewFeedback');
  if(files.length+references.length>4){
    feedback.textContent='Можно добавить до четырёх ракурсов в общей сложности.';return;
  }
  if(files.some(f=>f.size>50*1024*1024)){
    feedback.textContent='Выберите фотографии до 50 МБ каждая.';return;
  }
  const angleFiles=[];
  try{
    for(const file of files){
      const data=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(',')[1]);
        reader.onerror=reject;reader.readAsDataURL(file);
      });
      angleFiles.push({name:file.name,data});
    }
    if($('#angleDialog').open&&!working)await run('views',{angleFiles});
  }catch{feedback.textContent='Не удалось прочитать фотографии.'}
}
function arrangeEditor(){
  if(!frame)return;
  const [x,y,x1,y1]=frame, ratio=(x1-x)/(y1-y);
  const height=Math.min(scene.clientHeight-174,(scene.clientWidth-112)/ratio);
  const e=$('#editSurface');
  e.style.width=height*ratio+'px';e.style.height=height+'px';
  e.style.transform='translate(-50%,-50%) translate('+panX+'px,'+panY+'px) scale('+zoom+')';
  const c=$('#marks'), width=Math.round(1300*Math.min(1,ratio)), h=Math.round(width/ratio);
  if(c.width!==width||c.height!==h){c.width=width;c.height=h}
}
function clearMarks(){
  const c=$('#marks'); c.getContext('2d').clearRect(0,0,c.width,c.height);
}
function chooseBrush(name){
  const change=masking()!==['erase','restore'].includes(name);
  brush=name;
  if(change) $('#power').value=masking()?100:45;
  $$('[data-brush]').forEach(b=>b.ariaPressed=String(b.dataset.brush===name));
  const help={raise:'Проведите по участку, который хотите приподнять. Повторный штрих усилит эффект.',
    lower:'Подчеркните линию губ, век или пряди волос. Начните с небольшой силы.',
    smooth:'Проведите по неровностям на коже или одежде. Края кисти смягчены.',
    erase:'Закрасьте лишнее на фото. Убранные области станут бледными.',
    restore:'Проведите по пропавшей части волос или одежды, соединяя её с портретом.'};
  $('#brushNote').textContent=help[name];
  refreshBrush();
  if(change&&mode==='edit') run();
}
function refreshBrush(){
  const size=$('#brushSize'), power=$('#power');
  progress(size);progress(power);
  $('#diameter').textContent=fmt(size.value)+' %';
  $('#powerLabel').textContent=power.value+' %';
}
function brushPoint(e){
  const rect=$('#editSurface').getBoundingClientRect();
  const x=(e.clientX-rect.x)/rect.width,y=(e.clientY-rect.y)/rect.height;
  if(x<0||x>1||y<0||y>1) return null;
  return [x,y];
}
function moveCursor(e){
  const cursor=$('#brushCursor');
  const p=brushPoint(e);
  cursor.hidden=!p||!!drag||masking()!==brushMode;
  if(cursor.hidden)return;
  const diameter=Math.max($('#editSurface').clientWidth,$('#editSurface').clientHeight)*$('#brushSize').value/100;
  Object.assign(cursor.style,{left:p[0]*100+'%',top:p[1]*100+'%',width:diameter+'px',height:diameter+'px',borderWidth:1/zoom+'px'});
}
function paintPoint(e){
  const p=brushPoint(e);
  if(!p) return;
  const c=$('#marks'),ctx=c.getContext('2d');
  const [x,y,x1,y1,w,h]=frame;
  const last=pendingStroke.last||p;
  if(pendingStroke.last&&Math.hypot((last[0]-p[0])*c.width,(last[1]-p[1])*c.height)<0.7)return;
  ctx.lineWidth=Math.max(c.width,c.height)*$('#brushSize').value/100;
  ctx.lineJoin='round';ctx.lineCap='round';
  ctx.strokeStyle={raise:'#fff7db',lower:'#553b30',smooth:'#9584fd',erase:'#554593',restore:'#70ded0'}[brush];
  ctx.beginPath();ctx.moveTo(last[0]*c.width,last[1]*c.height);ctx.lineTo(p[0]*c.width+.001,p[1]*c.height);ctx.stroke();
  pendingStroke.last=p;
  pendingStroke.points.push([(x+(x1-x)*p[0])/w,(y+(y1-y)*p[1])/h]);
}
function startPaint(e){
  if(!frame||!brushPoint(e)||brushMode!==masking()||pendingStroke)return;
  const [x,y,x1,y1,w,h]=frame;
  pendingStroke={tool:brush,strength:+$('#power').value,points:[],
    radius:$('#brushSize').value*0.005*Math.max(x1-x,y1-y)/Math.max(w,h)};
  scene.setPointerCapture(e.pointerId);paintPoint(e);
}
function replaceStrokes(next){
  past.push(strokes);strokes=next;future=[];studioStatus();run();
}
function endPaint(e){
  if(!pendingStroke)return;
  if(e.type==='pointerup')paintPoint(e);
  const s=pendingStroke; pendingStroke=null; delete s.last;
  if(s.points.length&&e.type!=='pointercancel')replaceStrokes([...strokes,s]);
  else clearMarks();
}
function historyMove(from,to){
  if(!from.length||pendingStroke)return;
  to.push(strokes);strokes=from.pop();clearMarks();studioStatus();run();
}
function updateSlice(){
  if(!simulation)return;
  const el=$('#slice'), value=+el.value;
  progress(el);
  $('#sliceText').textContent=value+' из '+simulation.layers;
  const z=simulation.firstLayer+(value-1)*simulation.layer;
  $('#sliceMM').textContent=mm(z)+' мм';
  viewer.cut=z;
  viewer.draw();
}
function mm(v){return String(+v.toFixed(2)).replace('.',',')}
function chooseNozzle(){
  const layer=$('#layer'), n=+$('#nozzle').value, current=+layer.value||.12;
  layer.replaceChildren();
  const list=[.06,.08,.1,.12,.15,.16,.18,.2,.24,.28,.3,.32].filter(h=>h<=n*.8+1e-6);
  list.forEach(h=>layer.add(new Option(mm(h)+' мм',h)));
  layer.value=Math.min(current,list.at(-1));
  const first=$('#firstLayer'),choice=first.value==='' ? 0.2 : Number(first.value);
  first.replaceChildren(new Option('Как слой','0'));
  list.forEach(h=>first.add(new Option(mm(h)+' мм',h)));
  first.value=Math.min(choice,list.at(-1));
}
function setupStudio(){
  $('#angles').onclick=()=>{renderViews([]);$('#angleDialog').showModal()};
  $('#addViews').onclick=()=>run('views');
  $('#mix').oninput=e=>{progress(e.target);$('#mixText').textContent=e.target.value+' %';renderSoon(200)};
  $$('.done').forEach(btn=>btn.onclick=()=>setMode('model'));
  $$('[data-brush]').forEach(b=>b.onclick=()=>chooseBrush(b.dataset.brush));
  $('#brushSize').oninput=$('#power').oninput=refreshBrush;
  chooseBrush('raise');
  $('#undo').onclick=()=>historyMove(past,future);
  $('#redo').onclick=()=>historyMove(future,past);
  $('#clearPaint').onclick=()=>{clearMarks();replaceStrokes([])};
  scene.onpointerleave=()=>$('#brushCursor').hidden=true;
  scene.onpointerup=scene.onpointercancel=endPaint;
  new ResizeObserver(arrangeEditor).observe(scene);
  for(const n of [.2,.25,.3,.4,.5,.6,.8])$('#nozzle').add(new Option(mm(n)+' мм',n));
  $('#nozzle').value=.4;chooseNozzle();
  $('#nozzle').onchange=()=>{chooseNozzle();run()};
  $('#firstLayer').onchange=$('#layer').onchange=()=>run();
  $('#showRisks').onchange=e=>{viewer.highlight=e.target.checked;viewer.draw()};
  $('#slice').oninput=updateSlice;
  $('#allLayers').onclick=()=>{$('#slice').value=$('#slice').max;updateSlice()};
  for(const [id,key] of [['printHeight','height'],['printRelief','relief']]){
    $('#'+id).oninput=e=>{settings[key]=+e.target.value;studioStatus();renderSoon(190)};
  }
  document.addEventListener('keydown',e=>{
    if(mode!=='edit'||$('dialog[open]')||!(e.metaKey||e.ctrlKey)||e.key.toLowerCase()!=='z')return;
    e.preventDefault();$(e.shiftKey?'#redo':'#undo').click();
  });
}
