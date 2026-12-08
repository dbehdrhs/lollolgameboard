import test from 'node:test';
import assert from 'node:assert/strict';
import {freshProject,frameAt,putFrame,makeTactic,History,clone,validateProject,DEFAULT_MATCH} from '../app/model.mjs';
const videos=[1,2,3,4].map(quarter=>({quarter,duration:1500}));
const player={id:'home-6',team:'home',number:'6',x:.4,y:.5};
const ball={id:'ball',team:'ball',number:'공',x:.5,y:.55};
test('record timestamps and quarters are isolated with no unobserved extrapolation',()=>{
 const p=freshProject();putFrame(p.quarters[1],30,[player]);
 assert.equal(frameAt(p.quarters[1],30).positions.length,1);
 assert.equal(frameAt(p.quarters[1],30.5).kind,'empty');
 assert.equal(frameAt(p.quarters[2],30).kind,'empty');
});
test('interpolates only between nearby records and marks predicted positions',()=>{
 const p=freshProject(),q=p.quarters[1];putFrame(q,30,[player,ball]);putFrame(q,31,[{...player,x:.6,y:.6},{...ball,x:.7,y:.65}]);
 const middle=frameAt(q,30.5);assert.equal(middle.kind,'interpolated');assert.equal(middle.positions.length,2);assert.equal(middle.positions.every(position=>position.predicted),true);assert.ok(Math.abs(middle.positions[0].x-.504)<.001);
 putFrame(q,40,[player]);assert.equal(frameAt(q,35).kind,'empty');
});
test('recording copies source positions and replaces the same timestamp',()=>{
 const p=freshProject(),points=[clone(player)];putFrame(p.quarters[1],30,points);points[0].x=.9;
 assert.equal(frameAt(p.quarters[1],30).positions[0].x,.4);
 putFrame(p.quarters[1],30,[ball]);assert.equal(p.quarters[1].frames.length,1);
 assert.equal(frameAt(p.quarters[1],30).positions[0].team,'ball');
});
test('a tactic stores a deep independent snapshot and fixed source time',()=>{
 const p=freshProject(),q=p.quarters[1];putFrame(q,30,[player,ball]);
 const t=makeTactic(q,30,frameAt(q,30).positions,'A안','tactic-1');t.positions[0].x=.8;
 assert.equal(frameAt(q,30).positions[0].x,.4);assert.equal(t.anchor,30);
 assert.throws(()=>makeTactic(q,30,[],'빈 작전','tactic-2'));
});
test('undo and redo restore snapshots without retaining mutable references',()=>{
 const h=new History(2),before=freshProject();h.push(before);const after=clone(before);putFrame(after.quarters[1],30,[player]);
 const old=h.undo(after);assert.equal(old.quarters[1].frames.length,0);
 assert.equal(h.redo(old).quarters[1].frames.length,1);
 h.push(old);assert.equal(h.redo(after),null);
});
test('project import accepts a valid export but strips unknown fields',()=>{
 const p=freshProject();putFrame(p.quarters[1],30,[player]);p.extra='ignored';
 assert.equal(validateProject(p,videos).extra,undefined);
 assert.equal(validateProject(p,videos).quarters[1].frames[0].time,30);
});
for(const [name,change] of [
 ['wrong version',p=>p.version=9],['foreign project',p=>p.match='other'],
 ['missing quarter',p=>delete p.quarters[2]],['too late time',p=>p.quarters[1].frames[0].time=9000],
 ['invalid coordinate',p=>p.quarters[1].frames[0].positions[0].x=3],
 ['NaN coordinate',p=>p.quarters[1].frames[0].positions[0].x=NaN],
 ['unknown team',p=>p.quarters[1].frames[0].positions[0].team='unknown'],
 ['duplicate players',p=>p.quarters[1].frames[0].positions.push(clone(player))],
 ['invalid ID selector',p=>p.quarters[1].frames[0].positions[0].id='bad"id'],
 ['invalid label',p=>p.quarters[1].frames[0].positions[0].number='<b>'],
 ['too many players',p=>p.quarters[1].frames[0].positions=Array.from({length:61},(_,i)=>({...player,id:'p'+i}))]
])test('reject import: '+name,()=>{const p=freshProject();putFrame(p.quarters[1],30,[player]);change(p);assert.throws(()=>validateProject(p,videos));});
test('user text stays data rather than being silently HTML-filtered',()=>{
 const p=freshProject();p.quarters[1].scenes.push({id:'scene-1',time:30,title:'<img src=x onerror=alert(1)>',tag:'기타',note:'<script>bad</script>'});
 assert.equal(validateProject(p,videos).quarters[1].scenes[0].title,p.quarters[1].scenes[0].title);
});
test('validation does not mutate the previous project on rejection',()=>{
 const valid=freshProject(),incoming=clone(valid);incoming.quarters[1].frames='wrong';assert.throws(()=>validateProject(incoming,videos));assert.deepEqual(valid,freshProject());
});
test('team settings and per-track team fixes survive validation; old projects get defaults',()=>{
 const p=freshProject();p.teams.ours='team2';p.teams.colors.team1='#112233';p.quarters[1].teamFix={'auto-board-v4|3:17':'team1'};
 const v=validateProject(clone(p),videos);assert.equal(v.teams.ours,'team2');assert.equal(v.teams.colors.team1,'#112233');assert.deepEqual(v.quarters[1].teamFix,{'auto-board-v4|3:17':'team1'});
 const old=clone(p);delete old.teams;for(const q of [1,2,3,4])delete old.quarters[q].teamFix;const w=validateProject(old,videos);assert.equal(w.teams.ours,null);assert.deepEqual(w.quarters[2].teamFix,{});
 const bad=clone(p);bad.quarters[1].teamFix={'x|1:2':'team9'};assert.throws(()=>validateProject(bad,videos));
 const bad2=clone(p);bad2.teams.colors.team1='red';assert.throws(()=>validateProject(bad2,videos));
});

