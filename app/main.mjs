import {freshProject,frameAt,putFrame,makeTactic,History,clone,clamp,stamp,validateProject} from './model.mjs';
import {shortcutFor,suppressSpaceKeyup,seekTarget} from './shortcuts.mjs';
import {AB_EMPTY,canLoop,setA,setB,toggleLoop,loopTarget} from './ab_loop.mjs';
import {createAutoOverlay} from './auto_overlay.mjs';
import {createFieldView,landmarks,homography,CALIB_HELP} from './field_view.mjs';
import {applyH} from './topview_core.mjs';
import {createPlayerOverlay} from './player_overlay.mjs';
import {createTimeline} from './timeline.mjs';
import {createCoachOverlay} from './coach_overlay.mjs';
import {createMinimap} from './minimap.mjs';
import {createTopView} from './topview.mjs';
import {notesInRange} from './coach_core.mjs';
import {createYouTubeMedia} from './yt_media.mjs';
import {parseYouTubeId,parseStart,linkFor,linkForQuarter} from './yt_core.mjs';
import {RANGE_COLORS,rangeGlyph,defaultRangeName,nextColor,rangeInfo} from './timeline_core.mjs';
import {loadRelease,createFeatureGate} from './release.mjs';
import {createRealtime} from './realtime.mjs';
import {parseMatches,matchModel,storageKey,videoItem,matchSearch,matchBases} from './match_core.mjs';
import {createMatchDrawer} from './match_drawer.mjs';
const $=id=>document.getElementById(id), video=$('video');
// #40 YouTube 링크 재생: video 요소를 YouTube 재생기 덮개로(다른 모듈보다 먼저, 화면 갱신 콜백을 옮길 수 있게)
let ytMedia=null,ytSel=null;try{ytMedia=window.__yt=createYouTubeMedia(video,{notice:(m,e)=>notice(m,e),onFail:e=>ytFailed(e)});}catch(error){console.warn('YouTube 재생을 준비하지 못했습니다',error);}
// #36 개발 모드: 주소 ?dev=1일 때만(저장하지 않음). 기본은 서비스 모드 — data-tier=dev 요소는 CSS로 숨기고 효과도 끈다.
const DEV=new URLSearchParams(location.search).get('dev')==='1';document.documentElement.dataset.mode=DEV?'dev':'service';
if(!DEV)for(const id of ['player-boxes','field-balltrack-ft']){const el=document.getElementById(id);if(el)el.checked=false;}
// #47 기능 스위치(app/release.json): live / experimental / hidden. 파일이 없거나 깨지면 지금 화면 그대로. 다른 모듈을 만들기 전에 읽는다
const feat=window.__features=createFeatureGate(await loadRelease({search:location.search,dev:DEV}));
if(feat.rel.problems.length)console.info('[#47 release]',feat.rel.problems.join(' · '));
// #23 여러 경기(release.json multi-view, 개발 설정에서만): ?match=<id>가 경기 목록(app/auto/matches.json)에 있으면 그 경기를 연다.
// 기능이 꺼져 있거나 목록에 없으면 기본 경기(원스FC) 그대로(경기 목록도 받지 않는다)
const MATCH_PARAM=new URLSearchParams(location.search).get('match');
if(MATCH_PARAM&&feat.state('multi-view')!=='hidden')feat.setOptIn('multi-view',true); // 경기를 고르면 새로 불러오므로 실험 켜기 칸 상태를 주소로 잇는다
let matchList=null;
async function loadMatches(){
  if(!matchList)try{const r=await fetch('/app/auto/matches.json',{cache:'no-store'});matchList=r.ok?parseMatches(await r.json()).matches:[];}catch{matchList=[];}
  return matchList;
}
const MATCH=MATCH_PARAM&&feat.on('multi-view')?(await loadMatches()).find(m=>m.id===MATCH_PARAM)||null:null;
const MATCH_M=matchModel(MATCH),QS=MATCH_M.quarters;
const MB=matchBases(MATCH); // #64 경기별 분석 자료(app/auto/<id>/, v5/). 없으면 null
const NO_DATA=MATCH?{base:MB?MB.v5:'/app/auto/none/'}:{};
// #64·#65 미니맵 출처(개발 패널, ?src=ab|i|t): 통합(A+B)은 채택한 app/auto/<id>/v5t2/(#65 추적 단위, PM 12-10). 옛 판 v5i/(#64 프레임 단위)·v5t/는 견주기용. 작전판 미니맵(fieldView)에만 쓴다(선수 표시·탑뷰·타임라인은 A 자료 그대로)
const SRC_DIRS={ab:'v5t2/',i:'v5i/',t:'v5t/',t3:'v5t3/',f:'v5f/'}; // t3 = 빠진 점 채우기 후보(12-12 판정 1·4를 어겨 채택 안 됨, 견주기용), f = v5t2 + 시간 보간(#68)
const SRC_AB=DEV&&MB&&feat.on('minimap-ab')?(SRC_DIRS[new URLSearchParams(location.search).get('src')]?new URLSearchParams(location.search).get('src'):null):null;
 // 다른 경기: 원스FC 쿼터 파일을 받지 않는다(자료 없는 경기는 없는 폴더 → 모두 없음)
const AUTO_BASE=MATCH?{base:MB?MB.auto:'/app/auto/none/'}:{}; // 작전판 v4·팀 파일 폴더
let syncQ=null,multiView=null; // 다른 경기: 쿼터 → 시점 자료(sync_core 구조), 지금 쿼터의 시점 화면
const createMultiView=MATCH?(await import('./multiview.mjs')).createMultiView:null; // 기본 경기는 시점 화면 모듈을 받지 않는다
const KEY=storageKey('lollolfc-local-mvp-v1',MATCH?.id);
const POS_KEY=KEY+':pos'; // #27 P0-2: 마지막 쿼터·시각(프로젝트 자료와 따로, 프로젝트 JSON 형식은 그대로)
let posReady=false,lastPosSave=0;
function savePos(force){
  if(!posReady||!(video.duration>0))return;
  const t=performance.now();
  if(!force&&t-lastPosSave<2000)return;
  lastPosSave=t;
  try{
    localStorage.setItem(POS_KEY,JSON.stringify({quarter,time:+(video.currentTime||0).toFixed(2),at:Date.now()}));
  }catch{/* 사생활 보호 창 등: 저장 못 해도 계속 */}
}
const uid=()=>crypto.randomUUID();
const format=t=>{
  const c=Math.round(Math.max(0,t||0)*100);
  return `${String(Math.floor(c/6000)).padStart(2,'0')}:${((c%6000)/100).toFixed(2).padStart(5,'0')}`;
}; // 센티초로 먼저 반올림(59.999 → 01:00.00, 00:60.00 방지)
let project=freshProject(MATCH_M),
  videos=[],
  quarter=1,
  mode='analysis',
  viewMode='2d',
  view3d={preset:'quarter',tilt:52,yaw:-4,zoom:.92},
  tacticId='',
  selected='',
  pending=null,
  arrowStart=null,
  drag=null,
  editingScene=null,
  storageBlocked=false;
