import test from 'node:test';
import assert from 'node:assert/strict';
import {freshProject,frameAt,putFrame,makeTactic,History,clone,validateProject} from '../app/model.mjs';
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