// 팀 색 이전(2026-11-20): 이전 기본색(파랑·주황)만 한 번 새 기본색(롤롤 분홍·상대 흰색)으로, 사용자 색·위치는 그대로
test('team palette: fresh projects use 롤롤 pink / opponent white with palette 2',()=>{
 const t=freshProject().teams;assert.equal(t.palette,2);assert.equal(t.colors.team1,'#ff5fa2');assert.equal(t.colors.team2,'#ffffff');
});
test('team palette: old default colors migrate once, custom colors and records are kept',()=>{
 const p=freshProject();putFrame(p.quarters[1],30,[player]);
 p.teams={ours:'team1',colors:{team1:'#4FC3F7',team2:'#ff7043',gk:'#123456',other:'#c9c9c9'}};   // palette 없음 = 이전 자료
 const v=validateProject(p,videos);
 assert.deepEqual(v.teams.colors,{team1:'#ff5fa2',team2:'#ffffff',gk:'#123456',other:'#c9c9c9'});
 assert.equal(v.teams.palette,2);assert.equal(v.teams.ours,'team1');assert.equal(v.quarters[1].frames[0].positions[0].x,.4);
 const c=freshProject();c.teams={colors:{team1:'#00ff00',team2:'#ff7043'}};   // 사용자 색은 그대로, 이전 기본색만 바뀜
 assert.deepEqual([validateProject(c,videos).teams.colors.team1,validateProject(c,videos).teams.colors.team2],['#00ff00','#ffffff']);
 const again=validateProject(v,videos);assert.deepEqual(again.teams.colors,v.teams.colors);   // 두 번째는 바뀌는 것 없음
 // 사용자 지정 팀 이름(선택): 보존·검증. 없으면 names 없음(화면 기본 롤롤FC/상대). 자료 키는 그대로.
 const named=freshProject();named.teams.names={team1:' 우리FC ',team2:'원스FC'};
 assert.deepEqual(validateProject(clone(named),videos).teams.names,{team1:'우리FC',team2:'원스FC'});
 assert.equal(validateProject(clone(freshProject()),videos).teams.names,undefined);
 for(const bad of [{team1:''},{team1:'x'.repeat(41)},{team1:3},'롤롤'])assert.throws(()=>{const b=freshProject();b.teams.names=bad;validateProject(b,videos);});
 const chosen=freshProject();chosen.teams={palette:2,colors:{team1:'#4fc3f7',team2:'#ff7043'}};   // 이전 뒤 사용자가 일부러 고른 파랑·주황은 그대로
 assert.deepEqual([validateProject(chosen,videos).teams.colors.team1,validateProject(chosen,videos).teams.colors.team2],['#4fc3f7','#ff7043']);
});
// #23 경기 구분: 기본 경기는 인자 없이 예전 자료와 같고, 옛 저장 자료가 그대로 읽힌다. 다른 경기는 자기 쿼터만 받는다
test('default match project is unchanged and old saved projects still load',()=>{
 const old={version:1,match:'lollolfc-wons-2026-11-01',teams:freshProject().teams,field:freshProject().field,
  quarters:Object.fromEntries([1,2,3,4].map(q=>[q,{frames:[],scenes:[],tactics:[],camera:{enabled:true,x:.5,y:.5,width:.82,height:.72},cameraFrames:[],teamFix:{},fieldCalib:[]}]))};
 assert.deepEqual(freshProject(),old);
 assert.deepEqual(freshProject(DEFAULT_MATCH),old);
 const saved=freshProject();putFrame(saved.quarters[3],30,[player]);
 const raw=JSON.parse(JSON.stringify(saved));
 assert.deepEqual(validateProject(raw,videos),validateProject(raw,videos,DEFAULT_MATCH));
 assert.equal(validateProject(raw,videos).quarters[3].frames[0].positions[0].id,'home-6');
 assert.throws(()=>validateProject({...raw,match:'x'},videos),/이 예제의 프로젝트 JSON이 아닙니다/);
});
test('another match keeps its own quarters and rejects other match exports',()=>{
 const m={id:'261206_01',quarters:[1]},vids=[{quarter:1,duration:1311}];
 const p=freshProject(m);
 assert.equal(p.match,'261206_01');assert.deepEqual(Object.keys(p.quarters),['1']);
 putFrame(p.quarters[1],12.4,[player]);
 const back=validateProject(JSON.parse(JSON.stringify(p)),vids,m);
 assert.equal(back.quarters[1].frames[0].time,12.4);
 assert.throws(()=>validateProject(freshProject(),vids,m),/이 경기의 프로젝트 JSON이 아닙니다/);
 assert.throws(()=>validateProject(p,videos),/이 예제의 프로젝트 JSON이 아닙니다/);
 assert.throws(()=>validateProject({...p,quarters:{1:p.quarters[1],2:p.quarters[1]}},vids,m),/쿼터 1 정보가 필요합니다/);
});