const history=new History();
function notice(message,error=false){$('notice').textContent=message;$('notice').classList.toggle('error',error);$('notice').setAttribute('role',error?'alert':'status');}
function savedView(value){
  const source=value&&typeof value==='object'?value:{};
  const number=(key,fallback,min,max)=>typeof source[key]==='number'&&Number.isFinite(source[key])&&source[key]>=min&&source[key]<=max?source[key]:fallback;
  return {preset:['top','quarter','side','custom'].includes(source.preset)?source.preset:'quarter',tilt:number('tilt',52,0,88),yaw:number('yaw',-4,-180,180),zoom:number('zoom',.92,.65,1.2)};
}
const quarterLabel=v=>v.views?`${v.quarter}Q · 시점 ${v.views} · ${format(v.duration)}`:`${v.quarter}Q · ${format(v.duration)}`;
async function loadMatchVideos(){
  syncQ=new Map();
  for(const x of MATCH.quarters){
    const r=await fetch('/app/auto/'+x.sync,{cache:'no-store'});
    if(!r.ok)throw Error(`시점 자료 ${x.sync}를 읽지 못했습니다. python.exe -m analysis.sync23 export를 실행해 주세요.`);
    syncQ.set(x.q,(await r.json()).quarter);
  }
  videos=MATCH.quarters.map(x=>videoItem(x.q,syncQ.get(x.q)));
  $('quarter').replaceChildren(...videos.map(v=>new Option(quarterLabel(v),v.quarter)));
}
async function loadVideos(){
  if(MATCH)return loadMatchVideos();
  const response=await fetch('/api/videos');
  if(!response.ok)throw Error('영상 목록 요청 실패');
  videos=await response.json();
  if(!videos.length)throw Error('로컬 영상이 없습니다. 파일 › 분석용 영상 가져오기를 보고 YouTube Studio에서 받은 영상을 video/에 넣어 주세요.');
  $('quarter').replaceChildren(...videos.map(v=>new Option(`${v.quarter}Q · ${format(v.duration)}`,v.quarter)));
}
function qdata(){return project.quarters[quarter];}
function now(){return stamp(video.currentTime||0);}
function tactic(){return qdata().tactics.find(t=>t.id===tacticId);}
function frame(){return frameAt(qdata(),now());}
function positions(){return mode==='tactics'?(tactic()?.positions||[]):frame().positions;}
function motionFor(id,time=now()){
 const frames=[...qdata().frames].sort((a,b)=>a.time-b.time),
   before=[...frames].reverse().find(f=>f.time<time-.021&&f.positions.some(p=>p.id===id)),
   after=frames.find(f=>f.time>time+.021&&f.positions.some(p=>p.id===id));
 if(!before||!after||after.time-before.time>2.5)return {speed:null,heading:null};
 const a=before.positions.find(p=>p.id===id),b=after.positions.find(p=>p.id===id),dt=after.time-before.time,dx=b.x-a.x,dy=b.y-a.y;
 return {speed:Math.hypot(dx,dy)/dt,heading:(Math.atan2(dx,-dy)*180/Math.PI+360)%360};
}
function storage(){
 if(storageBlocked){$('save-state').textContent='저장 오류 자료 유지 중 · JSON으로 백업하세요';$('save-state').classList.add('error');return;}
 try{
   localStorage.setItem(KEY,JSON.stringify({project,quarter,time:now(),viewMode,view3d}));
   $('save-state').textContent=`이 브라우저에 저장됨 · ${new Date().toLocaleTimeString('ko-KR')}`;
   $('save-state').classList.remove('error');
 }
 catch{ $('save-state').textContent='브라우저 저장 실패 · JSON으로 백업하세요';$('save-state').classList.add('error');notice('저장 공간/권한을 확인해 주세요. 작업은 현재 탭에 있으며 JSON으로 내보낼 수 있습니다.',true);}
}
function mutate(action){
  const before=clone(project);
  try{
    action();
    project=validateProject(project,videos,MATCH_M);
    history.push(before);
    storage();
    renderAll();
  }catch(error){
    project=before;
    notice(error.message,true);
  }
}
function setPositions(next){mutate(()=>{if(mode==='tactics'){if(!tactic())throw Error('먼저 작전을 만들어 주세요.');tactic().positions=clone(next);}else putFrame(qdata(),now(),next);});}
// #32 항목 5: 작전으로 옮길 배치가 없을 때 안내(비활성 버튼을 누르라고 하지 않는다)
function noTacticSourceHint(){
  return qdata().frames.length?'이 시각에는 수동 위치 기록이 없습니다. 영상 분석 모드에서 기록이 있는 시각(수동 기록 › 이 쿼터의 기록 시각)으로 옮긴 뒤 작전을 만들어 주세요.':'작전으로 옮길 수동 위치 기록이 아직 없습니다. 영상 분석 모드의 \'수동 기록\'에서 선수 위치를 먼저 기록해 주세요.';
}
function setMode(next){
 mode=next;if(next==='tactics')video.pause();pending=null;arrowStart=null;selected='';renderAll();
 if(next==='tactics'&&!tactic())notice(frame().positions.length?'작전 패널에서 \'현재 배치로 작전 만들기\'를 누르거나 저장된 작전을 골라 주세요.':noTacticSourceHint());
} // #32 장면 열기·기록 시각 버튼의 setMode('analysis')는 재생 상태를 바꾸지 않는다. 작전 구상은 기준 영상을 고정하려고 멈춘다.
function seek(time){
  if(mode==='tactics'){
    notice('작전의 기준 영상은 고정됩니다. 영상 분석 모드에서 시각을 바꿔 주세요.');
    return;
  }const duration=video.duration||videos.find(v=>v.quarter===quarter)?.duration||0;
  video.currentTime=Math.max(0,Math.min(duration,Number(time)||0));
  selected='';
  pending=null;
  renderAll();
} // #27 P1-4: 이동은 재생/정지 상태를 바꾸지 않는다(버튼·키·타임라인 같은 동작)
function clearSceneForm(){editingScene=null;$('scene-title').value='';$('scene-note').value='';$('save-scene').textContent='장면 저장';$('scene-anchor').textContent='현재 영상 시각에 저장';}
function loadQuarter(q,time=0){
 posReady=false; // 새 쿼터 영상이 원하는 시각에 도착한 뒤에만 위치를 저장한다
 quarter=Number(q);mode='analysis';tacticId='';selected='';pending=null;arrowStart=null;history.clear();clearSceneForm();ab=AB_EMPTY; // 쿼터를 바꾸면 이전 영상의 반복 구간 해제(#21)
 const item=videos.find(v=>v.quarter===quarter);if(!item)return;
 $('quarter').value=quarter;$('video-name').textContent=item.name;$('video-info').textContent=DEV?(item.width?`${item.width}×${item.height} · `:'')+`${item.fps}fps`:'';$('video-loading').hidden=false;
 const yl=ytSource(quarter);
 if(yl){
   $('video-name').textContent=`YouTube ${yl.id} · `+(yl.quarter?`${yl.quarter}Q 분석 자료와 맞춤`:'분석 자료 없음');
   $('video-info').textContent=`${quarter}Q · YouTube 링크`;
   ytMedia.useYouTube(yl.id,{offset:yl.offset||0}).then(()=>{
     ytRetried=false;
   }).catch(e=>{
     if(!ytMedia.active()||e.code!==undefined)ytFailed(e);
   });
 }
 else{ytMedia?.useFile();video.src='/video/'+encodeURIComponent(item.name);video.load();}
 if(MATCH){multiView?.destroy();multiView=window.__multiView=createMultiView({wrap:video.parentElement,video,quarter:syncQ.get(quarter),panel:$('mv-panel'),
   src:f=>'/'+f.split('/').map(encodeURIComponent).join('/')});
  for(const el of [$('mv-panel'),multiView.side])el.onclick=()=>fieldView?.refresh();} // 크게 볼 시점을 바꾸면 작전판 시야 표시도 바로 바꾼다(#65)
 video.onloadedmetadata=()=>{
   video.currentTime=Math.max(0,Math.min(video.duration,time));
   video.playbackRate=Number($('speed').value);
   $('timeline').max=video.duration;
   $('time-input').max=video.duration;
   $('duration').textContent='/ '+format(video.duration);
   renderAll();
   ;
   video.addEventListener('seeked',()=>{
     posReady=true;
     savePos(true);
   },{once:true})
 };
 renderAll();
}
function addTool(team){
  if(mode==='tactics'&&!tactic())return;
  video.pause();
  const number=$('number').value.trim();
  if(team!=='ball'&&!/^\d{1,2}$/.test(number)){
    notice('등번호는 0–99 사이의 숫자를 입력해 주세요.',true);
    return;
  }pending={team,number:team==='ball'?'공':String(Number(number)),id:team==='ball'?'ball':`${team}-${Number(number)}`};
  arrowStart=null;
  notice(`${team==='home'?'A팀':team==='away'?'B팀':'공'} ${team==='ball'?'':number+'번'}을 놓을 위치를 판에서 클릭해 주세요.`);
  $('cancel-tool').hidden=false;
}
function point(event){
  const rect=$('pitch').getBoundingClientRect();
  return {x:Math.max(.03,Math.min(.97,(event.clientX-rect.left)/rect.width)),y:Math.max(.04,Math.min(.96,(event.clientY-rect.top)/rect.height))};
}
function moveSelected(dx,dy){
  if(!selected)return;
  video.pause();
  const next=positions(),p=next.find(p=>p.id===selected);
  if(!p)return;
  if(p.predicted){
    notice('예상 위치는 직접 수정할 수 없습니다. 현재 영상 시각의 실제 위치를 먼저 기록해 주세요.',true);
    return;
  }p.x=clamp(p.x+dx);
  p.y=clamp(p.y+dy);
  setPositions(next);
}
function renderBoard(){
 const current=positions(),observed=mode==='tactics'?false:frame().kind!=='empty',predicted=current.some(position=>position.predicted);
 const status=mode==='tactics'?`가상 작전 · 기준 ${format(tactic()?.anchor)}`:predicted?`실제 기록 + 예상 보간 · ${format(now())}`:observed?`실제 분석 기록 · ${format(now())}`:'';
 $('board-status').textContent=status;$('pitch-empty').hidden=!!current.length;$('tokens').replaceChildren();
 for(const p of current){
   const button=document.createElement('button');
   const motion=p.team==='ball'?{heading:null,speed:null}:motionFor(p.id,now());
   const heading=p.heading??motion.heading,gaze=p.gaze??heading;
   button.className='token '+p.team+(p.predicted?' predicted':'');
   button.type='button';
   button.dataset.uid=p.id;
   button.style.left=p.x*100+'%';
   button.style.top=p.y*100+'%';
   button.title=p.predicted?'예상 위치 · 앞뒤 분석 기록으로 보간됨':`실제 분석 기록${motion.speed==null?'':` · 속도 ${motion.speed.toFixed(3)} 필드/초`}`;
   button.setAttribute('aria-label',`${p.predicted?'예상 위치 ':''}${p.team==='home'?'A팀':p.team==='away'?'B팀':'공'} ${p.team==='ball'?'':p.number+'번'}`);
   button.setAttribute('aria-pressed',String(p.id===selected));
   if(p.team!=='ball'&&heading!=null){
     button.style.setProperty('--heading',`${heading}deg`);
     button.style.setProperty('--gaze',`${gaze??heading}deg`);
     const direction=document.createElement('i');
     direction.className='direction-line';
     const gazeCone=document.createElement('i');
     gazeCone.className='gaze-cone';
     button.append(direction,gazeCone);
   }const label=document.createElement('span');
   label.className='token-label';
   label.textContent=p.predicted?'~'+p.number:p.number;
   button.append(label);
   $('tokens').append(button);
 }
 $('arrow-lines').replaceChildren();
 if(mode==='tactics')for(const a of tactic()?.arrows||[]){
   const line=document.createElementNS('http://www.w3.org/2000/svg','line');
   for(const key of ['x1','y1','x2','y2'])line.setAttribute(key,String(a[key]*100));
   $('arrow-lines').append(line);
 }
 $('roster').replaceChildren();
 for(const p of current){
   const b=document.createElement('button');
   b.className=p.predicted?'predicted':'';
   b.textContent=(p.predicted?'~':'')+(p.team==='home'?'A ':p.team==='away'?'B ':'')+p.number;
   b.setAttribute('aria-pressed',String(selected===p.id));
   b.onclick=()=>{
     selected=p.id;
     renderBoard();
   };
   $('roster').append(b);
 }
 if(!current.length){const p=document.createElement('span');p.className='empty-hint';p.textContent='먼저 선수나 공을 판에 배치하세요.';$('roster').append(p);}
 const sel=current.find(p=>p.id===selected),motion=sel&&sel.team!=='ball'?motionFor(sel.id,now()):{speed:null,heading:null},heading=sel?.heading??motion.heading,gaze=sel?.gaze??heading;
 $('selection-label').textContent=sel?(sel.predicted?'예상 ':'')+(sel.team==='home'?'A팀 ':sel.team==='away'?'B팀 ':'')+sel.number:'선택 없음';
 $('player-metrics').hidden=!sel||sel.team==='ball';
 $('heading-angle').value=heading??0;
 $('gaze-angle').value=gaze??heading??0;
 $('heading-value').textContent=heading==null?'-':`${Math.round(heading)}°`;
 $('gaze-value').textContent=gaze==null?'-':`${Math.round(gaze)}°`;
 $('speed-value').textContent=`속도: ${motion.speed==null?'-':motion.speed.toFixed(3)+' 필드/초'}${sel?.predicted?' · 예상 위치':''}`;
 $('save-metrics').disabled=!sel||sel.team==='ball'||sel.predicted;
 for(const id of ['move-left','move-up','move-down','move-right','delete-token'])$(id).disabled=!sel;
 $('cancel-tool').hidden=!pending&&arrowStart===null;
 $('record-frame').disabled=mode!=='analysis'||!current.length;
 $('copy-frame').disabled=mode!=='analysis'||!qdata().frames.some(f=>f.time<now()-.021);
 $('delete-frame').disabled=mode!=='analysis'||!qdata().frames.some(f=>Math.abs(f.time-now())<.021);
 const hasPrevious=qdata().frames.some(f=>f.time<now()-.021),hasNext=qdata().frames.some(f=>f.time>now()+.021);
 $('previous-frame').disabled=mode!=='analysis'||!hasPrevious;
 $('next-frame').disabled=mode!=='analysis'||!hasNext;
}
function renderScenes(){
 $('scene-list').replaceChildren();const scenes=[...qdata().scenes].sort((a,b)=>a.time-b.time);
 if(!scenes.length){const p=document.createElement('p');p.className='empty-hint';p.textContent='아직 저장한 장면이 없습니다.';$('scene-list').append(p);}
 for(const s of scenes){
   const row=document.createElement('div');
   row.className='scene-row';
   const open=document.createElement('button');
   open.dataset.scene=s.id;
   const time=document.createElement('span');
   time.className='scene-time';
   time.textContent=format(s.time);
   const title=document.createElement('span');
   title.textContent=s.title;
   const tag=document.createElement('span');
   tag.className='scene-tag';
   tag.textContent=s.tag;
   open.append(time,title,tag);
   open.onclick=()=>{
     setMode('analysis');
     seek(s.time);
     editingScene=s.id;
     $('scene-title').value=s.title;
     $('scene-note').value=s.note;
     $('scene-tag').value=s.tag;
     $('scene-anchor').textContent=`${quarter}Q · ${format(s.time)} 장면 수정`;
     $('save-scene').textContent='장면 수정 저장';
   };
   const del=document.createElement('button');
   del.textContent='삭제';
   del.setAttribute('aria-label',`${s.title} 장면 삭제`);
   del.onclick=()=>{
     mutate(()=>{
       qdata().scenes=qdata().scenes.filter(x=>x.id!==s.id);
     });
     if(editingScene===s.id)clearSceneForm();
   };
   row.append(open,del);
   $('scene-list').append(row);
 }
}
function renderRecords(){
 $('frame-list').replaceChildren();
 for(const f of qdata().frames){
   const b=document.createElement('button');
   b.textContent=format(f.time);
   b.dataset.frame=String(f.time);
   b.onclick=()=>{
     setMode('analysis');
     seek(f.time);
   };
   $('frame-list').append(b);
 }
 if(!qdata().frames.length)$('frame-list').textContent='기록 없음';
}
function renderTactics(){
 $('tactic-select').replaceChildren(new Option('작전 선택',''));for(const t of qdata().tactics)$('tactic-select').append(new Option(t.name,t.id));$('tactic-select').value=tacticId;
 if(document.activeElement!==$('tactic-name'))$('tactic-name').value=tactic()?.name||'';
 $('tactic-anchor').textContent=tactic()?`${quarter}Q ${format(tactic().anchor)}에서 복제 · 분석 원본 보존`:frame().positions.length?'분석 배치를 복제하면 원본과 분리된 작전이 생깁니다.':noTacticSourceHint(); // #32 항목 5
 for(const id of ['sync-tactic','rename-tactic','draw-arrow','clear-arrows','delete-tactic'])$(id).disabled=!tactic()||mode!=='tactics';
 $('create-tactic').disabled=!frame().positions.length; // #27 2회차: 작전 패널은 작전 구상 모드에만 보이므로 그 모드에서도 분석 배치로 만든다
}
function renderTime(){const t=video.currentTime||0;$('clock').textContent=format(t);timeline?.tick();if(document.activeElement!==$('time-input'))$('time-input').value=t.toFixed(2);}
let autoOverlay=null,timeline=null; // timeline: #33(아래에서 만든다)
function renderAll(){
 autoOverlay?.refresh();
 playerOverlay?.refresh?.();
 coachOverlay?.refresh?.();
 if(typeof renderTeamSettings==='function')renderTeamSettings();
 if(typeof renderFieldDims==='function'){
   renderFieldDims();
   fieldView?.refresh();
   renderCalib();
 }
 renderTime();renderBoard();renderScenes();renderRecords();renderTactics();
 $('pitch').classList.toggle('view-3d',viewMode==='3d');
 $('view-2d').setAttribute('aria-pressed',String(viewMode==='2d'));
 $('view-3d').setAttribute('aria-pressed',String(viewMode==='3d'));
 $('view-3d').textContent=viewMode==='3d'?'3D 보기 켜짐':'3D 보기'; // #26: 2D/3D는 단추 하나(누르면 켜고 다시 누르면 2D)로 합쳐 기본 화면 조작 20개 안에 [지시 그리기]를 둔다
 $('pitch').style.setProperty('--view-tilt',`${view3d.tilt}deg`);
 $('pitch').style.setProperty('--view-yaw',`${view3d.yaw}deg`);
 $('pitch').style.setProperty('--view-zoom',view3d.zoom);
 $('view-tilt').value=view3d.tilt;
 $('view-yaw').value=view3d.yaw;
 $('view-zoom').value=view3d.zoom;
 document.body.dataset.mode=mode;document.body.dataset.view=viewMode; // #27 2회차: 모드·보기별 패널(styles.css)
 $('analysis-mode').setAttribute('aria-pressed',String(mode==='analysis'));$('tactics-mode').setAttribute('aria-pressed',String(mode==='tactics'));
 for(const id of ['play','speed','quarter','time-input','seek','back','forward','back-small','forward-small','back-10','forward-10'])$(id).disabled=mode==='tactics';
 video.controls=mode!=='tactics'; // 브라우저 기본 컨트롤도 작전 구상 모드에서는 끈다(기준 영상 시각 고정)
 $('undo').disabled=!history.past.length;$('redo').disabled=!history.future.length;
 $('play').textContent=video.paused?'재생':'일시정지';
 renderLoop();renderRanges();timeline?.render();
}
// #21 A–B 구간 반복. 상태는 메모리에만 둔다(새로고침하면 해제, 프로젝트 JSON 형식 그대로).
let ab=AB_EMPTY,abWatching=false;
// #33 정보 줄: 구간이 있을 때만 [반복][저장][해제]. A·B 지정 버튼은 없앴다(막대 끌기, 손잡이, [ ] 키).
function renderLoop(){
  const c=canLoop(ab),off=mode==='tactics',t=$('ab-toggle'),has=ab.a!==null||ab.b!==null;
  $('ab-info').hidden=!has;
  {
    const nn=ab.a!==null&&ab.b!==null&&ab.b>ab.a?notesInRange(qdata().notes,ab.a,ab.b):0;
    $('ab-status').textContent=rangeInfo(ab,format)+(nn?` · 이 구간 안 지시 ${nn}개`:'');
  } // #26 3.3: 저장 구간과 지시는 따로, 겹치면 개수만
  $('ab-status').classList.toggle('on',ab.on);
 t.setAttribute('aria-pressed',String(ab.on));t.disabled=off||(!ab.on&&!c.ok);t.title=off?'작전 구상 모드에서는 쓸 수 없습니다.':ab.on?'반복 끄기(현재 위치부터 계속 재생)':c.ok?'B에 닿으면 A로 돌아가 반복':c.reason;
 $('ab-save').disabled=off||!c.ok;$('ab-clear').disabled=off;if(!has)$('ab-name-form').hidden=true;}
