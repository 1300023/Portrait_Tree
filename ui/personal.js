'use strict';
const personalDefaults={inscription:'',year:'',typeface:'sans',letter_size:5,lettering:'raised',
  placement:'bottom',symbol:'none',symbol_place:'sides'};
let personalOpen=false;
function personalState(){
  const personal=personalOpen&&mode!=='edit'&&mode!=='print';
  const text=!!(settings.inscription.trim()||settings.year);
  const added=text||settings.symbol!=='none';
  $('aside').classList.toggle('personal',personal);
  $('#personalPanel').hidden=!personal;
  $('#customize').ariaExpanded=String(personal);
  $('#customize').textContent=personal?'Готово ✓':added?'Имя и декор ✓':'Имя и декор';
  $('#customize').classList.toggle('active',!!added);
  $('#badgeRow').hidden=!text||settings.symbol==='none';
  for(const key of ['inscription','year','typeface','letter_size','placement','symbol_place']){
    const el=$('#'+key);
    if(el.value!==String(settings[key]))el.value=settings[key];
  }
  $$('[data-lettering]').forEach(b=>b.ariaPressed=String(b.dataset.lettering===settings.lettering));
  $$('[data-symbol]').forEach(b=>{
    const checked=b.dataset.symbol===settings.symbol;
    b.ariaPressed=String(checked);
    if(checked)$('#badgeName').textContent=b.title;
  });
  $('#letterSizeText').textContent=fmt(settings.letter_size)+' мм';
  progress($('#letter_size'));
  if(!text)$('#letterHint').hidden=true;
}
function setupPersonal(){
  function open(on){
    personalOpen=on;
    if(on&&mode==='photo')setMode('model');
    personalState();
    $('aside').scrollTop=0;
    if(on)$('#inscription').focus({preventScroll:true});
  }
  $('#customize').onclick=()=>open(!personalOpen);
  $('#finishLabel').onclick=()=>open(false);
  function change(key,value,delay=0){
    settings[key]=value;
    $('#letterHint').hidden=true;
    if(mode==='photo'){mode='model';resetCamera()}
    showState();renderSoon(delay);
  }
  for(const id of ['inscription','year']){
    const el=$('#'+id);
    el.oninput=e=>{
      if(e.isComposing)return;
      const clean=id==='year'?el.value.replace(/[^0-9]/g,''):el.value;
      change(id,clean,270);
    };
    el.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){el.blur();run()}};
  }
  for(const key of ['placement','typeface','symbol_place']){
    $('#'+key).onchange=e=>change(key,e.target.value);
  }
  $('#letter_size').oninput=e=>change('letter_size',+e.target.value,145);
  $$('[data-lettering]').forEach(b=>b.onclick=()=>change('lettering',b.dataset.lettering));
  $$('[data-symbol]').forEach(b=>{
    b.ariaLabel=b.title;
    b.onclick=()=>change('symbol',b.dataset.symbol);
  });
  $('#resetLabel').onclick=()=>{
    Object.assign(settings,personalDefaults);showState();run();
  };
}
