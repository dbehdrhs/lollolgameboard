import {freshProject,frameAt,putFrame,makeTactic,History,clone,clamp,stamp,validateProject,cameraAt} from './model.mjs';
import {shortcutFor,suppressSpaceKeyup,seekTarget} from './shortcuts.mjs';
import {AB_EMPTY,canLoop,setA,setB,toggleLoop,loopTarget,loopLabel} from './ab_loop.mjs';
import {createAutoOverlay} from './auto_overlay.mjs';
import {createFieldView,landmarks,homography,applyH,CALIB_HELP} from './field_view.mjs';
const $=id=>document.getElementById(id), video=$('video');
const KEY='lollolfc-local-mvp-v1';
const POS_KEY=KEY+':pos'; // #27 P0-2: 마지막 쿼터·시각(프로젝트 자료와 따로, 프로젝트 JSON 형식은 그대로)
let posReady=false,lastPosSave=0;
function savePos(force){if(!posReady||!(video.duration>0))return;const t=performance.now();if(!force&&t-lastPosSave<2000)return;lastPosSave=t;try{localStorage.setItem(POS_KEY,JSON.stringify({quarter,time:+(video.currentTime||0).toFixed(2),at:Date.now()}));}catch{/* 사생활 보호 창 등: 저장 못 해도 계속 */}}
const uid=()=>crypto.randomUUID();
const format=t=>{const c=Math.round(Math.max(0,t||0)*100);return `${String(Math.floor(c/6000)).padStart(2,'0')}:${((c%6000)/100).toFixed(2).padStart(5,'0')}`;}; // 센티초로 먼저 반올림(59.999 → 01:00.00, 00:60.00 방지)
let project=freshProject(),videos=[],quarter=1,mode='analysis',viewMode='2d',view3d={preset:'quarter',tilt:52,yaw:-4,zoom:.92},tacticId='',selected='',pending=null,arrowStart=null,drag=null,editingScene=null,storageBlocked=false;
const history=new History();
function notice(message,error=false){$('notice').textContent=message;$('notice').classList.toggle('error',error);$('notice').setAttribute('role',error?'alert':'status');}
function savedView(value){const source=value&&typeof value==='object'?value:{};const number=(key,fallback,min,max)=>typeof source[key]==='number'&&Number.isFinite(source[key])&&source[key]>=min&&source[key]<=max?source[key]:fallback;return {preset:['top','quarter','side','custom'].includes(source.preset)?source.preset:'quarter',tilt:number('tilt',52,0,88),yaw:number('yaw',-4,-180,180),zoom:number('zoom',.92,.65,1.2)};}
async function loadVideos(){const response=await fetch('/api/videos');if(!response.ok)throw Error('영상 목록 요청 실패');videos=await response.json();if(!videos.length)throw Error('로컬 영상이 없습니다. YouTube 경로를 입력해 영상을 저장하세요.');$('quarter').replaceChildren(...videos.map(v=>new Option(`${v.quarter}Q · ${format(v.duration)}`,v.quarter)));}
function qdata(){return project.quarters[quarter];}
function now(){return stamp(video.currentTime||0);}
function tactic(){return qdata().tactics.find(t=>t.id===tacticId);}
function frame(){return frameAt(qdata(),now());}
function positions(){return mode==='tactics'?(tactic()?.positions||[]):frame().positions;}
function motionFor(id,time=now()){
 const frames=[...qdata().frames].sort((a,b)=>a.time-b.time),before=[...frames].reverse().find(f=>f.time<time-.021&&f.positions.some(p=>p.id===id)),after=frames.find(f=>f.time>time+.021&&f.positions.some(p=>p.id===id));
 if(!before||!after||after.time-before.time>2.5)return {speed:null,heading:null};
 const a=before.positions.find(p=>p.id===id),b=after.positions.find(p=>p.id===id),dt=after.time-before.time,dx=b.x-a.x,dy=b.y-a.y;
 return {speed:Math.hypot(dx,dy)/dt,heading:(Math.atan2(dx,-dy)*180/Math.PI+360)%360};
}
function storage(){
 if(storageBlocked){$('save-state').textContent='저장 오류 자료 유지 중 · JSON으로 백업하세요';$('save-state').classList.add('error');return;}
 try{localStorage.setItem(KEY,JSON.stringify({project,quarter,time:now(),viewMode,view3d}));$('save-state').textContent=`이 브라우저에 저장됨 · ${new Date().toLocaleTimeString('ko-KR')}`;$('save-state').classList.remove('error');}
 catch{ $('save-state').textContent='브라우저 저장 실패 · JSON으로 백업하세요';$('save-state').classList.add('error');notice('저장 공간/권한을 확인해 주세요. 작업은 현재 탭에 있으며 JSON으로 내보낼 수 있습니다.',true);}
}
function mutate(action){const before=clone(project);try{action();project=validateProject(project,videos);history.push(before);storage();renderAll();}catch(error){project=before;notice(error.message,true);}}
function setPositions(next){mutate(()=>{if(mode==='tactics'){if(!tactic())throw Error('먼저 작전을 만들어 주세요.');tactic().positions=clone(next);}else putFrame(qdata(),now(),next);});}
function setMode(next){
 if(next==='tactics'&&!tactic()){notice('현재 분석 배치에서 작전을 만들거나 저장된 작전을 선택해 주세요.');return;}
 mode=next;video.pause();pending=null;arrowStart=null;selected='';renderAll();
}
function seek(time){if(mode==='tactics'){notice('작전의 기준 영상은 고정됩니다. 영상 분석 모드에서 시각을 바꿔 주세요.');return;}const duration=video.duration||videos.find(v=>v.quarter===quarter)?.duration||0;video.currentTime=Math.max(0,Math.min(duration,Number(time)||0));selected='';pending=null;renderAll();} // #27 P1-4: 이동은 재생/정지 상태를 바꾸지 않는다(버튼·키·타임라인 같은 동작)
function clearSceneForm(){editingScene=null;$('scene-title').value='';$('scene-note').value='';$('save-scene').textContent='장면 저장';$('scene-anchor').textContent='현재 영상 시각에 저장';}
function loadQuarter(q,time=0){
 posReady=false; // 새 쿼터 영상이 원하는 시각에 도착한 뒤에만 위치를 저장한다
 quarter=Number(q);mode='analysis';tacticId='';selected='';pending=null;arrowStart=null;history.clear();clearSceneForm();ab=AB_EMPTY; // 쿼터를 바꾸면 이전 영상의 반복 구간 해제(#21)
 const item=videos.find(v=>v.quarter===quarter);if(!item)return;
 $('quarter').value=quarter;$('video-name').textContent=item.name;$('video-info').textContent=`${item.width}×${item.height} · ${item.fps}fps`;$('video-loading').hidden=false;
 video.src='/video/'+encodeURIComponent(item.name);video.load();
 video.onloadedmetadata=()=>{video.currentTime=Math.max(0,Math.min(video.duration,time));video.playbackRate=Number($('speed').value);$('timeline').max=video.duration;$('time-input').max=video.duration;$('duration').textContent='/ '+format(video.duration);renderAll();;video.addEventListener('seeked',()=>{posReady=true;savePos(true);},{once:true})};
 renderAll();
}
function addTool(team){if(mode==='tactics'&&!tactic())return;video.pause();const number=$('number').value.trim();if(team!=='ball'&&!/^\d{1,2}$/.test(number)){notice('등번호는 0–99 사이의 숫자를 입력해 주세요.',true);return;}pending={team,number:team==='ball'?'공':String(Number(number)),id:team==='ball'?'ball':`${team}-${Number(number)}`};arrowStart=null;notice(`${team==='home'?'A팀':team==='away'?'B팀':'공'} ${team==='ball'?'':number+'번'}을 놓을 위치를 판에서 클릭해 주세요.`);$('cancel-tool').hidden=false;}
function point(event){const rect=$('pitch').getBoundingClientRect();return {x:Math.max(.03,Math.min(.97,(event.clientX-rect.left)/rect.width)),y:Math.max(.04,Math.min(.96,(event.clientY-rect.top)/rect.height))};}
function moveSelected(dx,dy){if(!selected)return;video.pause();const next=positions(),p=next.find(p=>p.id===selected);if(!p)return;if(p.predicted){notice('예상 위치는 직접 수정할 수 없습니다. 현재 영상 시각의 실제 위치를 먼저 기록해 주세요.',true);return;}p.x=clamp(p.x+dx);p.y=clamp(p.y+dy);setPositions(next);}
function renderBoard(){
 const current=positions(),observed=mode==='tactics'?false:frame().kind!=='empty',predicted=current.some(position=>position.predicted);const status=mode==='tactics'?`가상 작전 · 기준 ${format(tactic()?.anchor)}`:predicted?`실제 기록 + 예상 보간 · ${format(now())}`:observed?`실제 분석 기록 · ${format(now())}`:'이 시각 기록 없음';
 const cameraView=cameraAt(qdata(),now()),cam=cameraView;
 const left=Math.max(0,cam.x-cam.width/2)*100, right=Math.min(1,cam.x+cam.width/2)*100, top=Math.max(0,cam.y-cam.height/2)*100, bottom=Math.min(1,cam.y+cam.height/2)*100;
 $('camera-mask').classList.toggle('disabled',!cam.enabled);$('camera-frame').style.left=left+'%';$('camera-frame').style.top=top+'%';$('camera-frame').style.width=(right-left)+'%';$('camera-frame').style.height=(bottom-top)+'%';
 $('camera-position').style.left=(cam.x*100)+'%';$('camera-position').style.top=(cam.y*100)+'%';
 $('camera-mask').querySelector('.mask-top').style.height=top+'%';$('camera-mask').querySelector('.mask-bottom').style.height=(100-bottom)+'%';$('camera-mask').querySelector('.mask-left').style.cssText=`top:${top}%;bottom:${100-bottom}%;width:${left}%`;$('camera-mask').querySelector('.mask-right').style.cssText=`top:${top}%;bottom:${100-bottom}%;width:${100-right}%;right:0`;
 for(const [id,value] of [['camera-x',cam.x],['camera-y',cam.y],['camera-width',cam.width],['camera-height',cam.height]])if(document.activeElement!==$(id))$(id).value=value;
 $('camera-toggle').textContent=cam.enabled?'범위 음영 끄기':'범위 음영 켜기';
 $('camera-status').textContent=cameraView.kind==='recorded'?`영상 ${format(cameraView.time)}에 기록된 범위`:'이 쿼터 기본 범위';
 $('board-status').textContent=status;$('pitch-empty').hidden=!!current.length;$('tokens').replaceChildren();
 for(const p of current){const button=document.createElement('button');const motion=p.team==='ball'?{heading:null,speed:null}:motionFor(p.id,now());const heading=p.heading??motion.heading,gaze=p.gaze??heading;button.className='token '+p.team+(p.predicted?' predicted':'');button.type='button';button.dataset.uid=p.id;button.style.left=p.x*100+'%';button.style.top=p.y*100+'%';button.title=p.predicted?'예상 위치 · 앞뒤 분석 기록으로 보간됨':`실제 분석 기록${motion.speed==null?'':` · 속도 ${motion.speed.toFixed(3)} 필드/초`}`;button.setAttribute('aria-label',`${p.predicted?'예상 위치 ':''}${p.team==='home'?'A팀':p.team==='away'?'B팀':'공'} ${p.team==='ball'?'':p.number+'번'}`);button.setAttribute('aria-pressed',String(p.id===selected));if(p.team!=='ball'&&heading!=null){button.style.setProperty('--heading',`${heading}deg`);button.style.setProperty('--gaze',`${gaze??heading}deg`);const direction=document.createElement('i');direction.className='direction-line';const gazeCone=document.createElement('i');gazeCone.className='gaze-cone';button.append(direction,gazeCone);}const label=document.createElement('span');label.className='token-label';label.textContent=p.predicted?'~'+p.number:p.number;button.append(label);$('tokens').append(button);}
 $('arrow-lines').replaceChildren();if(mode==='tactics')for(const a of tactic()?.arrows||[]){const line=document.createElementNS('http://www.w3.org/2000/svg','line');for(const key of ['x1','y1','x2','y2'])line.setAttribute(key,String(a[key]*100));$('arrow-lines').append(line);}
 $('roster').replaceChildren();for(const p of current){const b=document.createElement('button');b.className=p.predicted?'predicted':'';b.textContent=(p.predicted?'~':'')+(p.team==='home'?'A ':p.team==='away'?'B ':'')+p.number;b.setAttribute('aria-pressed',String(selected===p.id));b.onclick=()=>{selected=p.id;renderBoard();};$('roster').append(b);}
 if(!current.length){const p=document.createElement('span');p.className='empty-hint';p.textContent='먼저 선수나 공을 판에 배치하세요.';$('roster').append(p);}
 const sel=current.find(p=>p.id===selected),motion=sel&&sel.team!=='ball'?motionFor(sel.id,now()):{speed:null,heading:null},heading=sel?.heading??motion.heading,gaze=sel?.gaze??heading;$('selection-label').textContent=sel?(sel.predicted?'예상 ':'')+(sel.team==='home'?'A팀 ':sel.team==='away'?'B팀 ':'')+sel.number:'선택 없음';$('player-metrics').hidden=!sel||sel.team==='ball';$('heading-angle').value=heading??0;$('gaze-angle').value=gaze??heading??0;$('heading-value').textContent=heading==null?'-':`${Math.round(heading)}°`;$('gaze-value').textContent=gaze==null?'-':`${Math.round(gaze)}°`;$('speed-value').textContent=`속도: ${motion.speed==null?'-':motion.speed.toFixed(3)+' 필드/초'}${sel?.predicted?' · 예상 위치':''}`;$('save-metrics').disabled=!sel||sel.team==='ball'||sel.predicted;
 for(const id of ['move-left','move-up','move-down','move-right','delete-token'])$(id).disabled=!sel;
 $('cancel-tool').hidden=!pending&&arrowStart===null;$('record-frame').disabled=mode!=='analysis'||!current.length;$('copy-frame').disabled=mode!=='analysis'||!qdata().frames.some(f=>f.time<now()-.021);$('delete-frame').disabled=mode!=='analysis'||!qdata().frames.some(f=>Math.abs(f.time-now())<.021);
 const hasPrevious=qdata().frames.some(f=>f.time<now()-.021),hasNext=qdata().frames.some(f=>f.time>now()+.021);$('previous-frame').disabled=mode!=='analysis'||!hasPrevious;$('next-frame').disabled=mode!=='analysis'||!hasNext;
}
function renderScenes(){
 $('scene-list').replaceChildren();const scenes=[...qdata().scenes].sort((a,b)=>a.time-b.time);
 if(!scenes.length){const p=document.createElement('p');p.className='empty-hint';p.textContent='아직 저장한 장면이 없습니다.';$('scene-list').append(p);}
 for(const s of scenes){const row=document.createElement('div');row.className='scene-row';const open=document.createElement('button');open.dataset.scene=s.id;const time=document.createElement('span');time.className='scene-time';time.textContent=format(s.time);const title=document.createElement('span');title.textContent=s.title;const tag=document.createElement('span');tag.className='scene-tag';tag.textContent=s.tag;open.append(time,title,tag);open.onclick=()=>{setMode('analysis');seek(s.time);editingScene=s.id;$('scene-title').value=s.title;$('scene-note').value=s.note;$('scene-tag').value=s.tag;$('scene-anchor').textContent=`${quarter}Q · ${format(s.time)} 장면 수정`;$('save-scene').textContent='장면 수정 저장';};const del=document.createElement('button');del.textContent='삭제';del.setAttribute('aria-label',`${s.title} 장면 삭제`);del.onclick=()=>{mutate(()=>{qdata().scenes=qdata().scenes.filter(x=>x.id!==s.id);});if(editingScene===s.id)clearSceneForm();};row.append(open,del);$('scene-list').append(row);}
}
function renderRecords(){
 $('frame-list').replaceChildren();for(const f of qdata().frames){const b=document.createElement('button');b.textContent=format(f.time);b.dataset.frame=String(f.time);b.onclick=()=>{setMode('analysis');seek(f.time);};$('frame-list').append(b);}
 if(!qdata().frames.length)$('frame-list').textContent='기록 없음';
}
function renderTactics(){
 $('tactic-select').replaceChildren(new Option('작전 선택',''));for(const t of qdata().tactics)$('tactic-select').append(new Option(t.name,t.id));$('tactic-select').value=tacticId;
 if(document.activeElement!==$('tactic-name'))$('tactic-name').value=tactic()?.name||'';
 $('tactic-anchor').textContent=tactic()?`${quarter}Q ${format(tactic().anchor)}에서 복제 · 분석 원본 보존`:'분석 배치를 복제하면 원본과 분리된 작전이 생깁니다.';
 for(const id of ['sync-tactic','rename-tactic','draw-arrow','clear-arrows','delete-tactic'])$(id).disabled=!tactic()||mode!=='tactics';
 $('create-tactic').disabled=mode!=='analysis'||!positions().length;
}
function renderTime(){const t=video.currentTime||0;$('clock').textContent=format(t);$('timeline').value=t;if(document.activeElement!==$('time-input'))$('time-input').value=t.toFixed(2);}
let autoOverlay=null;
function renderAll(){
 autoOverlay?.refresh();if(typeof renderTeamSettings==='function')renderTeamSettings();if(typeof renderFieldDims==='function'){renderFieldDims();fieldView?.refresh();renderCalib();}
 renderTime();renderBoard();renderScenes();renderRecords();renderTactics();
 $('pitch').classList.toggle('view-3d',viewMode==='3d');$('view-2d').setAttribute('aria-pressed',String(viewMode==='2d'));$('view-3d').setAttribute('aria-pressed',String(viewMode==='3d'));
 $('pitch').style.setProperty('--view-tilt',`${view3d.tilt}deg`);$('pitch').style.setProperty('--view-yaw',`${view3d.yaw}deg`);$('pitch').style.setProperty('--view-zoom',view3d.zoom);$('view-tilt').value=view3d.tilt;$('view-yaw').value=view3d.yaw;$('view-zoom').value=view3d.zoom;
 $('analysis-mode').setAttribute('aria-pressed',String(mode==='analysis'));$('tactics-mode').setAttribute('aria-pressed',String(mode==='tactics'));
 for(const id of ['play','timeline','speed','quarter','time-input','seek','example','back','forward','back-small','forward-small'])$(id).disabled=mode==='tactics';
 video.controls=mode!=='tactics'; // 브라우저 기본 컨트롤도 작전 구상 모드에서는 끈다(기준 영상 시각 고정)
 $('undo').disabled=!history.past.length;$('redo').disabled=!history.future.length;
 $('play').textContent=video.paused?'재생':'일시정지';
 renderLoop();
}
// #21 A–B 구간 반복. 상태는 메모리에만 둔다(새로고침하면 해제, 프로젝트 JSON 형식 그대로).
let ab=AB_EMPTY,abWatching=false;
function renderLoop(){const c=canLoop(ab),off=mode==='tactics',t=$('ab-toggle');$('ab-status').textContent=loopLabel(ab,format);$('ab-status').classList.toggle('on',ab.on);
 t.setAttribute('aria-pressed',String(ab.on));t.disabled=off||(!ab.on&&!c.ok);t.title=off?'작전 구상 모드에서는 쓸 수 없습니다.':ab.on?'반복 끄기(현재 위치부터 계속 재생)':c.ok?'B에 닿으면 A로 돌아가 반복':c.reason;
 for(const id of ['ab-set-a','ab-set-b'])$(id).disabled=off;$('ab-clear').disabled=off||(ab.a===null&&ab.b===null);}