function applyLoop(r){ab=r.state;if(r.message)notice(r.message,!r.ok);renderLoop();timeline?.render();watchLoop();}
// 일반 seek()는 일시정지·선택 해제를 하므로 쓰지 않는다. 위치만 A로 옮기고 재생 상태는 그대로 둔다(seeked → renderAll로 작전판도 같은 장면).
function checkLoop(t,opts){if(mode==='tactics')return false;const to=loopTarget(ab,t,opts);if(to===null)return false;video.currentTime=to;return true;}
const halfFrame=()=>.5/(videos.find(v=>v.quarter===quarter)?.fps||25);
// timeupdate(약 250ms)만으로는 B를 넘어가므로 재생 중에는 프레임마다 확인한다(없으면 rAF).
function watchLoop(){if(abWatching||!ab.on||video.paused||mode==='tactics')return;abWatching=true;
 const step=t=>{abWatching=false;if(!ab.on||video.paused||mode==='tactics')return;checkLoop(t,{tolerance:halfFrame()});watchLoop();};
 if(typeof video.requestVideoFrameCallback==='function')video.requestVideoFrameCallback((_,m)=>step(m.mediaTime));else requestAnimationFrame(()=>step(video.currentTime));}
function setAKey(){applyLoop(setA(ab,video.currentTime));}
function setBKey(){
  const r=setB(ab,video.currentTime);
  if(r.ok&&r.state.a!==null&&!r.state.on){
    const on=toggleLoop(r.state);
    applyLoop(on.ok?{...on,message:r.message}:r);
  }else applyLoop(r);
} // ] : A가 있으면 반복을 켠다(3.4)
$('ab-toggle').onclick=()=>{const r=toggleLoop(ab);applyLoop(r);if(r.ok&&!ab.on)notice('반복을 껐습니다. 현재 위치부터 계속 재생합니다.');};
function clearLoop(){applyLoop({state:AB_EMPTY,message:'',ok:true});$('ab-name-form').hidden=true;notice('반복 구간을 해제했습니다.');timeline?.focusBar();} // 해제 뒤 초점은 메인 막대(#32 항목 7)
$('ab-clear').onclick=clearLoop;
// 저장: 이름 입력(기본 이름 '구간 N (01:00–01:08)') → quarters[q].ranges(선택 필드)
function openSaveForm(){
  if(!canLoop(ab).ok||mode==='tactics')return;
  const n=(qdata().ranges||[]).length+1;
  $('ab-name').value=defaultRangeName(n,ab.a,ab.b);
  $('ab-name-form').hidden=false;
  $('ab-name').focus();
  $('ab-name').select();
}
$('ab-save').onclick=openSaveForm;
$('ab-name-cancel').onclick=()=>{$('ab-name-form').hidden=true;$('ab-save').focus();};
$('ab-name-form').addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();$('ab-name-form').hidden=true;$('ab-save').focus();}});
$('ab-name-form').onsubmit=e=>{e.preventDefault();const name=$('ab-name').value.trim();if(!name){notice('구간 이름을 입력해 주세요.',true);return;}if(!canLoop(ab).ok)return;const id=uid();
 mutate(()=>{const Q=qdata();(Q.ranges||(Q.ranges=[])).push({id,name,a:+ab.a.toFixed(2),b:+ab.b.toFixed(2),color:nextColor(Q.ranges)});});
 if((qdata().ranges||[]).some(r=>r.id===id)){$('ab-name-form').hidden=true;notice(`구간 '${name}'을 저장했습니다.`);}};
