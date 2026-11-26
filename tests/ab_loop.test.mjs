import test from 'node:test';
import assert from 'node:assert/strict';
import {AB_EMPTY,canLoop,setA,setB,toggleLoop,loopTarget,loopLabel} from '../app/ab_loop.mjs';
const fmt=t=>t.toFixed(2);
const range=(a,b,on=false)=>({a,b,on});

test('loop cannot be enabled without A, without B, or with B <= A',()=>{
 assert.equal(canLoop(AB_EMPTY).ok,false);
 assert.equal(canLoop(range(150,null)).ok,false);
 assert.equal(canLoop(range(null,165)).ok,false);
 assert.equal(canLoop(range(150,150)).ok,false);
 assert.equal(canLoop(range(150,165)).ok,true);
 const r=toggleLoop(range(150,null));assert.equal(r.ok,false);assert.equal(r.state.on,false);assert.match(r.message,/B/);
});
test('A then B, then toggle on and off',()=>{
 let s=setA(AB_EMPTY,150).state;s=setB(s,165).state;assert.deepEqual(s,{a:150,b:165,on:false});
 s=toggleLoop(s).state;assert.equal(s.on,true);
 s=toggleLoop(s).state;assert.deepEqual(s,{a:150,b:165,on:false});
});
test('B at or before A is rejected and the state is kept',()=>{
 const s=range(150,165,true);
 for(const t of [150,149.96,0]){const r=setB(s,t);assert.equal(r.ok,false);assert.equal(r.state,s);}
 assert.deepEqual(setB(s,170).state,{a:150,b:170,on:true});
});
test('A moved to or past B clears B and turns the loop off',()=>{
 const r=setA(range(150,165,true),165);assert.deepEqual(r.state,{a:165,b:null,on:false});assert.ok(r.message);
 assert.deepEqual(setA(range(150,165,true),140).state,{a:140,b:165,on:true});
});
test('B may be set before A; a later A past it clears it',()=>{
 let s=setB(AB_EMPTY,165).state;assert.deepEqual(s,{a:null,b:165,on:false});
 assert.deepEqual(setA(s,150).state,{a:150,b:165,on:false});
 assert.deepEqual(setA(s,170).state.b,null);
});
test('loopTarget returns A only when on and at/after B (incl. user seek past B)',()=>{
 const s=range(150,165,true);
 assert.equal(loopTarget(s,164.9),null);
 assert.equal(loopTarget(s,165),150);
 assert.equal(loopTarget(s,400),150);
 assert.equal(loopTarget(s,164.99,{tolerance:.02}),150);
 assert.equal(loopTarget(s,100),null);
 assert.equal(loopTarget({...s,on:false},170),null);
 assert.equal(loopTarget(s,NaN),null);
});
test('B at the end of the video: ended returns to A',()=>{
 const s=range(150,1500,true);
 assert.equal(loopTarget(s,1499.9),null);
 assert.equal(loopTarget(s,1499.9,{ended:true}),150);
 assert.equal(loopTarget({...s,on:false},1500,{ended:true}),null);
});
test('invalid times are rejected without changing state',()=>{
 for(const t of [NaN,undefined,null,'']){assert.equal(setA(AB_EMPTY,t).ok,false);assert.equal(setB(AB_EMPTY,t).ok,false);}
});
test('label shows range, state and reason',()=>{
 assert.equal(loopLabel(AB_EMPTY,fmt),'A – · B – · 반복 꺼짐 · 시작점 A를 먼저 지정해 주세요.');
 assert.equal(loopLabel(range(150,165,true),fmt),'A 150.00 – B 165.00 · 반복 켜짐');
 assert.equal(loopLabel(range(150,165),fmt),'A 150.00 – B 165.00 · 반복 꺼짐');
});