function applyLoop(r){ab=r.state;if(r.message)notice(r.message,!r.ok);renderLoop();watchLoop();}
// 일반 seek()는 일시정지·선택 해제를 하므로 쓰지 않는다. 위치만 A로 옮기고 재생 상태는 그대로 둔다(seeked → renderAll로 작전판도 같은 장면).
function checkLoop(t,opts){if(mode==='tactics')return false;const to=loopTarget(ab,t,opts);if(to===null)return false;video.currentTime=to;return true;}
const halfFrame=()=>.5/(videos.find(v=>v.quarter===quarter)?.fps||25);
// timeupdate(약 250ms)만으로는 B를 넘어가므로 재생 중에는 프레임마다 확인한다(없으면 rAF).
function watchLoop(){if(abWatching||!ab.on||video.paused||mode==='tactics')return;abWatching=true;
 const step=t=>{abWatching=false;if(!ab.on||video.paused||mode==='tactics')return;checkLoop(t,{tolerance:halfFrame()});watchLoop();};
 if(typeof video.requestVideoFrameCallback==='function')video.requestVideoFrameCallback((_,m)=>step(m.mediaTime));else requestAnimationFrame(()=>step(video.currentTime));}
$('ab-set-a').onclick=()=>applyLoop(setA(ab,video.currentTime));$('ab-set-b').onclick=()=>applyLoop(setB(ab,video.currentTime));
$('ab-toggle').onclick=()=>{const r=toggleLoop(ab);applyLoop(r);if(r.ok&&!ab.on)notice('반복을 껐습니다. 현재 위치부터 계속 재생합니다.');};
$('ab-clear').onclick=()=>{applyLoop({state:AB_EMPTY,message:'',ok:true});notice('반복 구간을 해제했습니다.');};
video.addEventListener('play',watchLoop);
video.addEventListener('ended',()=>{if(checkLoop(video.currentTime,{ended:true}))video.play().catch(e=>notice('반복 재생을 다시 시작하지 못했습니다: '+e.message,true));}); // B가 영상 끝인 경우
video.addEventListener('seeked',()=>savePos(true));video.addEventListener('pause',()=>savePos(true));addEventListener('pagehide',()=>savePos(true));document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')savePos(true);});
video.addEventListener('timeupdate',()=>{if(!video.paused){checkLoop(video.currentTime);savePos(false);}renderTime();renderBoard();});video.addEventListener('seeked',()=>{renderAll();});video.addEventListener('loadeddata',()=>{$('video-loading').hidden=true;notice('실제 파일 재생 준비 완료. 선수 위치는 수동으로 기록하세요.');});
video.addEventListener('error',()=>{$('video-loading').hidden=false;$('video-loading').textContent='영상을 읽을 수 없습니다. 서버와 video 폴더를 확인해 주세요.';notice('영상 연결 실패: 원본 파일과 서버 실행 상태를 확인해 주세요.',true);});
video.addEventListener('play',()=>{$('play').textContent='일시정지';});video.addEventListener('pause',()=>{$('play').textContent='재생';});
$('quarter').onchange=e=>{storage();loadQuarter(e.target.value,0);};function togglePlay(){if(video.paused)video.play().catch(e=>notice('재생을 시작하지 못했습니다: '+e.message,true));else video.pause();}
$('play').onclick=togglePlay;$('speed').onchange=e=>{const r=Number(e.target.value);video.defaultPlaybackRate=r;video.playbackRate=r;};
// 브라우저 기본 컨트롤(⋮ 메뉴)로 배속을 바꿔도 앱의 배속 선택을 맞춘다. 목록에 없는 배속은 항목을 하나 더한다.
// defaultPlaybackRate도 맞춰 쿼터 전환(새 src 로드)이 배속을 1×로 되돌리지 않게 한다.
video.addEventListener('ratechange',()=>{const sel=$('speed'),r=video.playbackRate;if(!Number.isFinite(r)||r<=0)return;if(video.defaultPlaybackRate!==r)video.defaultPlaybackRate=r;let opt=[...sel.options].find(o=>Math.abs(Number(o.value)-r)<1e-6);if(!opt){opt=new Option(r+'×',String(r));opt.dataset.native='1';sel.append(opt);[...sel.options].sort((a,b)=>Number(a.value)-Number(b.value)).forEach(o=>sel.append(o));}sel.value=opt.value;});
for(const [id,delta] of [['back',-.5],['forward',.5],['back-small',-.04],['forward-small',.04]])$(id).onclick=()=>seek(video.currentTime+delta);
$('back-10').onclick=()=>seekBy(-10);$('forward-10').onclick=()=>seekBy(10); // #27 P1-4: ±10초 버튼(←/→ 단축키와 같은 동작)
$('timeline').oninput=e=>seek(e.target.value);$('seek').onclick=()=>seek($('time-input').value);$('example').onclick=()=>loadQuarter(1,30);
$('analysis-mode').onclick=()=>setMode('analysis');$('tactics-mode').onclick=()=>setMode('tactics');
$('view-2d').onclick=()=>{viewMode='2d';storage();renderAll();};$('view-3d').onclick=()=>{viewMode='3d';pending=null;arrowStart=null;storage();renderAll();notice('3D 표시 모드입니다. 좌표 편집은 2D 보기에서 진행하세요.');};
const set3dPreset=(preset,tilt,yaw,zoom)=>{view3d={preset,tilt,yaw,zoom};viewMode='3d';storage();renderAll();};$('view-top').onclick=()=>set3dPreset('top',0,0,.96);$('view-quarter').onclick=()=>set3dPreset('quarter',52,-4,.92);$('view-side').onclick=()=>set3dPreset('side',78,0,.9);
for(const [id,key] of [['view-tilt','tilt'],['view-yaw','yaw'],['view-zoom','zoom']])$(id).oninput=e=>{view3d={...view3d,preset:'custom',[key]:Number(e.target.value)};viewMode='3d';storage();renderAll();};
$('add-home').onclick=()=>addTool('home');$('add-away').onclick=()=>addTool('away');$('add-ball').onclick=()=>addTool('ball');$('cancel-tool').onclick=()=>{pending=null;arrowStart=null;notice('배치를 취소했습니다.');renderBoard();};
$('pitch').addEventListener('pointerdown',e=>{
 if(viewMode==='3d'){notice('3D 보기에서는 위치를 편집할 수 없습니다. 2D 보기로 전환해 주세요.');return;}
 const p=point(e);video.pause();
 if(pending){const next=positions().filter(x=>x.id!==pending.id);if(next.length>=60){notice('이 시각의 객체는 최대 60개입니다.',true);return;}next.push({...pending,...p});selected=pending.id;pending=null;setPositions(next);notice('이 시각에 수동 위치를 기록했습니다.');return;}
 if(arrowStart!==null&&mode==='tactics'){
  if(arrowStart==='waiting'){arrowStart=p;notice('동선의 끝 위치를 클릭하세요.');}else{const first=arrowStart;mutate(()=>tactic().arrows.push({x1:first.x,y1:first.y,x2:p.x,y2:p.y}));arrowStart=null;renderBoard();notice('가상 동선을 저장했습니다.');}return;
 }
 const token=e.target.closest('[data-uid]');if(!token){selected='';renderBoard();return;}
 if(token.classList.contains('predicted')){selected=token.dataset.uid;renderBoard();notice('이 표시는 예상 보간 위치입니다. 실제 위치를 확인한 뒤 현재 시각에 기록해 주세요.');return;}
 selected=token.dataset.uid;drag={id:selected,positions:positions(),moved:false};$('pitch').setPointerCapture(e.pointerId);renderBoard();
});
$('pitch').addEventListener('pointermove',e=>{if(!drag)return;const p=point(e),token=$('tokens').querySelector(`[data-uid="${drag.id}"]`);if(token){token.style.left=p.x*100+'%';token.style.top=p.y*100+'%';}const item=drag.positions.find(x=>x.id===drag.id);if(item){Object.assign(item,p);drag.moved=true;}});
$('pitch').addEventListener('pointerup',()=>{if(drag?.moved)setPositions(drag.positions);drag=null;});$('pitch').addEventListener('pointercancel',()=>{drag=null;renderBoard();});
$('pitch').addEventListener('keydown',e=>{const token=e.target.closest('[data-uid]');if(!token)return;selected=token.dataset.uid;if(e.ctrlKey||e.altKey||e.metaKey)return;if(!e.shiftKey&&(e.key==='ArrowLeft'||e.key==='ArrowRight'))return;const delta={ArrowLeft:[-.01,0],ArrowRight:[.01,0],ArrowUp:[0,-.01],ArrowDown:[0,.01]}[e.key];if(delta){e.preventDefault();moveSelected(...delta);$('tokens').querySelector(`[data-uid="${selected}"]`)?.focus();}});
// 영상 단축키: Space 재생/일시정지, ←/→ 10초 이동. 선수 미세 이동은 Shift+방향키(토큰 초점) 또는 이동 버튼.
function seekBy(delta){const duration=video.duration||videos.find(v=>v.quarter===quarter)?.duration||0;seek(seekTarget(video.currentTime||0,delta,duration));}
function runShortcut(e){const shortcut=shortcutFor(e,{mode});if(!shortcut)return false;if(shortcut.preventDefault)e.preventDefault();
 if(shortcut.action==='toggle')togglePlay();else if(shortcut.action==='seek')seekBy(shortcut.delta);
 else if(shortcut.action==='blocked')notice('작전 구상 모드에서는 기준 영상 시각이 고정됩니다. 영상 분석 모드에서 재생·이동하세요.');return true;}