function playRange(r){ab={a:r.a,b:r.b,on:true};const was=!video.paused;seek(r.a);if(!was)video.play().catch(e=>notice('재생을 시작하지 못했습니다: '+e.message,true));renderLoop();watchLoop();} // 띠·목록: 불러와 반복 재생
// 저장한 구간 목록: [재생][이름 바꾸기][색][삭제], 삭제는 5초 되돌리기
function noticeUndo(message,undo){
  notice(message);
  const b=document.createElement('button');
  b.type='button';
  b.className='notice-undo';
  b.textContent='되돌리기';
  b.onclick=()=>{
    undo();
    b.remove();
  };
  $('notice').append(' ',b);
  setTimeout(()=>b.remove(),5000);
}
function renderRanges(){const rs=qdata().ranges||[];$('range-panel').hidden=!rs.length;$('range-count').textContent=String(rs.length);
 if(document.activeElement?.closest?.('#range-list input'))return; // 이름 고치는 중에는 다시 그리지 않는다
 $('range-list').replaceChildren(...rs.map((r,i)=>{const row=document.createElement('div');row.className='range-row';row.style.setProperty('--rc',RANGE_COLORS[r.color]?.hex);
  const play=document.createElement('button');
  play.type='button';
  play.className='range-play';
  play.innerHTML='';
  const g=document.createElement('b');
  g.className='range-glyph';
  g.textContent=rangeGlyph(i);
  const nm=document.createElement('span');
  nm.textContent=r.name;
  const tm=document.createElement('small');
  tm.textContent=`${format(r.a)}–${format(r.b)}`;
  play.append(g,nm,tm);
  play.setAttribute('aria-label',`${r.name} 반복 재생`);
  play.onclick=()=>playRange(r);
  const ren=document.createElement('button');
  ren.type='button';
  ren.textContent='이름 바꾸기';
  ren.onclick=()=>{
    const inp=document.createElement('input');
    inp.value=r.name;
    inp.maxLength=100;
    inp.setAttribute('aria-label','새 구간 이름');
    nm.replaceWith(inp);
    inp.focus();
    inp.select();
    let done=false;
    const fin=ok=>{
      if(done)return;
      done=true;
      const v=inp.value.trim();
      if(ok&&v&&v!==r.name)mutate(()=>{
        const x=(qdata().ranges||[]).find(y=>y.id===r.id);
        if(x)x.name=v;
      });
      else renderRanges();
    };
    inp.onkeydown=e=>{if(e.key==='Enter'){
      e.preventDefault();
      fin(true);
    }else if(e.key==='Escape'){
      e.preventDefault();
      fin(false);
    }};
    inp.onblur=()=>fin(true);
  };
  const col=document.createElement('select');
  col.setAttribute('aria-label',`${r.name} 색`);
  RANGE_COLORS.forEach((c,k)=>col.append(new Option(`${rangeGlyph(k)} ${c.name}`,String(k))));
  col.value=String(r.color);
  col.onchange=()=>mutate(()=>{
    const x=(qdata().ranges||[]).find(y=>y.id===r.id);
    if(x)x.color=Number(col.value);
  });
  const del=document.createElement('button');
  del.type='button';
  del.textContent='삭제';
  del.setAttribute('aria-label',`${r.name} 삭제`);
  del.onclick=()=>{
    const q=quarter,copy=clone(r),at=i;
    mutate(()=>{
      qdata().ranges=(qdata().ranges||[]).filter(x=>x.id!==r.id);
    });
    noticeUndo(`구간 '${r.name}'을 지웠습니다.`,()=>{
      if(quarter!==q)return;
      mutate(()=>{
        const Q=qdata();
        Q.ranges=Q.ranges||[];
        if(!Q.ranges.some(x=>x.id===copy.id))Q.ranges.splice(Math.min(at,Q.ranges.length),0,copy);
      });
      notice('구간을 되돌렸습니다.');
    });
  };
  row.append(play,ren,col,del);return row;}));}
video.addEventListener('play',watchLoop);
video.addEventListener('ended',()=>{if(checkLoop(video.currentTime,{ended:true}))video.play().catch(e=>notice('반복 재생을 다시 시작하지 못했습니다: '+e.message,true));}); // B가 영상 끝인 경우
video.addEventListener('seeked',()=>savePos(true));
video.addEventListener('pause',()=>savePos(true));
addEventListener('pagehide',()=>savePos(true));
document.addEventListener('visibilitychange',()=>{
  if(document.visibilityState==='hidden')savePos(true);
});
video.addEventListener('timeupdate',()=>{
  if(!video.paused){
    checkLoop(video.currentTime);
    savePos(false);
  }renderTime();
  renderBoard();
});
video.addEventListener('seeked',()=>{
  renderAll();
});
video.addEventListener('loadeddata',()=>{
  $('video-loading').hidden=true;
  notice('');
});
video.addEventListener('error',()=>{$('video-loading').hidden=false;$('video-loading').textContent='영상을 읽을 수 없습니다. 서버와 video 폴더를 확인해 주세요.';notice('영상 연결 실패: 원본 파일과 서버 실행 상태를 확인해 주세요.',true);});
video.addEventListener('play',()=>{$('play').textContent='일시정지';});video.addEventListener('pause',()=>{$('play').textContent='재생';});
$('quarter').onchange=e=>{storage();loadQuarter(e.target.value,0);};function togglePlay(){if(video.paused)video.play().catch(e=>notice('재생을 시작하지 못했습니다: '+e.message,true));else video.pause();}
$('play').onclick=togglePlay;$('speed').onchange=e=>{const r=Number(e.target.value);video.defaultPlaybackRate=r;video.playbackRate=r;};
// 브라우저 기본 컨트롤(⋮ 메뉴)로 배속을 바꿔도 앱의 배속 선택을 맞춘다. 목록에 없는 배속은 항목을 하나 더한다.
// defaultPlaybackRate도 맞춰 쿼터 전환(새 src 로드)이 배속을 1×로 되돌리지 않게 한다.
video.addEventListener('ratechange',()=>{
  const sel=$('speed'),r=video.playbackRate;
  if(!Number.isFinite(r)||r<=0)return;
  if(video.defaultPlaybackRate!==r)video.defaultPlaybackRate=r;
  let opt=[...sel.options].find(o=>Math.abs(Number(o.value)-r)<1e-6);
  if(!opt){
    opt=new Option(r+'×',String(r));
    opt.dataset.native='1';
    sel.append(opt);
    [...sel.options].sort((a,b)=>Number(a.value)-Number(b.value)).forEach(o=>sel.append(o));
  }sel.value=opt.value;
});
for(const [id,delta] of [['back',-.5],['forward',.5],['back-small',-.04],['forward-small',.04]])$(id).onclick=()=>seek(video.currentTime+delta);
$('back-10').onclick=()=>seekBy(-10);$('forward-10').onclick=()=>seekBy(10); // #27 P1-4: ±10초 버튼(←/→ 단축키와 같은 동작)
$('seek').onclick=()=>seek($('time-input').value);
$('analysis-mode').onclick=()=>setMode('analysis');$('tactics-mode').onclick=()=>setMode('tactics');
$('view-2d').onclick=()=>{
  viewMode='2d';
  storage();
  renderAll();
};
$('view-3d').onclick=()=>{
  if(!feat.on('view-3d'))return;
  if(viewMode==='3d'){
    viewMode='2d';
    storage();
    renderAll();
    return;
  }viewMode='3d';
  pending=null;
  arrowStart=null;
  storage();
  renderAll();
  notice('3D 표시 모드입니다. 좌표 편집은 2D 보기에서 진행하세요.');
};
const set3dPreset=(preset,tilt,yaw,zoom)=>{
  if(!feat.on('view-3d'))return;
  view3d={preset,tilt,yaw,zoom};
  viewMode='3d';
  storage();
  renderAll();
};
$('view-top').onclick=()=>set3dPreset('top',0,0,.96);
$('view-quarter').onclick=()=>set3dPreset('quarter',52,-4,.92);
$('view-side').onclick=()=>set3dPreset('side',78,0,.9);
for(const [id,key] of [['view-tilt','tilt'],['view-yaw','yaw'],['view-zoom','zoom']])$(id).oninput=e=>{
  view3d={...view3d,preset:'custom',[key]:Number(e.target.value)};
  viewMode='3d';
  storage();
  renderAll();
};
$('add-home').onclick=()=>addTool('home');
$('add-away').onclick=()=>addTool('away');
$('add-ball').onclick=()=>addTool('ball');
$('cancel-tool').onclick=()=>{
  pending=null;
  arrowStart=null;
  notice('배치를 취소했습니다.');
  renderBoard();
};
$('pitch').addEventListener('pointerdown',e=>{
 if(viewMode==='3d'){notice('3D 보기에서는 위치를 편집할 수 없습니다. 2D 보기로 전환해 주세요.');return;}
 const p=point(e);video.pause();
 if(pending){
   const next=positions().filter(x=>x.id!==pending.id);
   if(next.length>=60){
     notice('이 시각의 객체는 최대 60개입니다.',true);
     return;
   }next.push({...pending,...p});
   selected=pending.id;
   pending=null;
   setPositions(next);
   notice('이 시각에 수동 위치를 기록했습니다.');
   return;
 }
 if(arrowStart!==null&&mode==='tactics'){
  if(arrowStart==='waiting'){
    arrowStart=p;
    notice('동선의 끝 위치를 클릭하세요.');
  }else{
    const first=arrowStart;
    mutate(()=>tactic().arrows.push({x1:first.x,y1:first.y,x2:p.x,y2:p.y}));
    arrowStart=null;
    renderBoard();
    notice('가상 동선을 저장했습니다.');
  }return;
 }
 const token=e.target.closest('[data-uid]');if(!token){selected='';renderBoard();return;}
 if(token.classList.contains('predicted')){selected=token.dataset.uid;renderBoard();notice('이 표시는 예상 보간 위치입니다. 실제 위치를 확인한 뒤 현재 시각에 기록해 주세요.');return;}
 selected=token.dataset.uid;drag={id:selected,positions:positions(),moved:false};$('pitch').setPointerCapture(e.pointerId);renderBoard();
});
$('pitch').addEventListener('pointermove',e=>{
  if(!drag)return;
  const p=point(e),token=$('tokens').querySelector(`[data-uid="${drag.id}"]`);
  if(token){
    token.style.left=p.x*100+'%';
    token.style.top=p.y*100+'%';
  }const item=drag.positions.find(x=>x.id===drag.id);
  if(item){
    Object.assign(item,p);
    drag.moved=true;
  }
});
$('pitch').addEventListener('pointerup',()=>{if(drag?.moved)setPositions(drag.positions);drag=null;});$('pitch').addEventListener('pointercancel',()=>{drag=null;renderBoard();});
$('pitch').addEventListener('keydown',e=>{
  const token=e.target.closest('[data-uid]');
  if(!token)return;
  selected=token.dataset.uid;
  if(e.ctrlKey||e.altKey||e.metaKey)return;
  if(!e.shiftKey&&(e.key==='ArrowLeft'||e.key==='ArrowRight'))return;
  const delta={ArrowLeft:[-.01,0],ArrowRight:[.01,0],ArrowUp:[0,-.01],ArrowDown:[0,.01]}[e.key];
  if(delta){
    e.preventDefault();
    moveSelected(...delta);
    $('tokens').querySelector(`[data-uid="${selected}"]`)?.focus();
  }
});
// 영상 단축키: Space 재생/일시정지, ←/→ 10초 이동. 선수 미세 이동은 Shift+방향키(토큰 초점) 또는 이동 버튼.
function seekBy(delta){const duration=video.duration||videos.find(v=>v.quarter===quarter)?.duration||0;seek(seekTarget(video.currentTime||0,delta,duration));}
function runShortcut(e){const shortcut=shortcutFor(e,{mode});if(!shortcut)return false;if(shortcut.preventDefault)e.preventDefault();
 if(shortcut.action==='toggle')togglePlay();else if(shortcut.action==='seek')seekBy(shortcut.delta);
 else if(shortcut.action==='setA'||shortcut.action==='setB'){if(feat.on('ab-repeat')){if(shortcut.action==='setA')setAKey();else setBKey();}} // #47: 꺼진 기능의 단축키는 아무 일도 하지 않는다
 else if(shortcut.action==='fullscreen'){if(feat.on('fullscreen-minimap')||minimap?.active?.())minimap?.toggle();}else if(shortcut.action==='minimap'){if(minimap?.toggleMap?.())e.preventDefault();}
 else if(shortcut.action==='blocked')notice('작전 구상 모드에서는 기준 영상 시각이 고정됩니다. 영상 분석 모드에서 재생·이동하세요.');return true;}
