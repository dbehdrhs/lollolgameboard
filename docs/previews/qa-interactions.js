setTimeout(()=>{
 const root=document.getElementById('lollolfc-workspace-preview');
 const checks=[];const assert=(name,v)=>{checks.push({name,pass:!!v});};
 const variants=[...root.querySelectorAll('[data-variant]')];
 for(const variant of variants){
  variants.forEach(v=>v.hidden=v!==variant);
  const a=variant.querySelector('.fc-app');
  a.querySelector('button[data-mobile="board"]').click();
  a.querySelector('[data-time="534"]').click();
  assert('scene seeks both clocks', [...a.querySelectorAll('[data-video-time],[data-master-time]')].every(n=>n.textContent==='08:54.0'));
  a.querySelector('[data-step="-0.5"]').click();
  assert('half-second move',a.querySelector('[data-master-time]').textContent==='08:53.5');
  a.querySelector('[data-time="522"]').click();
  const before=a.querySelector('[data-field="board"]').innerHTML;
  a.querySelector('[data-mode="tactics"]').click();
  assert('tactics tools shown',!a.querySelector('[data-move-row]').hidden);
  const tactic=a.querySelector('[data-field="board"]').innerHTML;
  a.querySelector('[data-move="-0.04,0"]').click();
  assert('tactic player moves',tactic!==a.querySelector('[data-field="board"]').innerHTML);
  a.querySelector('[data-mode="analysis"]').click();
  assert('analysis original preserved',before===a.querySelector('[data-field="board"]').innerHTML);
  assert('tactics tools hidden',getComputedStyle(a.querySelector('[data-move-row]')).display==='none');
  a.querySelector('button[data-mobile="board"]').click();
  assert('mobile selection preserves time',a.querySelector('.fc-range').value==='522');
  a.querySelector('button[data-mobile="video"]').click();
  a.querySelector('[data-save]').click();
  assert('save labelled demo',a.querySelector('[data-data-status]').textContent.includes('실제 파일에는 저장하지 않음'));
 }
 variants.forEach((v,i)=>v.hidden=i!==0);
 if(innerWidth<640)variants[0].querySelector('button[data-mobile="board"]').click();
 setTimeout(()=>{
  assert('no page horizontal overflow',document.documentElement.scrollWidth<=innerWidth);
  const result=document.createElement('pre');result.id='qa-result';result.textContent=JSON.stringify({width:innerWidth,checks,passed:checks.every(c=>c.pass)});result.hidden=true;document.body.append(result);
 },200);
},300);
