'use strict';
// Each set is derived from one immutable snapshot of the editor. Only the
// properties being compared change, including when a card is exported.
function variantSettings(base, set, round) {
  const shapes=['circle','heart','oval','tree','flake','silhouette'];
  const first=(keys,key)=>[key,...keys.filter(k=>k!==key)];
  if(set==='styles')return first(['portrait','cameo','classic'],base.style).map(style=>({...base,style}));
  if(set==='rims')return first(Object.keys(rims),base.rim).map(rim=>({...base,rim}));
  const order=first(shapes,base.shape);
  if(set==='shapes')return order.map(shape=>({...base,shape}));
  const patterns=['braid','pearls','laurel','knit','cord','flowers','snow'];
  return order.map((shape,i)=>{
    if(!i)return {...base};
    const rim=patterns[(shapes.indexOf(shape)+round)%patterns.length];
    return {...base,shape,rim};
  });
}

function setupVariants() {
  const dialog=$('#variantDialog'), grid=$('#variantGrid'), all=$('#allVariants');
  const status=$('#variantStatus'), light=$('#variantLight'), save=$('#saveVariants');
  const shapeNames=Object.fromEntries($$('[data-shape]').map(b=>[b.dataset.shape,b.textContent.trim()]));
  const styles=Object.fromEntries(Array.from($('#reliefStyle').options,o=>[o.value,o.text]));
  const tabs=$$('[data-set]');
  const slots=[];
  // Settings outside these three axes are shared by the whole comparison.
  const key=cfg=>[cfg.shape,cfg.rim,cfg.style].join('/');
  const picked=new Map();
  const pageSize=8;
  let review=[], page=0, inFlight;
  let snapshot, cards=[], generation=0, round=0, set='mix', generating=false;
  let saving=false, stop=false, camera, dragStart, redraw;
  function paint() {
    redraw=null;
    for(const card of cards)if(card.ready){
      Object.assign(card.model,camera);
      card.model.draw();
    }
  }
  function draw(){
    $('#variantPercent').textContent=Math.round(100*camera.zoom)+'%';
    if(!redraw)redraw=requestAnimationFrame(paint);
  }
  function home(){
    camera={rx:.105,ry:-.16,dx:0,dy:0,zoom:1,light:viewer.light,color:viewer.color.slice()};
    light.value=camera.light;progress(light);draw();
  }
  function zoomBy(factor){
    camera.zoom=clamp(camera.zoom*factor,.65,3.5);
    draw();
  }
  $('#variantsPlus').onclick=()=>zoomBy(1.2);
  $('#variantsMinus').onclick=()=>zoomBy(1/1.2);
  $('#variantPercent').onclick=()=>{camera.zoom=1;camera.dx=camera.dy=0;draw()};
  $('#variantsHome').onclick=home;
  light.oninput=()=>{camera.light=+light.value;progress(light);draw()};

  function remember(c){
    if(!c.check.checked)picked.delete(key(c.settings));
    else picked.set(key(c.settings),c.settings);
  }
  function controlsState(){
    dialog.setAttribute('aria-busy',String(saving||generating));
    const available=cards.filter(c=>!c.failed);
    const count=available.filter(c=>c.check.checked).length;
    all.checked=!!count&&count===available.length;
    all.indeterminate=!!count&&!all.checked;
    all.disabled=saving||!available.length;
    for(const c of cards){
      c.el.classList.toggle('selected',c.check.checked);
      c.check.disabled=saving||c.failed;
      c.apply.disabled=saving||!c.ready;
    }
    $('#variantCount').textContent='Всего выбрано · '+picked.size;
    $('#clearPicks').hidden=!picked.size;
    $('#clearPicks').disabled=saving;
    save.disabled=saving||generating||!picked.size;
    $('#closeVariants').disabled=$('#variantFormat').disabled=$('#remix').disabled=saving;
    tabs.forEach(b=>b.disabled=saving||(b.dataset.set==='picked'&&!picked.size));
    $('#prevPicked').disabled=saving||page===0;
    $('#nextPicked').disabled=saving||(page+1)*pageSize>=review.length;
  }
  all.onchange=()=>{
    for(const c of cards){
      c.check.checked=all.checked&&!c.failed;
      remember(c);
    }
    controlsState();
  };
  $('#clearPicks').onclick=()=>{
    picked.clear();
    cards.forEach(c=>c.check.checked=false);
    controlsState();
  };
  function addSlot(){
    const el=document.createElement('div');
    el.className='variantCard';
    el.innerHTML=`
      <div class="variantImage">
        <canvas aria-hidden="true"></canvas>
        <div class="variantMessage"></div>
        <span class="variantCurrent">Текущая</span>
        <span class="variantWarning" hidden></span>
      </div>
      <label class="variantCheck"><input type="checkbox"></label>
      <div class="variantDesc">
        <div class="grow"><strong></strong><small></small></div>
        <button>Открыть</button>
      </div>`;
    grid.append(el);
    const get=s=>el.querySelector(s), image=get('.variantImage');
    const card={el,check:get('input'),apply:get('button'),image,msg:get('.variantMessage'),
      warn:get('.variantWarning'),model:new Viewer(get('canvas'),true)};
    card.check.onchange=()=>{remember(card);controlsState()};
    card.apply.onclick=()=>{
      if(saving||!card.ready)return;
      const chosen=card.settings;
      close();
      settings={...chosen};
      personalOpen=false;
      setMode('model');
    };
    image.onwheel=e=>{e.preventDefault();zoomBy(Math.exp(-e.deltaY*.0025))};
    image.onpointerdown=e=>{
      if(!card.ready||e.button!==0)return;
      image.setPointerCapture(e.pointerId);
      dragStart={x:e.clientX,y:e.clientY,view:{...camera},pan:e.shiftKey,moved:false};
    };
    image.onpointermove=e=>{
      if(!dragStart||!image.hasPointerCapture(e.pointerId))return;
      const dx=e.clientX-dragStart.x,dy=e.clientY-dragStart.y;
      if(!dragStart.moved&&Math.hypot(dx,dy)<4)return;
      dragStart.moved=true;
      if(dragStart.pan){
        camera.dx=dragStart.view.dx+dx;
        camera.dy=dragStart.view.dy+dy;
      }else{
        camera.ry=dragStart.view.ry+dx*.012;
        camera.rx=dragStart.view.rx+dy*.012;
      }
      draw();
    };
    image.onpointerup=e=>{
      if(dragStart&&!dragStart.moved&&image.hasPointerCapture(e.pointerId))card.check.click();
      dragStart=null;
    };
    image.onlostpointercapture=()=>dragStart=null;
    slots.push(card);
  }
  function prepare(card,cfg){
    card.settings=cfg;
    card.ready=card.failed=false;
    card.check.checked=picked.has(key(cfg));
    card.el.hidden=false;
    card.model.canvas.hidden=true;
    card.msg.hidden=false;
    card.warn.hidden=true;
    card.msg.innerHTML='<span class="spinner"></span>';
    card.el.querySelector('.variantCurrent').hidden=key(cfg)!==key(snapshot.settings);
    const shape=shapeNames[cfg.shape], style=styles[cfg.style], rim=rims[cfg.rim];
    const title=set==='rims'?rim:set==='styles'?style:shape;
    const detail=set==='rims'?[shape,style]:set==='styles'?[shape,rim]:[rim,style];
    const name=title+' · '+detail.join(' · ');
    card.el.querySelector('strong').textContent=title;
    card.el.querySelector('small').textContent=detail.join(' · ');
    card.el.querySelector('.variantDesc').title=name;
    card.check.ariaLabel='Выбрать — '+name;
    card.apply.ariaLabel='Открыть в редакторе — '+name;
    card.apply.title='Открыть в редакторе';
    card.image.title=name;
  }
  function result(card,data){
    card.msg.hidden=true;
    try{
      if(data.error)throw Error(data.error);
      card.model.canvas.hidden=false;
      Object.assign(card.model,camera);
      card.model.update(data);
      card.ready=true;
      const warnings=[data.warning,data.letterWarning];
      if(data.usedViews<snapshot.referenceCount&&snapshot.viewStrength>0)
        warnings.push('Учтено дополнительных ракурсов — '+data.usedViews+' из '+snapshot.referenceCount+'.');
      const issue=warnings.filter(Boolean).join(' ');
      if(issue){
        card.warn.hidden=false;
        card.warn.textContent=data.letterHeight>0&&data.letterHeight<2.9?'Мелкие буквы':
          data.letterWarning?'Буквы '+fmt(data.letterHeight)+' мм':'Проверьте портрет';
        card.warn.title=issue;
      }
      card.image.title=data.dims.map(fmt).join(' × ')+' мм';
    }catch(error){
      card.msg.hidden=false;
      card.msg.textContent=error.message||String(error);
      card.failed=true;card.check.checked=false;
      card.model.canvas.hidden=true;
    }
    remember(card);
  }
  function clear(){
    ++generation;
    generating=false;
    dragStart=null;
    for(const c of cards){
      c.el.hidden=true;
      c.model.clear();
    }
    cards=[];
  }
  async function generate(next, pageNumber=0){
    if(saving)return;
    clear();
    const id=generation;
    generating=true;
    // Keep the review pages stable while unchecking individual cards.
    if(next==='picked'&&next!==set)review=Array.from(picked.values());
    page=pageNumber;
    set=grid.dataset.set=next;
    tabs.forEach(b=>b.ariaPressed=String(b.dataset.set===set));
    $('#remix').hidden=set!=='mix';
    $('#pickedPages').hidden=set!=='picked'||review.length<=pageSize;
    $('#pickedPage').textContent=(page+1)+' / '+Math.ceil(review.length/pageSize);
    $('#batchInfo').hidden=true;
    const configs=set==='picked'?review.slice(page*pageSize,(page+1)*pageSize):variantSettings(snapshot.settings,set,round);
    grid.dataset.rows=configs.length>3?2:1;
    grid.dataset.columns=Math.ceil(configs.length/grid.dataset.rows);
    while(slots.length<configs.length)addSlot();
    cards=slots.slice(0,configs.length);
    cards.forEach((card,i)=>prepare(card,configs[i]));
    controlsState();
    status.textContent='Строим модели…';
    // Rapid set changes never enqueue more than one outdated pair.
    if(inFlight)await inFlight;
    if(generation!==id)return;
    for(let i=0;i<configs.length;i+=2){
      const variants=configs.slice(i,i+2);
      inFlight=bridge({...snapshot,cmd:'variants',variants}).catch(err=>({error:err.message||String(err)}));
      const reply=await inFlight;
      inFlight=null;
      // A newer set or a closed dialog owns the slots now.
      if(generation!==id)return;
      variants.forEach((_,j)=>result(cards[i+j],reply.variants?.[j]||{error:reply.error||'Нет данных модели.'}));
      status.textContent='Готово '+cards.filter(c=>c.ready).length+' из '+cards.length+'…';
      controlsState();
    }
    generating=false;
    const failed=cards.filter(c=>c.failed).length;
    status.textContent=failed?'Не удалось построить '+failed+' из '+cards.length+'. Остальные варианты доступны.':
      'Потяните мышью для поворота всех моделей. Нажмите на модель для выбора.';
    controlsState();
  }
  function close(){
    if(saving)return;
    clear();snapshot=null;picked.clear();review=[];
    dialog.setAttribute('aria-busy','false');
    dialog.close();
  }
  dialog.oncancel=e=>{e.preventDefault();close()};
  $('#closeVariants').onclick=close;
  $('#variants').onclick=async()=>{
    if(working||pendingStroke||dialog.open)return;
    if(timer)await run();
    if(working||!loaded||$('dialog[open]'))return;
    snapshot=state();round=0;
    dialog.showModal();
    home();generate('mix');
  };
  tabs.forEach(b=>b.onclick=()=>{
    if(b.dataset.set!==set)generate(b.dataset.set);
  });
  $('#remix').onclick=()=>{round=(round+1)%7;generate('mix')};
  $('#prevPicked').onclick=()=>generate('picked',page-1);
  $('#nextPicked').onclick=()=>generate('picked',page+1);

  const info=$('#batchInfo'), message=$('#batchText'), cancel=$('#stopVariants');
  const reveal=$('#revealVariants'), hide=$('#hideBatchInfo');
  hide.onclick=()=>info.hidden=true;
  reveal.onclick=()=>bridge({cmd:'revealVariants'});
  cancel.onclick=()=>{
    stop=true;cancel.disabled=true;
    message.textContent='Останавливаем после текущего файла…';
  };
  save.onclick=async()=>{
    const chosen=Array.from(picked.values());
    if(!chosen.length||generating||saving)return;
    const format=$('#variantFormat').value;
    const formats=format==='all'?['3mf','svg','layers']:[format];
    saving=true;stop=false;
    controlsState();
    info.hidden=reveal.hidden=hide.hidden=cancel.hidden=true;
    info.classList.remove('issue');
    let folder, written=0, done=0;
    const total=chosen.length*formats.length, errors=[];
    try{
      const answer=await bridge({cmd:'variantsFolder',settings:snapshot.settings});
      if(answer.cancelled)return;
      if(!answer.folder)throw Error(answer.error||'Не удалось создать папку.');
      folder=answer.folder;
      info.hidden=cancel.hidden=cancel.disabled=false;
      for(const [i,cfg] of chosen.entries()){
        for(const format of formats){
          if(stop)break;
          const name=shapeNames[cfg.shape]+' · '+({svg:'SVG по тонам',layers:'SVG по высоте','3mf':'3MF'})[format];
          message.textContent='Сохраняем '+(done+1)+' из '+total+' — '+name;
          const res=await bridge({...snapshot,cmd:'variantFile',index:i+1,settings:cfg,format});
          if(res.saved)written++;
          else errors.push((i+1)+'. '+name+' — '+(res.error||'Ошибка сохранения.'));
          done++;
        }
        if(stop)break;
      }
    }catch(error){
      errors.push(error.message||String(error));
    }finally{
      if(folder){
        try{await bridge({cmd:'variantsDone'})}catch(error){errors.push(error.message||String(error))}
      }
      saving=false;controlsState();
      if(folder||errors.length){
        info.hidden=hide.hidden=false;
        reveal.hidden=!folder;cancel.hidden=true;
        info.classList.toggle('issue',!!errors.length);
        const summary=(stop&&done<total?'Остановлено. ':'')+'Сохранено файлов — '+written+' из '+total;
        message.textContent=[folder?summary+' в папке «'+folder+'».':'',...errors].join(' ');
      }
    }
  };
}