// 영상(브라우저 기본 컨트롤 포함)에 초점이 있으면 기본 컨트롤도 같은 키를 처리해 두 번 일어난다(Space 재생→정지, 화살표 이중 이동).
// preventDefault만으로는 막히지 않으므로(#16 실측) capture 단계에서 먼저 처리하고 전파를 끊는다.
document.addEventListener('keydown',e=>{if(e.target===video&&runShortcut(e))e.stopPropagation();},true);
document.addEventListener('keyup',e=>{if(e.target===video&&suppressSpaceKeyup(e)){e.preventDefault();e.stopPropagation();}},true);
document.addEventListener('keydown',e=>{runShortcut(e);});
document.addEventListener('keyup',e=>{if(suppressSpaceKeyup(e))e.preventDefault();});
for(const [id,dx,dy] of [['move-left',-.01,0],['move-up',0,-.01],['move-down',0,.01],['move-right',.01,0]])$(id).onclick=()=>moveSelected(dx,dy);
$('delete-token').onclick=()=>{const next=positions().filter(p=>p.id!==selected);selected='';setPositions(next);};
$('previous-frame').onclick=()=>{
  const previous=[...qdata().frames].filter(f=>f.time<now()-.021).at(-1);
  if(previous)seek(previous.time);
};
$('next-frame').onclick=()=>{
  const next=qdata().frames.find(f=>f.time>now()+.021);
  if(next)seek(next.time);
};
for(const [input,output] of [['heading-angle','heading-value'],['gaze-angle','gaze-value']])$(input).oninput=e=>{$(output).textContent=`${e.target.value}°`;};
$('save-metrics').onclick=()=>{
  const next=positions(),target=next.find(p=>p.id===selected);
  if(!target||target.team==='ball'||target.predicted){
    notice('실제 위치로 기록된 선수를 선택해 주세요.',true);
    return;
  }target.heading=Number($('heading-angle').value);
  target.gaze=Number($('gaze-angle').value);
  setPositions(next);
  notice('진행 방향과 시야 방향을 현재 영상 시각에 저장했습니다.');
};
$('record-frame').onclick=()=>{const next=positions().filter(position=>!position.predicted);if(!next.length)return;mutate(()=>putFrame(qdata(),now(),next));notice('현재 시각의 실제 위치를 기록했습니다.');};
$('copy-frame').onclick=()=>{
  const previous=[...qdata().frames].reverse().find(f=>f.time<now()-.021);
  if(previous)mutate(()=>putFrame(qdata(),now(),previous.positions.filter(position=>!position.predicted)));
  notice('이전 실제 기록을 이 시각에 수동 복사했습니다. 실제 위치를 확인해 수정하세요.');
};
$('delete-frame').onclick=()=>{mutate(()=>{qdata().frames=qdata().frames.filter(f=>Math.abs(f.time-now())>=.021);});};
for(const id of ['undo','redo'])$(id).onclick=()=>{
  const next=history[id](project);
  if(next){
    project=next;
    if(!tactic()){
      mode='analysis';
      tacticId='';
    }selected='';
    storage();
    renderAll();
    notice(id==='undo'?'이전 편집으로 되돌렸습니다.':'편집을 다시 적용했습니다.');
  }
};
$('scene-form').onsubmit=e=>{
  e.preventDefault();
  const title=$('scene-title').value.trim();
  if(!title){
    notice('장면 이름을 입력해 주세요.',true);
    return;
  }const note=$('scene-note').value,tag=$('scene-tag').value,old=qdata().scenes.find(s=>s.id===editingScene);
  mutate(()=>{
    if(old)Object.assign(old,{title,note,tag});
    else qdata().scenes.push({id:uid(),time:now(),title,note,tag});
  });
  clearSceneForm();
  notice('장면을 저장했습니다.');
};
$('new-scene').onclick=clearSceneForm;
$('create-tactic').onclick=()=>{
  video.pause();
  const nextId=uid();
  mutate(()=>makeTactic(qdata(),now(),frame().positions,`작전 ${qdata().tactics.length+1}`,nextId));
  if(qdata().tactics.some(t=>t.id===nextId)){
    tacticId=nextId;
    setMode('tactics');
    notice('분석 원본과 분리된 가상 작전입니다.');
  }
};
$('sync-tactic').onclick=()=>{
  const target=tactic();
  if(!target)return;
  const source=frameAt(qdata(),target.anchor);
  if(source.kind==='empty'){
    notice(`${format(target.anchor)}에 저장된 영상 분석 위치가 없습니다. 먼저 영상 분석 모드에서 위치를 기록해 주세요.`,true);
    return;
  }mutate(()=>{
    target.positions=clone(source.positions);
  });
  notice('영상 분석 위치를 작전판에 동일하게 반영했습니다. 예상 보간 위치는 음영으로 유지됩니다.');
};
$('tactic-select').onchange=e=>{tacticId=e.target.value;const t=tactic();if(t){mode='analysis';seek(t.anchor);setMode('tactics');}else setMode('analysis');};
$('rename-tactic').onclick=()=>{const name=$('tactic-name').value.trim();if(!name){notice('작전 이름을 입력해 주세요.',true);return;}mutate(()=>tactic().name=name);};
$('draw-arrow').onclick=()=>{pending=null;arrowStart='waiting';renderBoard();notice('판에서 동선 시작점과 끝점을 차례로 클릭하세요.');};$('clear-arrows').onclick=()=>mutate(()=>tactic().arrows=[]);
$('delete-tactic').onclick=()=>{mutate(()=>{qdata().tactics=qdata().tactics.filter(t=>t.id!==tacticId);});tacticId='';setMode('analysis');};
$('export').onclick=()=>{
  const blob=new Blob([JSON.stringify(project,null,2)],{type:'application/json'});
  const url=URL.createObjectURL(blob),link=document.createElement('a');
  link.href=url;
  link.download='lollolfc-review.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),3000);
  notice('JSON 내보내기를 요청했습니다. 브라우저 다운로드를 확인하세요.');
};
$('import-trigger').onclick=()=>$('import').click();
// #40 YouTube 링크로 보기(파일 메뉴). 쿼터를 고르면 그 쿼터 분석 자료(작전판·이벤트)를 같은 시각에 맞춰 보인다. 대응은 project.youtube.links(선택 필드)
// 재생기 오류: 5(재생 오류)는 일시적인 일이 있어(점검 실측) 재생기를 새로 만들어 한 번 다시 시도, 그 밖은 로컬 파일로
let ytRetried=false,ytFailing=false;
function ytFailed(e){
  if(!ytSel||ytFailing)return;
  ytFailing=true;
  setTimeout(()=>{
    ytFailing=false;
  },0);
  const t=video.currentTime||0;
  if(e?.code===5&&!ytRetried){
    ytRetried=true;
    ytMedia.reset();
    notice('YouTube 재생기 오류로 다시 시도합니다.');
    loadQuarter(ytSel.quarter??quarter,Number.isFinite(t)?t:0);
    return;
  }ytRetried=false;
  stopYouTube((e?.message||'YouTube 재생 오류')+' 로컬 파일로 돌아갑니다.');
}
function ytSource(q){if(!ytSel||!ytMedia)return null;if(ytSel.quarter==null)return ytSel;return linkForQuarter(project,q);}
function renderYouTubeUi(){
  $('yt-stop').hidden=!ytSel;
  $('yt-video-note').hidden=!ytSel;
  $('yt-status').textContent=ytSel?`YouTube 재생 중 · ${ytSel.quarter?ytSel.quarter+'Q 분석 자료와 맞춤':'분석 자료 없음(작전판 자동 표시 꺼짐)'} · 링크 재생에서는 새 자동 분석을 하지 않습니다`:'';
}
// #41 링크 재생 중 파일 메뉴를 열면 재생기를 멈추고 감춘다(visibility, 자리 유지). 닫으면 다시 보이고 자동 재생하지 않는다.
// 메뉴가 열린 채 재생을 누르면(단축키 등) 먼저 메뉴를 닫아 재생기를 보인 뒤 재생한다(감춘 재생기는 YouTube가 재생하지 않을 수 있음). 재생기 앞에 메뉴가 그려지는 순간이 없게 한다
{const fm=$('file-menu'),root=document.documentElement;const sync=()=>{const hide=!!(fm.open&&ytMedia?.active());if(hide&&!video.paused)video.pause();root.classList.toggle('yt-menu-open',hide);};
fm.addEventListener('toggle',sync);fm.querySelector('summary').addEventListener('click',()=>{if(!fm.open&&ytMedia?.active()){root.classList.add('yt-menu-open');if(!video.paused)video.pause();}});
  const show=()=>{if(fm.open&&ytMedia?.active()){
    fm.open=false;
    root.classList.remove('yt-menu-open');
  }};
  const play0=video.play;
  video.play=function(...a){
    show();
    return play0.apply(this,a);
  };
  video.addEventListener('play',show);
  video.addEventListener('loadeddata',sync);
}
function playYouTube(){
  if(!feat.on('youtube-link'))return;
  if(topView?.on)topView.set(false);
  const text=$('yt-link').value,id=parseYouTubeId(text);
  if(!id){
    notice('YouTube 링크(또는 영상 ID 11자)를 확인해 주세요.',true);
    return;
  }
 const choice=$('yt-quarter').value,known=linkFor(project,id);let q=choice==='auto'?(known?.quarter??null):choice==='none'?null:Number(choice);
 if(q!=null&&(!known||known.quarter!==q))mutate(()=>{
   const links=(project.youtube?.links||[]).filter(l=>l.id!==id&&l.quarter!==q);
   links.push({id,quarter:q,offset:known?.id===id?known.offset:0});
   project.youtube={links};
 });
 ytSel={id,quarter:q,offset:linkFor(project,id)?.offset??0};
 if(q==null){$('auto-enabled').checked=false;$('auto-enabled').dispatchEvent(new Event('change'));if($('player-overlay').checked)$('player-overlay').click();}
 $('yt-link').closest('details').open=false; // 좁은 화면에서 메뉴가 재생기와 겹치지 않게. 돌아가기는 영상 아래 단추
 renderYouTubeUi();loadQuarter(q??quarter,parseStart(text));notice(q?`YouTube 링크를 ${q}Q 분석 자료와 맞춰 재생합니다.`:'YouTube 링크를 재생합니다. 이 영상과 맞는 분석 자료가 없어 작전판 자동 표시를 껐습니다. 쿼터를 고르면 맞춰집니다.');}