// 영상(브라우저 기본 컨트롤 포함)에 초점이 있으면 기본 컨트롤도 같은 키를 처리해 두 번 일어난다(Space 재생→정지, 화살표 이중 이동).
// preventDefault만으로는 막히지 않으므로(#16 실측) capture 단계에서 먼저 처리하고 전파를 끊는다.
document.addEventListener('keydown',e=>{if(e.target===video&&runShortcut(e))e.stopPropagation();},true);
document.addEventListener('keyup',e=>{if(e.target===video&&suppressSpaceKeyup(e)){e.preventDefault();e.stopPropagation();}},true);
document.addEventListener('keydown',e=>{runShortcut(e);});
document.addEventListener('keyup',e=>{if(suppressSpaceKeyup(e))e.preventDefault();});
function cameraTarget(){const current=cameraAt(qdata(),now());return qdata().cameraFrames?.find(frame=>Math.abs(frame.time-now())<.021)||qdata().camera;}
for(const [id,key] of [['camera-x','x'],['camera-y','y'],['camera-width','width'],['camera-height','height']])$(id).oninput=e=>mutate(()=>{Object.assign(cameraTarget(),{[key]:Number(e.target.value)});});
$('camera-toggle').onclick=()=>mutate(()=>{cameraTarget().enabled=!cameraAt(qdata(),now()).enabled;});
$('camera-record').onclick=()=>mutate(()=>{const view=cameraAt(qdata(),now()),next={time:stamp(now()),enabled:view.enabled,x:view.x,y:view.y,width:view.width,height:view.height};qdata().cameraFrames=(qdata().cameraFrames||[]).filter(frame=>Math.abs(frame.time-next.time)>=.021);qdata().cameraFrames.push(next);qdata().cameraFrames.sort((a,b)=>a.time-b.time);});
for(const [id,dx,dy] of [['move-left',-.01,0],['move-up',0,-.01],['move-down',0,.01],['move-right',.01,0]])$(id).onclick=()=>moveSelected(dx,dy);
$('delete-token').onclick=()=>{const next=positions().filter(p=>p.id!==selected);selected='';setPositions(next);};
$('previous-frame').onclick=()=>{const previous=[...qdata().frames].filter(f=>f.time<now()-.021).at(-1);if(previous)seek(previous.time);};$('next-frame').onclick=()=>{const next=qdata().frames.find(f=>f.time>now()+.021);if(next)seek(next.time);};
for(const [input,output] of [['heading-angle','heading-value'],['gaze-angle','gaze-value']])$(input).oninput=e=>{$(output).textContent=`${e.target.value}°`;};
$('save-metrics').onclick=()=>{const next=positions(),target=next.find(p=>p.id===selected);if(!target||target.team==='ball'||target.predicted){notice('실제 위치로 기록된 선수를 선택해 주세요.',true);return;}target.heading=Number($('heading-angle').value);target.gaze=Number($('gaze-angle').value);setPositions(next);notice('진행 방향과 시야 방향을 현재 영상 시각에 저장했습니다.');};
$('record-frame').onclick=()=>{const next=positions().filter(position=>!position.predicted);if(!next.length)return;mutate(()=>putFrame(qdata(),now(),next));notice('현재 시각의 실제 위치를 기록했습니다.');};
$('copy-frame').onclick=()=>{const previous=[...qdata().frames].reverse().find(f=>f.time<now()-.021);if(previous)mutate(()=>putFrame(qdata(),now(),previous.positions.filter(position=>!position.predicted)));notice('이전 실제 기록을 이 시각에 수동 복사했습니다. 실제 위치를 확인해 수정하세요.');};
$('delete-frame').onclick=()=>{mutate(()=>{qdata().frames=qdata().frames.filter(f=>Math.abs(f.time-now())>=.021);});};
for(const id of ['undo','redo'])$(id).onclick=()=>{const next=history[id](project);if(next){project=next;if(!tactic()){mode='analysis';tacticId='';}selected='';storage();renderAll();notice(id==='undo'?'이전 편집으로 되돌렸습니다.':'편집을 다시 적용했습니다.');}};
$('scene-form').onsubmit=e=>{e.preventDefault();const title=$('scene-title').value.trim();if(!title){notice('장면 이름을 입력해 주세요.',true);return;}const note=$('scene-note').value,tag=$('scene-tag').value,old=qdata().scenes.find(s=>s.id===editingScene);mutate(()=>{if(old)Object.assign(old,{title,note,tag});else qdata().scenes.push({id:uid(),time:now(),title,note,tag});});clearSceneForm();notice('장면을 저장했습니다.');};$('new-scene').onclick=clearSceneForm;
$('create-tactic').onclick=()=>{video.pause();const nextId=uid();mutate(()=>makeTactic(qdata(),now(),positions(),`작전 ${qdata().tactics.length+1}`,nextId));if(qdata().tactics.some(t=>t.id===nextId)){tacticId=nextId;setMode('tactics');notice('분석 원본과 분리된 가상 작전입니다.');}};
$('sync-tactic').onclick=()=>{const target=tactic();if(!target)return;const source=frameAt(qdata(),target.anchor);if(source.kind==='empty'){notice(`${format(target.anchor)}에 저장된 영상 분석 위치가 없습니다. 먼저 영상 분석 모드에서 위치를 기록해 주세요.`,true);return;}mutate(()=>{target.positions=clone(source.positions);});notice('영상 분석 위치를 작전판에 동일하게 반영했습니다. 예상 보간 위치는 음영으로 유지됩니다.');};
$('tactic-select').onchange=e=>{tacticId=e.target.value;const t=tactic();if(t){mode='analysis';seek(t.anchor);setMode('tactics');}else setMode('analysis');};
$('rename-tactic').onclick=()=>{const name=$('tactic-name').value.trim();if(!name){notice('작전 이름을 입력해 주세요.',true);return;}mutate(()=>tactic().name=name);};
$('draw-arrow').onclick=()=>{pending=null;arrowStart='waiting';renderBoard();notice('판에서 동선 시작점과 끝점을 차례로 클릭하세요.');};$('clear-arrows').onclick=()=>mutate(()=>tactic().arrows=[]);
$('delete-tactic').onclick=()=>{mutate(()=>{qdata().tactics=qdata().tactics.filter(t=>t.id!==tacticId);});tacticId='';setMode('analysis');};
$('export').onclick=()=>{const blob=new Blob([JSON.stringify(project,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='lollolfc-review.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),3000);notice('JSON 내보내기를 요청했습니다. 브라우저 다운로드를 확인하세요.');};
$('import-trigger').onclick=()=>$('import').click();
$('import').onchange=async e=>{const file=e.target.files?.[0];if(!file)return;try{if(file.size>5*1024*1024)throw Error('JSON 파일은 5MB 이하여야 합니다.');const next=validateProject(JSON.parse(await file.text()),videos);if(!confirm('현재 브라우저의 모든 쿼터 기록을 이 파일로 교체할까요? 먼저 JSON으로 백업하는 것을 권합니다.'))return;history.push(project);project=next;storageBlocked=false;mode='analysis';tacticId='';selected='';clearSceneForm();storage();renderAll();notice('검증된 프로젝트 JSON을 불러왔습니다. 실행취소로 복원할 수 있습니다.');}catch(error){notice('불러오지 않았습니다: '+error.message,true);}finally{e.target.value='';}};
$('youtube-download').onclick=async()=>{const url=$('youtube-url').value.trim();if(!url){notice('YouTube 영상 경로를 입력해 주세요.',true);return;}$('youtube-download').disabled=true;notice('YouTube 영상을 로컬에 저장하는 중입니다. 영상 길이에 따라 시간이 걸릴 수 있습니다.');try{const response=await fetch('/api/youtube',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url})});const result=await response.json();if(!response.ok||!result.ok)throw Error(result.error||'영상 저장에 실패했습니다.');await loadVideos();project=freshProject();quarter=1;mode='analysis';tacticId='';selected='';history.clear();loadQuarter(1,0);$('youtube-url').value='';notice('YouTube 영상을 로컬에 저장했습니다. 이제 영상 분석을 시작할 수 있습니다.');}catch(error){notice(error.message,true);}finally{$('youtube-download').disabled=false;}};
async function start(){
 try{await loadVideos();
  $('quarter').replaceChildren(...videos.map(v=>new Option(`${v.quarter}Q · ${format(v.duration)}`,v.quarter)));
  let initialTime=30;
  try{const raw=localStorage.getItem(KEY);if(raw){const saved=JSON.parse(raw);project=validateProject(saved.project,videos);if(saved.project?.teams?.palette!==project.teams.palette){try{localStorage.setItem(KEY,JSON.stringify({...saved,project}));}catch{/* 저장 못 해도 화면은 새 기본색 */}}quarter=[1,2,3,4].includes(saved.quarter)?saved.quarter:1;initialTime=typeof saved.time==='number'&&Number.isFinite(saved.time)?saved.time:30;viewMode=saved.viewMode==='3d'?'3d':'2d';view3d=savedView(saved.view3d);}}catch(error){storageBlocked=true;notice('이 브라우저의 기존 저장자료를 읽지 못했습니다. 원본은 덮어쓰지 않습니다. JSON 백업 자료를 불러와 복구하세요.',true);}
  try{const p=JSON.parse(localStorage.getItem(POS_KEY)||'null');if(p&&[1,2,3,4].includes(p.quarter)&&Number.isFinite(p.time)&&videos.some(v=>v.quarter===p.quarter)){quarter=p.quarter;initialTime=Math.max(0,p.time);}}catch{/* 위치 자료가 없거나 깨짐: 프로젝트 자료 기준 */}
  if(matchMedia('(max-width:480px)').matches)$('board-legend').open=false; // #27 P1-5: 좁은 화면은 범례를 접어 한 줄 요약만
  loadQuarter(quarter,initialTime);$('save-state').textContent=storageBlocked?'저장자료 오류 · 원본 유지':'로컬 자동 저장 · JSON 백업 권장';
 }catch(error){notice(error.message+' · scripts/serve_local.py로 실행해 주세요.',true);$('video-loading').textContent='로컬 서버/영상 목록 확인 필요';}
}
autoOverlay=window.__autoOverlay=createAutoOverlay({video,pitch:$('pitch'),layer:$('auto-layer'),statusEl:$('auto-status'),bannerEl:$('auto-banner'),enabledEl:$('auto-enabled'),estimatesEl:$('auto-estimates'),interpEl:$('auto-interp'),viewToggleEl:$('auto-view-toggle'),viewEl:$('auto-view'),smoothEl:$('auto-smooth'),ballModeEl:$('auto-ball-mode'),trackModeEl:$('auto-track-mode'),badgeEl:$('auto-badge'),getQuarter:()=>quarter,getMode:()=>mode,getViewMode:()=>viewMode,
 teamEl:$('auto-team'),teamPanel:{root:$('auto-team-panel'),idEl:$('team-fix-id'),guessEl:$('team-guess'),buttons:[...$('auto-team-panel').querySelectorAll('button[data-team]')]},
 getTeams:()=>({settings:project.teams,fixes:qdata()?.teamFix||{}}),
 setTeamFix:(key,value)=>mutate(()=>{const fix=qdata().teamFix||(qdata().teamFix={});if(value)fix[key]=value;else delete fix[key];notice(value?'이 추적 번호의 팀을 수동으로 지정했습니다(그 추적 번호 전체에 적용).':'이 추적 번호의 수동 팀 지정을 지웠습니다(자동 추정으로 표시).');})});
let fieldView=null;
const FIELD_IDS=['length','width','box_depth','box_width','circle_r'];
function renderFieldDims(){for(const k of FIELD_IDS){const el=$('field-'+k);if(document.activeElement!==el)el.value=project.field?.[k]??'';}}
for(const k of FIELD_IDS)$('field-'+k).onchange=e=>mutate(()=>{const v=e.target.value.trim();project.field=project.field||{};project.field[k]=v===''?null:Number(v);});
fieldView=createFieldView({video,pitch:$('pitch'),toggleEl:$('field-enabled'),speedToggleEl:$('field-speed'),ballTrackToggleEl:$('field-balltrack'),speedPanel:$('speed-panel'),statusEl:$('field-status'),warnEl:$('field-warning'),getQuarter:()=>quarter,getMode:()=>mode,getViewMode:()=>viewMode,getTeams:()=>({settings:project.teams,fixes:qdata()?.teamFix||{}}),
 dimsForm:{render:d=>{const lab=fieldView?.doc()?.dims_label_ko;$('field-assumed').textContent=lab?`${lab}: 길이 ${d.length} · 폭 ${d.width} · 박스 ${d.box_depth}×${d.box_width} · 센터서클 반지름 ${d.circle_r} · 대략값(오차 안내 참고)`:`가정 치수(추정, 골대 폭 7.32m 기준): 길이 ${d.length} · 폭 ${d.width} · 박스 ${d.box_depth}×${d.box_width} · 센터서클 반지름 ${d.circle_r} · 실제 치수가 아님`;}}});
// 최소형 재보정: 일시정지 화면에서 기준점을 골라 영상 위를 클릭(4점 이상). 수동 데이터(fieldCalib)에 저장, 전체 재전파는 dev 스크립트.
let calibOn=false;const calibOverlay=document.createElement('div');calibOverlay.className='calib-overlay';calibOverlay.hidden=true;video.parentElement.append(calibOverlay);
function calibEntry(){const t=stamp(now());return (qdata().fieldCalib||[]).find(c=>Math.abs(c.time-t)<.021);}
function videoPoint(e){const r=video.getBoundingClientRect(),s=Math.min(r.width/1280,r.height/720),ox=r.left+(r.width-1280*s)/2,oy=r.top+(r.height-720*s)/2;return {x:(e.clientX-ox)/s,y:(e.clientY-oy)/s};}
function renderCalib(){
 const d=fieldView?.doc()?.dims_assumed;const sel=$('calib-landmark');
 if(d&&!sel.options.length)sel.replaceChildren(...landmarks(d).map(l=>new Option(l.name,l.name)));
 calibOverlay.hidden=!calibOn;$('calib-toggle').textContent=calibOn?'재보정 끝':'재보정 시작';
 const c=calibEntry(),pts=c?.points||[];$('calib-undo').disabled=!calibOn||!pts.length;
 const r=video.getBoundingClientRect(),s=Math.min(r.width/1280,r.height/720),ox=(r.width-1280*s)/2,oy=(r.height-720*s)/2;
 calibOverlay.replaceChildren(...pts.map((p,i)=>{const el=document.createElement('i');el.className='calib-pt';el.dataset.n=String(i+1);el.style.left=`${ox+p.x*s}px`;el.style.top=`${oy+p.y*s}px`;el.title=p.name;return el;}));
 let info=calibOn?`${CALIB_HELP} · 이 시각 점 ${pts.length}개`:'';
 if(calibOn&&d&&pts.length>=4){const lm=Object.fromEntries(landmarks(d).map(l=>[l.name,l]));const src=pts.map(p=>[p.x,p.y]),dst=pts.map(p=>[lm[p.name].X,lm[p.name].Y]);const H=homography(src,dst);
  if(H){const err=src.map((p,i)=>{const q=applyH(H,p);return Math.hypot(q[0]-dst[i][0],q[1]-dst[i][1]);});info+=` · 이 화면 변환 계산됨, 점 재투영 잔차 최대 ${Math.max(...err).toFixed(2)}m(4점이면 0 · 가정 치수) · 전체 구간 반영은 dev 재전파 필요`;}}
 $('calib-info').textContent=info;
}
$('calib-toggle').onclick=()=>{if(!calibOn&&!video.paused)video.pause();calibOn=!calibOn;if(calibOn)notice('재보정: 기준점을 고르고 영상에서 그 지점을 클릭하세요. 4점 이상(권장 5–6점, 약 30–60초).');renderCalib();};
calibOverlay.addEventListener('pointerdown',e=>{e.preventDefault();const p=videoPoint(e),name=$('calib-landmark').value;if(!name||p.x<0||p.y<0||p.x>1280||p.y>720)return;
 mutate(()=>{let c=calibEntry();if(!c){c={time:stamp(now()),points:[]};qdata().fieldCalib=(qdata().fieldCalib||[]);qdata().fieldCalib.push(c);}c.points=c.points.filter(x=>x.name!==name);c.points.push({name,x:+p.x.toFixed(1),y:+p.y.toFixed(1)});});
 const sel=$('calib-landmark');if(sel.selectedIndex<sel.options.length-1)sel.selectedIndex++;renderCalib();});
$('calib-undo').onclick=()=>mutate(()=>{const c=calibEntry();if(c){c.points.pop();if(!c.points.length)qdata().fieldCalib=qdata().fieldCalib.filter(x=>x!==c);}});
// 팀 색을 작전판 패널 CSS 변수로: 자동 마커·경기장 마커·수동 토큰·범례가 같은 색을 쓴다(팀 색 표시를 꺼도 수동 토큰·범례는 이 색)
function syncTeamColors(){const host=document.querySelector('.board-panel');if(!host)return;for(const [k,c] of Object.entries(project.teams?.colors||{}))host.style.setProperty(`--team-${k}`,c);}
// 팀 설정 패널 이름: 범례와 같은 롤롤FC/상대. 사용자가 지정한 이름(project.teams.names)이 있으면 그 이름.
const DEFAULT_TEAM_NAMES={team1:'롤롤FC',team2:'상대'};
function renderTeamNames(){const n=project.teams?.names||{};for(const el of document.querySelectorAll('#auto-team-panel [data-team-name]'))el.textContent=n[el.dataset.teamName]||DEFAULT_TEAM_NAMES[el.dataset.teamName];}
function renderTeamSettings(){const t=project.teams;renderTeamNames();$('team-ours').value=t?.ours||'';for(const k of ['team1','team2','gk','other'])if(document.activeElement!==$('team-color-'+k))$('team-color-'+k).value=t?.colors?.[k]||'#ffffff';syncTeamColors();}
$('team-ours').onchange=e=>mutate(()=>{project.teams.ours=e.target.value||null;});
for(const k of ['team1','team2','gk','other'])$('team-color-'+k).onchange=e=>mutate(()=>{project.teams.colors[k]=e.target.value;});
start();