function stopYouTube(error=''){
  if(!ytSel)return;
  const t=video.currentTime||0,wasUnlinked=ytSel.quarter==null;
  ytSel=null;
  renderYouTubeUi();
  if(wasUnlinked){
    $('auto-enabled').checked=true;
    $('auto-enabled').dispatchEvent(new Event('change'));
  }loadQuarter(quarter,Number.isFinite(t)?t:0);
  if(error){
    notice(error,true);
    $('yt-status').textContent=error;
    video.addEventListener('loadeddata',()=>notice(error,true),{once:true});
  }
} // 오류 안내가 '영상 준비 완료'에 덮이지 않게
$('yt-play').onclick=playYouTube;
$('yt-stop').onclick=()=>stopYouTube();
$('yt-back').onclick=()=>stopYouTube();
$('yt-link').addEventListener('keydown',e=>{if(e.key==='Enter'){
  e.preventDefault();
  playYouTube();
}});
$('import').onchange=async e=>{
  const file=e.target.files?.[0];
  if(!file)return;
  try{
    if(file.size>5*1024*1024)throw Error('JSON 파일은 5MB 이하여야 합니다.');
    const next=validateProject(JSON.parse(await file.text()),videos,MATCH_M);
    if(!confirm('현재 브라우저의 모든 쿼터 기록을 이 파일로 교체할까요? 먼저 JSON으로 백업하는 것을 권합니다.'))return;
    history.push(project);
    project=next;
    storageBlocked=false;
    mode='analysis';
    tacticId='';
    selected='';
    clearSceneForm();
    storage();
    renderAll();
    notice('검증된 프로젝트 JSON을 불러왔습니다. 실행취소로 복원할 수 있습니다.');
  }catch(error){
    notice('불러오지 않았습니다: '+error.message,true);
  }finally{
    e.target.value='';
  }
};
$('youtube-download').onclick=async()=>{
  const url=$('youtube-url').value.trim();
  if(!url){
    notice('YouTube 영상 경로를 입력해 주세요.',true);
    return;
  }$('youtube-download').disabled=true;
  notice('YouTube 영상을 로컬에 저장하는 중입니다. 영상 길이에 따라 시간이 걸릴 수 있습니다.');
  try{
    const response=await fetch('/api/youtube',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url})});
    const result=await response.json();
    if(!response.ok||!result.ok)throw Error(result.error||'영상 저장에 실패했습니다.');
    await loadVideos();
    project=freshProject();
    quarter=1;
    mode='analysis';
    tacticId='';
    selected='';
    history.clear();
    loadQuarter(1,0);
    $('youtube-url').value='';
    notice('YouTube 영상을 로컬에 저장했습니다. 이제 영상 분석을 시작할 수 있습니다.');
  }catch(error){
    notice(error.message,true);
  }finally{
    $('youtube-download').disabled=false;
  }
};
async function start(){
 try{await loadVideos();
  $('quarter').replaceChildren(...videos.map(v=>new Option(quarterLabel(v),v.quarter)));
  let initialTime=30;
  try{
    const raw=localStorage.getItem(KEY);
    if(raw){
      const saved=JSON.parse(raw);
      project=validateProject(saved.project,videos,MATCH_M);
      if(saved.project?.teams?.palette!==project.teams.palette){try{
        localStorage.setItem(KEY,JSON.stringify({...saved,project}));
      }catch{/* 저장 못 해도 화면은 새 기본색 */}}quarter=QS.includes(saved.quarter)?saved.quarter:QS[0];
      initialTime=typeof saved.time==='number'&&Number.isFinite(saved.time)?saved.time:30;
      viewMode=saved.viewMode==='3d'&&feat.on('view-3d')?'3d':'2d';
      view3d=savedView(saved.view3d);
    }
  }catch(error){
    storageBlocked=true;
    notice('이 브라우저의 기존 저장자료를 읽지 못했습니다. 원본은 덮어쓰지 않습니다. JSON 백업 자료를 불러와 복구하세요.',true);
  }
  try{
    const p=JSON.parse(localStorage.getItem(POS_KEY)||'null');
    if(p&&QS.includes(p.quarter)&&Number.isFinite(p.time)&&videos.some(v=>v.quarter===p.quarter)){
      quarter=p.quarter;
      initialTime=Math.max(0,p.time);
    }
  }catch{/* 위치 자료가 없거나 깨짐: 프로젝트 자료 기준 */}
  if(matchMedia('(max-width:480px)').matches)$('board-legend').open=false; // #27 P1-5: 좁은 화면은 범례를 접어 한 줄 요약만
  loadQuarter(quarter,initialTime);$('save-state').textContent=storageBlocked?'저장자료 오류 · 원본 유지':'자동 저장';
 }catch(error){notice(error.message+' · scripts/serve_local.py로 실행해 주세요.',true);$('video-loading').textContent='로컬 서버/영상 목록 확인 필요';}
}
autoOverlay=window.__autoOverlay=createAutoOverlay({...AUTO_BASE,video,pitch:$('pitch'),layer:$('auto-layer'),statusEl:$('auto-status'),bannerEl:$('auto-banner'),
    enabledEl:$('auto-enabled'),badgeEl:$('auto-badge'),getQuarter:()=>quarter,getMode:()=>mode,getViewMode:()=>viewMode,
 teamEl:$('auto-team'),teamPanel:{root:$('auto-team-panel'),idEl:$('team-fix-id'),guessEl:$('team-guess'),buttons:[...$('dev-team-fix').querySelectorAll('button[data-team]')]},
 getTeams:()=>({settings:project.teams,fixes:qdata()?.teamFix||{}}),
   setTeamFix:(key,value)=>mutate(()=>{
     const fix=qdata().teamFix||(qdata().teamFix={});
     if(value)fix[key]=value;
     else delete fix[key];
     notice(value?'이 추적 번호의 팀을 수동으로 지정했습니다(그 추적 번호 전체에 적용).':'이 추적 번호의 수동 팀 지정을 지웠습니다(자동 추정으로 표시).');
   })
 });
let fieldView=null;
const FIELD_IDS=['length','width','box_depth','box_width','circle_r'];
function renderFieldDims(){for(const k of FIELD_IDS){const el=$('field-'+k);if(document.activeElement!==el)el.value=project.field?.[k]??'';}}
for(const k of FIELD_IDS)$('field-'+k).onchange=e=>mutate(()=>{const v=e.target.value.trim();project.field=project.field||{};project.field[k]=v===''?null:Number(v);});
fieldView=createFieldView({...NO_DATA,...(SRC_AB?{base:MB.v5.replace(/v5\/$/,SRC_DIRS[SRC_AB])}:{}),...(MATCH?{teamsBase:AUTO_BASE.base}:{}),video,pitch:$('pitch'),warnText:DEV?null:'자동 위치 · 몇 m 틀릴 수 있음',getSelected:()=>playerOverlay?.selected??null,getView:()=>multiView&&multiView.state().big!==syncQ?.get(quarter)?.ref?'b':'a',
    speedToggleEl:$('field-speed'),ballTrackToggleEl:$('field-balltrack'),ballTrackFtToggleEl:$('field-balltrack-ft'),speedPanel:$('speed-panel'),
    statusEl:$('field-status'),warnEl:$('field-warning'),getQuarter:()=>quarter,getMode:()=>mode,getViewMode:()=>viewMode,
    getTeams:()=>({settings:project.teams,fixes:qdata()?.teamFix||{}}),
   dimsForm:{render:d=>{
     const lab=fieldView?.doc()?.dims_label_ko;
     $('field-assumed').textContent=lab?`${lab}: 길이 ${d.length} · 폭 ${d.width} · 박스 ${d.box_depth}×${d.box_width} · 센터서클 반지름 ${d.circle_r} · 대략값(오차 안내 참고)`:`가정 치수(추정, 골대 폭 7.32m 기준): 길이 ${d.length} · 폭 ${d.width} · 박스 ${d.box_depth}×${d.box_width} · 센터서클 반지름 ${d.circle_r} · 실제 치수가 아님`;
   }}
 });
// #34 영상 위 선수 표시(실험, 기본 꺼짐). 보정은 quarters[q].identityFixes(선택 필드)에 실행취소 가능하게 저장한다.
// #44 심판·기타는 기본 숨김(영상 위·작전판·미니맵). 체크를 켜면 두 곳에 함께 보이고 이 브라우저에 기억한다. 기능 스위치 referee-marks가 hidden이면 늘 보인다
const REF_KEY='lollolfc.showReferee';try{$('show-referee').checked=localStorage.getItem(REF_KEY)==='1';}catch{/* 기본 숨김 */}
const showRef=()=>!feat.on('referee-marks')||$('show-referee').checked;
function applyRef(){document.documentElement.classList.toggle('ref-off',!showRef());playerOverlay?.refresh?.();renderBoardSummary();}
$('show-referee').addEventListener('change',()=>{if(feat.on('referee-marks'))try{localStorage.setItem(REF_KEY,$('show-referee').checked?'1':'0');}catch{/* 이번 화면만 */}applyRef();});
let playerOverlay=null;
try{
  playerOverlay=window.__playerOverlay=createPlayerOverlay({...NO_DATA,video,wrap:video.parentElement,toggleEl:$('player-overlay'),boxEl:$('player-boxes'),
      playersEl:$('pl-show-players'),ballEl:$('pl-show-ball'),getShowRef:showRef,useGroups:()=>feat.on('track-relink'),panelEl:$('player-panel'),getQuarter:()=>quarter,getMode:()=>mode,
      getTeams:()=>project.teams,getFixes:q=>project.quarters[q]?.identityFixes||[],addFix:(q,fix)=>mutate(()=>{
    const Q=project.quarters[q];
    (Q.identityFixes||(Q.identityFixes=[])).push(fix);
  }),notice,onSelect:()=>fieldView?.refresh()});
}catch(error){
  console.warn('선수 표시를 준비하지 못했습니다',error);
}
// #26 코치 지시(영상 위 그리기·체크포인트·의도 vs 실제). 저장은 quarters[q].notes(선택 필드, 하위 호환), 실행취소 가능. 분석 원본은 읽기만 한다.
function saveNote(n){
  const q=quarter;
  mutate(()=>{
    const Q=qdata();
    (Q.notes||(Q.notes=[])).push(n);
  });
  if((qdata().notes||[]).some(x=>x.id===n.id))noticeUndo(`지시 저장 · ${q}Q ${format(n.t0)}–${format(n.t1)}`,()=>{
    if(quarter!==q)return;
    mutate(()=>{
      qdata().notes=(qdata().notes||[]).filter(x=>x.id!==n.id);
    });
  });
}
function updateNote(id,fn){mutate(()=>{const n=(qdata().notes||[]).find(x=>x.id===id);if(n)fn(n);});}
function deleteNote(id){
  const q=quarter,list=qdata().notes||[],i=list.findIndex(x=>x.id===id);
  if(i<0)return;
  const copy=clone(list[i]);
  mutate(()=>{
    qdata().notes=list.filter(x=>x.id!==id);
  });
  noticeUndo(`지시 '${copy.name||'코치 지시'}'을 지웠습니다.`,()=>{
    if(quarter!==q)return;
    mutate(()=>{
      const Q=qdata();
      Q.notes=Q.notes||[];
      if(!Q.notes.some(x=>x.id===copy.id))Q.notes.splice(Math.min(i,Q.notes.length),0,copy);
    });
  });
}
let coachOverlay=null;
try{
  if(playerOverlay)coachOverlay=window.__coach=createCoachOverlay({video,wrap:video.parentElement,player:playerOverlay,drawBtn:$('coach-draw'),
      summaryEl:$('coach-summary'),getQuarter:()=>quarter,getMode:()=>mode,getNotes:q=>feat.on('coach-notes')?project.quarters[q]?.notes||[]:[],
      getFixes:q=>project.quarters[q]?.identityFixes||[],saveNote,updateNote,deleteNote,notice,format});
}catch(error){
  console.warn('코치 지시를 준비하지 못했습니다',error);
}
// #38 영상 전체 화면 + 미니맵(작전판 노드를 옮겨 그대로 씀)
let minimap=null;
try{
  minimap=window.__minimap=createMinimap({wrap:video.parentElement,video,pitch:$('pitch'),fsBtn:$('fullscreen'),notice,enabled:()=>feat.on('fullscreen-minimap')});
}catch(error){
  console.warn('미니맵을 준비하지 못했습니다',error);
}
// #46 영상 펴서 보기(탑뷰, 실험·기본 꺼짐). 링크 재생에서는 쓰지 않는다(YouTube 정책)
// #46 탑뷰는 보정 점검 개발 도구(개발 패널, ?dev=1). 개발 모드가 아니거나 기능이 꺼져 있으면 만들지 않는다(요소·WebGL·자료 받기 0)
let topView=null;
try{
  if(DEV&&feat.on('topview-video'))topView=window.__topview=createTopView({...NO_DATA,video,wrap:video.parentElement,toggleEl:$('topview-video'),getQuarter:()=>quarter,isYouTube:()=>!!ytMedia?.active(),notice});
}catch(error){
  console.warn('탑뷰를 준비하지 못했습니다',error);
}
let realtime=null;
try{
  if(!MATCH)realtime=window.__rt=createRealtime({video,yt:ytMedia,pitch:$('pitch'),button:$('rt-start'),statusEl:$('rt-status'),getQuarter:()=>quarter,dev:DEV,
      calOverride:DEV&&new URLSearchParams(location.search).get('rtcal')==='none'?'none':null});
  for(const id of ['yt-stop','yt-back'])$(id).addEventListener('click',()=>realtime?.stop());
}catch(error){
  console.warn('실시간 분석을 준비하지 못했습니다',error);
} // #60 실험: 링크 재생 화면 공유 → 작전판
// #34 작전판 표식 선택(설계 3.1-3): 영상 위 선수 표시가 켜져 있으면 판의 사람 표식을 눌러 같은 선수를 고른다(다시 누르면 해제).
// 수동 기록 배치·동선 그리기 중이거나 3D·작전 모드면 기존 판 동작 그대로. 표식이 작아(13px) 가장 가까운 표식을 반경 안에서 고른다.
$('pitch').addEventListener('pointerdown',e=>{if(!$('player-overlay').checked||!playerOverlay||pending||arrowStart!==null||viewMode==='3d'||mode==='tactics'||e.target.closest('[data-uid]'))return;
 const key=fieldView?.pickPerson(e.clientX,e.clientY,matchMedia('(pointer:coarse)').matches?22:14);if(!key)return;
 e.stopImmediatePropagation();e.preventDefault();playerOverlay.select(playerOverlay.selected===key?null:key);},true);
// 최소형 재보정: 일시정지 화면에서 기준점을 골라 영상 위를 클릭(4점 이상). 수동 데이터(fieldCalib)에 저장, 전체 재전파는 dev 스크립트.
let calibOn=false;const calibOverlay=document.createElement('div');calibOverlay.className='calib-overlay';calibOverlay.hidden=true;video.parentElement.append(calibOverlay);
function calibEntry(){const t=stamp(now());return (qdata().fieldCalib||[]).find(c=>Math.abs(c.time-t)<.021);}
function videoPoint(e){
  const r=video.getBoundingClientRect(),s=Math.min(r.width/1280,r.height/720),ox=r.left+(r.width-1280*s)/2,oy=r.top+(r.height-720*s)/2;
  return {x:(e.clientX-ox)/s,y:(e.clientY-oy)/s};
}
function renderCalib(){
 const d=fieldView?.doc()?.dims_assumed;const sel=$('calib-landmark');
 if(d&&!sel.options.length)sel.replaceChildren(...landmarks(d).map(l=>new Option(l.name,l.name)));
 calibOverlay.hidden=!calibOn;$('calib-toggle').textContent=calibOn?'재보정 끝':'재보정 시작';
 const c=calibEntry(),pts=c?.points||[];$('calib-undo').disabled=!calibOn||!pts.length;
 const r=video.getBoundingClientRect(),s=Math.min(r.width/1280,r.height/720),ox=(r.width-1280*s)/2,oy=(r.height-720*s)/2;
 calibOverlay.replaceChildren(...pts.map((p,i)=>{
   const el=document.createElement('i');
   el.className='calib-pt';
   el.dataset.n=String(i+1);
   el.style.left=`${ox+p.x*s}px`;
   el.style.top=`${oy+p.y*s}px`;
   el.title=p.name;
   return el;
 }));
 let info=calibOn?`${CALIB_HELP} · 이 시각 점 ${pts.length}개`:'';
 if(calibOn&&d&&pts.length>=4){const lm=Object.fromEntries(landmarks(d).map(l=>[l.name,l]));const src=pts.map(p=>[p.x,p.y]),dst=pts.map(p=>[lm[p.name].X,lm[p.name].Y]);const H=homography(src,dst);
    if(H){
      const err=src.map((p,i)=>{
        const q=applyH(H,p[0],p[1]);
        return Math.hypot(q[0]-dst[i][0],q[1]-dst[i][1]);
      });
      info+=` · 이 화면 변환 계산됨, 점 재투영 잔차 최대 ${Math.max(...err).toFixed(2)}m(4점이면 0 · 가정 치수) · 전체 구간 반영은 dev 재전파 필요`;
    }
  }
 $('calib-info').textContent=info;
}
$('calib-toggle').onclick=()=>{if(!calibOn&&!video.paused)video.pause();calibOn=!calibOn;if(calibOn)notice('재보정: 기준점을 고르고 영상에서 그 지점을 클릭하세요. 4점 이상(권장 5–6점, 약 30–60초).');renderCalib();};
calibOverlay.addEventListener('pointerdown',e=>{e.preventDefault();const p=videoPoint(e),name=$('calib-landmark').value;if(!name||p.x<0||p.y<0||p.x>1280||p.y>720)return;
 mutate(()=>{
   let c=calibEntry();
   if(!c){
     c={time:stamp(now()),points:[]};
     qdata().fieldCalib=(qdata().fieldCalib||[]);
     qdata().fieldCalib.push(c);
   }c.points=c.points.filter(x=>x.name!==name);
   c.points.push({name,x:+p.x.toFixed(1),y:+p.y.toFixed(1)});
 });
 const sel=$('calib-landmark');if(sel.selectedIndex<sel.options.length-1)sel.selectedIndex++;renderCalib();});
$('calib-undo').onclick=()=>mutate(()=>{const c=calibEntry();if(c){c.points.pop();if(!c.points.length)qdata().fieldCalib=qdata().fieldCalib.filter(x=>x!==c);}});
// 팀 색을 작전판 패널 CSS 변수로: 자동 마커·경기장 마커·수동 토큰·범례가 같은 색을 쓴다(팀 색 표시를 꺼도 수동 토큰·범례는 이 색)
function syncTeamColors(){const host=document.querySelector('.board-panel');if(!host)return;for(const [k,c] of Object.entries(project.teams?.colors||{}))host.style.setProperty(`--team-${k}`,c);}
// 팀 설정 패널 이름: 범례와 같은 롤롤FC/상대. 사용자가 지정한 이름(project.teams.names)이 있으면 그 이름.
const DEFAULT_TEAM_NAMES={team1:'롤롤FC',team2:'상대'};
function renderTeamNames(){
  const n=project.teams?.names||{};
  for(const el of document.querySelectorAll('#auto-team-panel [data-team-name]'))el.textContent=n[el.dataset.teamName]||DEFAULT_TEAM_NAMES[el.dataset.teamName];
}
function renderTeamSettings(){
  const t=project.teams;
  renderTeamNames();
  $('team-ours').value=t?.ours||'';
  for(const k of ['team1','team2','gk','other'])if(document.activeElement!==$('team-color-'+k))$('team-color-'+k).value=t?.colors?.[k]||'#ffffff';
  syncTeamColors();
}
$('team-ours').onchange=e=>mutate(()=>{project.teams.ours=e.target.value||null;});
for(const k of ['team1','team2','gk','other'])$('team-color-'+k).onchange=e=>mutate(()=>{project.teams.colors[k]=e.target.value;});
// #33 경기 타임라인(영상 바로 아래). 상태는 여기(project·ab), 그리기와 끌기는 timeline.mjs
try{timeline=window.__timeline=createTimeline({...NO_DATA,root:$('match-timeline'),format,
 get:()=>({duration:video.duration>0?video.duration:0,time:video.currentTime||0,quarter,mode,scenes:qdata().scenes,frames:qdata().frames,
     ranges:feat.on('ab-repeat')?qdata().ranges||[]:[],notes:feat.on('coach-notes')?qdata().notes||[]:[],ab:feat.on('ab-repeat')?ab:AB_EMPTY,
     fps:videos.find(v=>v.quarter===quarter)?.fps||25}),
 onSeek:t=>seek(t),
 onRange:(r,{final,keyboard}={})=>{if(!feat.on('ab-repeat'))return;ab={a:r.a,b:r.b,on:!!r.on};renderLoop();if(!final)return;if(!keyboard&&r.a!==null)seek(r.a);else timeline.render();watchLoop();},
 onSave:openSaveForm,onClear:clearLoop,onPlayRange:playRange,canRange:()=>feat.on('ab-repeat'),
 onOpenNote:n=>{
   seek(n.t0);
   coachOverlay?.focus(n.id);
 },onDeleteNote:n=>deleteNote(n.id),onNoteSpan:(n,t1)=>{
   const d=video.duration||n.t1;
   if(t1>n.t0+0.5&&t1<=d&&t1-n.t0<=120)updateNote(n.id,x=>{
     x.t1=t1;
   });
 },noteFlag:n=>coachOverlay?.flagOf(n)??null, // #26 체크포인트: 누르면 이동, 재생 상태는 그대로(#32)
 ballTrackEls:[{el:$('field-balltrack'),ft:false},{el:$('field-balltrack-ft'),ft:true}],
     gameEvents:{toggle:$('game-events'),statusEl:$('event-status'),names:()=>({...DEFAULT_TEAM_NAMES,...(project.teams?.names||{})}),dev:DEV}
   });
 }catch(error){
   console.warn('타임라인을 준비하지 못했습니다',error);
 } // #39 경기 이벤트(실험, 기본 꺼짐)
{const v=$('dev-verify65');if(v&&DEV&&MB&&feat.on('minimap-ab')){v.hidden=false;v.href='/app/dev/verify65.html?match='+encodeURIComponent(MATCH);}}
{const s=$('minimap-src');if(s&&DEV&&MB&&feat.on('minimap-ab')){s.closest('label').hidden=false;s.value=SRC_AB??'a';s.onchange=()=>{const u=new URL(location.href);if(s.value==='a')u.searchParams.delete('src');else u.searchParams.set('src',s.value);location.href=u.href;};}}
if(DEV){const n=$('game-events')?.nextSibling;if(n?.nodeType===3)n.textContent=n.textContent.replace('패스·','패스·뺏김(정확도 50%)·');} // #39 뺏김은 정확도 50%라 개발 모드만
// #33 좁은 화면(≤480px)에서는 정보 줄([반복][저장][해제])을 타임라인 블록 안 보기 단추 줄 아래로 옮긴다.
// 390에서 재생 줄은 작전판 뒤라 막대와 915px 떨어졌다. 1440 배치는 그대로.
const narrowMq=matchMedia('(max-width:480px)');
function placeAbInfo(){
  const info=$('ab-info'),tl=$('match-timeline'),tr=document.querySelector('.video-panel .transport');
  if(narrowMq.matches){
    if(info.parentElement!==tl)tl.append(info);
  }else if(info.parentElement!==tr)tr.prepend(info);
}
placeAbInfo();narrowMq.addEventListener?.('change',placeAbInfo);
// #36 실험 기능: 켜면 해당 화면 바로 위에 안내 한 줄(≤60자), 끄면 사라진다
const EXP_NOTES=[['game-events','video','경기 이벤트(실험): 공을 놓친 구간은 비고, 소유·패스는 틀릴 수 있음'],['field-balltrack','board','공 추적(실험): 공중 공·가림 구간은 틀릴 수 있음'],
    ['field-speed','board','속도·이동거리(실험): 추적이 끊기면 따로 셈 · 근사'],['team-guess','board','팀 추정(실험): 색이 애매한 선수를 가까운 팀으로 칠함(점선)'],
    ['player-overlay','video','선수 표시(실험): 번호·포지션은 자동 추정이라 틀릴 수 있음'],['topview-video','video','보정 점검(개발): 펴진 화면의 선이 작전판과 맞는지 · 바닥만 펴짐 · 선수는 늘어짐']];
// #34 N3: 둘 이상 켜면 이름만 한 줄(설명은 title), 하나면 안내 한 줄 그대로
function renderExpNotes(){for(const where of ['board','video']){
  const on=EXP_NOTES.filter(([id,w])=>w===where&&$(id)?.checked&&!$(id).closest('label')?.dataset.live).map(x=>x[2]);
  const el=$('exp-note-'+where);
  el.textContent=on.length>1?'실험 켜짐: '+on.map(t=>t.split('(실험)')[0]).join(' · '):on.join('');
  el.title=on.length>1?on.join('\n'):'';
  el.hidden=!on.length;
}}
for(const [id] of EXP_NOTES)$(id)?.addEventListener('change',renderExpNotes);renderExpNotes();
// #32 항목 2: 재생 중이거나 1×가 아니면 영상 위 왼쪽 위에 상태(14px 이상). 버튼·배속 상자와 같은 내용이라 낭독기에는 숨긴다.
function renderPlayState(){
  const el=$('play-state'),r=video.playbackRate||1,odd=Math.abs(r-1)>1e-6;
  el.hidden=video.paused&&!odd;
  el.textContent=(video.paused?'❚❚ 정지':'▶ 재생')+(odd?` ${r}×`:'');
  el.classList.toggle('paused',video.paused);
}
for(const ev of ['play','pause','ratechange','emptied'])video.addEventListener(ev,renderPlayState);renderPlayState();
// #32 항목 3: 첫 Tab '작전판으로 건너뛰기' → 작전판에 초점(주소 #은 바꾸지 않는다)
$('skip-board').onclick=e=>{e.preventDefault();const p=$('pitch');p.focus({preventScroll:true});p.scrollIntoView({block:'center'});};
// #32 항목 1: 작전판 자동 표시를 낭독기용 한 줄로(팀별 인원·공). 표식 층이 바뀔 때만 다시 센다.
const SR_TEAMS=[['team1','롤롤FC'],['team2','상대'],['gk','골키퍼 후보'],['other','심판·기타'],['unknown','팀 불명']];
let srQueued=false;
function renderBoardSummary(){
  srQueued=false;
  const live=[...$('pitch').querySelectorAll('.field-layer,.auto-layer')].filter(l=>l.offsetParent!==null&&l.querySelector('.auto-marker'));
  let ms=live.flatMap(l=>[...l.querySelectorAll('.auto-marker.person')]);
 const refOff=document.documentElement.classList.contains('ref-off');if(refOff)ms=ms.filter(m=>!m.classList.contains('team-other'));   // #44 2회차: 숨긴 심판·기타는 세지 않는다
 const parts=SR_TEAMS.map(([k,n])=>[n,ms.filter(m=>m.classList.contains('team-'+k)).length]).filter(x=>x[1]).map(([n,c])=>`${n} ${c}명`),noTeam=ms.filter(m=>!m.className.includes('team-')).length;
 if(noTeam)parts.push(`사람 ${noTeam}명`);
   const ball=live.some(l=>l.querySelector('.auto-marker.ball'));
   const text=ms.length||ball?`자동 표시(추정): ${parts.join(', ')}${ball?(parts.length?', ':'')+'공 있음':''}`:'자동 표시 없음';
   if($('board-summary').textContent!==text)$('board-summary').textContent=text;
 }
new MutationObserver(()=>{if(!srQueued){srQueued=true;requestAnimationFrame(renderBoardSummary);}}).observe($('pitch'),{childList:true,subtree:true});
// #47 기능 스위치 적용: 꺼진 기능은 화면 요소를 숨기고(단축키·자료 받기는 위 각 자리에서 feat.on으로 막음), 켜고 끄는 칸은 상태에 따라 옮기거나 숨긴다
const EXP_GROUP=document.querySelector('#layer-panel .exp-group'),MAIN_GROUP=document.querySelector('#layer-panel .auto-tools');
function applyFeatures(){
 for(const el of document.querySelectorAll('[data-feature]'))el.toggleAttribute('data-feat-off',!feat.on(el.dataset.feature));
 for(const f of feat.features){const s=feat.state(f.id);
  if(f.kind==='toggle'){const inp=$(f.input),lab=inp?.closest('label');if(!lab)continue;
   if(s==='hidden'){lab.setAttribute('data-feat-off','');if(inp.checked){inp.checked=false;inp.dispatchEvent(new Event('change'));}continue;}
   lab.removeAttribute('data-feat-off');
     if(s==='live'&&lab.dataset.tier==='exp'){
       delete lab.dataset.tier;
       lab.querySelector('.exp-badge')?.remove();
       lab.dataset.live='1';
       MAIN_GROUP?.append(lab);
       if(f.id==='player-overlay')lab.after($('overlay-targets'));
     }
   } // #44: 표시 대상 줄은 선수 표시 칸을 따라간다 // live: '실험' 표시 없이 일반 레이어(기본 꺼짐은 그대로)
  else if(f.kind==='ui'&&s==='experimental'&&!$('feat-'+f.id)&&EXP_GROUP){ // 늘 보이던 기능을 실험으로: 실험 묶음 안의 켜기 칸(기본 꺼짐)
   const lab=document.createElement('label');lab.className='check';lab.dataset.tier='exp';const inp=document.createElement('input');inp.type='checkbox';inp.id='feat-'+f.id;
   inp.checked=feat.on(f.id);inp.onchange=()=>{feat.setOptIn(f.id,inp.checked);applyFeatures();renderAll();};lab.append(inp,f.name);EXP_GROUP.append(lab);}}
 if(!feat.on('ab-repeat')&&(ab.a!==null||ab.b!==null)){ab=AB_EMPTY;$('ab-name-form').hidden=true;}
 if(!feat.on('view-3d')&&viewMode==='3d')viewMode='2d';
 if(!feat.on('youtube-link')&&ytSel)stopYouTube();
 if(!feat.on('fullscreen-minimap')&&minimap?.active?.())minimap.toggle();
 renderExpNotes();
 applyRef();
 applyMatches();
}
// #23 경기 고르기: 기능이 켜졌을 때만 경기 목록을 받는다. 고르면 그 경기로 새로 불러온다(저장 키·자료가 경기마다 따로)
function applyMatches(){
 if(MATCH&&!feat.on('multi-view')){location.search=matchSearch(location.search,null);return;}
 // #66 경기 서랍(release.json match-drawer): 경기 고르기 칸 대신 머리의 '경기 ▾' 단추와 서랍을 쓴다
 if(feat.on('match-drawer')){
   $('match').closest('label').setAttribute('data-feat-off','');
   (feat.on('multi-view')?loadMatches():Promise.resolve([])).then(list=>{window.__matchDrawer=createMatchDrawer({btn:$('match-drawer-btn'),panel:$('match-drawer'),header:document.querySelector('.app-header'),
     currentId:MATCH_M.id,currentTitle:MATCH?.title??'원스FC 경기 · 2026.11.01',list,multiView:feat.on('multi-view'),ytForm:feat.on('youtube-link')?document.querySelector('.yt-form'):null});});
   return;
 }
 if(!feat.on('multi-view'))return;
 loadMatches().then(list=>{
   const sel=$('match');if(sel.options.length)return;
   sel.replaceChildren(new Option('원스FC 경기 · 2026.11.01',''),...list.map(m=>new Option(m.title,m.id)));
   sel.value=MATCH?.id??'';
   sel.onchange=()=>{location.search=matchSearch(location.search,sel.value||null);};
 });
}
if(MATCH){
 document.querySelector('.app-header p').firstChild.nodeValue=MATCH.title+' ';
 $('mv-board-note').hidden=!!MB;
}
applyFeatures();
start();
