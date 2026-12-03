import test from 'node:test';
import assert from 'node:assert/strict';
import {shortcutFor,suppressSpaceKeyup,seekTarget,isEditableTarget,SEEK_STEP} from '../app/shortcuts.mjs';
const el=(tagName,extra={})=>({tagName,isContentEditable:false,closest:()=>null,...extra});
const key=(k,extra={})=>({key:k,code:k===' '?'Space':k,target:el('BODY'),repeat:false,isComposing:false,ctrlKey:false,altKey:false,metaKey:false,shiftKey:false,defaultPrevented:false,...extra});

test('Space toggles playback and cancels the default (page scroll / button activation)',()=>{
 assert.deepEqual(shortcutFor(key(' ')),{action:'toggle',preventDefault:true});
 assert.deepEqual(shortcutFor(key(' ',{target:el('BUTTON')})),{action:'toggle',preventDefault:true});
 assert.deepEqual(shortcutFor(key('Spacebar',{code:''})),{action:'toggle',preventDefault:true});
});
test('held Space (auto-repeat) does not toggle again but still blocks scrolling',()=>{
 assert.deepEqual(shortcutFor(key(' ',{repeat:true})),{action:'ignore',preventDefault:true});
});
test('left/right arrows seek by 10 seconds; held arrows keep seeking',()=>{
 assert.equal(SEEK_STEP,10);
 assert.deepEqual(shortcutFor(key('ArrowRight')),{action:'seek',delta:10,preventDefault:true});
 assert.deepEqual(shortcutFor(key('ArrowLeft')),{action:'seek',delta:-10,preventDefault:true});
 assert.equal(shortcutFor(key('ArrowRight',{repeat:true})).action,'seek');
 assert.equal(shortcutFor(key('ArrowRight',{target:el('BUTTON',{dataset:{uid:'home-6'}})})).action,'seek','plain arrows on a focused player token seek video');
});
test('up/down and other keys are not video shortcuts',()=>{
 for(const k of ['ArrowUp','ArrowDown','Enter','k','j','l','Tab'])assert.equal(shortcutFor(key(k)),null,k);
});
test('text entry, selects, sliders, contenteditable are never intercepted',()=>{
 for(const tag of ['INPUT','TEXTAREA','SELECT','input'])for(const k of [' ','ArrowLeft','ArrowRight'])assert.equal(shortcutFor(key(k,{target:el(tag)})),null,`${tag} ${k}`);
 assert.equal(shortcutFor(key(' ',{target:el('DIV',{isContentEditable:true})})),null);
 assert.equal(shortcutFor(key(' ',{target:el('SPAN',{closest:s=>s.includes('contenteditable')?{}:null})})),null);
 assert.equal(isEditableTarget(null),false);
});
test('IME composition is not intercepted',()=>{
 assert.equal(shortcutFor(key(' ',{isComposing:true})),null);
 assert.equal(shortcutFor(key('Process',{code:'Space',keyCode:229})),null);
});
test('Ctrl/Alt/Meta/Shift combinations are left to the browser or player nudge',()=>{
 for(const mod of ['ctrlKey','altKey','metaKey','shiftKey'])for(const k of [' ','ArrowLeft','ArrowRight'])assert.equal(shortcutFor(key(k,{[mod]:true})),null,`${mod} ${k}`);
});
test('an already-handled event (e.g. Shift+arrow player nudge) is ignored',()=>{
 assert.equal(shortcutFor(key('ArrowLeft',{defaultPrevented:true})),null);
});
test('tactics mode never changes video time or playback',()=>{
 for(const k of [' ','ArrowLeft','ArrowRight'])assert.deepEqual(shortcutFor(key(k),{mode:'tactics'}),{action:'blocked',preventDefault:true});
});
test('seek target is clamped to 0..duration',()=>{
 assert.equal(seekTarget(30,10,1500),40);
 assert.equal(seekTarget(5,-10,1500),0);
 assert.equal(seekTarget(1495,10,1500),1500);
 assert.equal(seekTarget(NaN,10,1500),10);
 assert.equal(seekTarget(20,10,NaN),20,'unknown duration never seeks past current');
 assert.equal(seekTarget(20,-10,0),10);
});
test('Space keyup is suppressed outside inputs so a focused button is not clicked twice',()=>{
 assert.equal(suppressSpaceKeyup(key(' ',{target:el('BUTTON')})),true);
 assert.equal(suppressSpaceKeyup(key(' ',{target:el('INPUT')})),false);
 assert.equal(suppressSpaceKeyup(key('Enter',{target:el('BUTTON')})),false);
 assert.equal(suppressSpaceKeyup(key(' ',{ctrlKey:true})),false);
});
test('#33: [ and ] set A and B; blocked in tactics mode; arrows on a role=slider are left to the slider',()=>{
 assert.deepEqual(shortcutFor(key('[')),{action:'setA',preventDefault:true});
 assert.deepEqual(shortcutFor(key(']')),{action:'setB',preventDefault:true});
 assert.equal(shortcutFor(key(']'),{mode:'tactics'}).action,'blocked');
 assert.equal(shortcutFor(key('[',{target:el('INPUT')})),null);
 assert.equal(shortcutFor(key('[',{isComposing:true})),null);
 const slider=el('SPAN',{closest:s=>s==='[role=slider]'?{}:null});
 assert.equal(shortcutFor(key('ArrowRight',{target:slider})),null);
 assert.equal(shortcutFor(key(' ',{target:slider})).action,'toggle');
});

test('#38 F toggles the video+minimap fullscreen (also with Korean layout), M toggles the minimap; inputs and modifiers are left alone',()=>{
 assert.deepEqual(shortcutFor(key('f')),{action:'fullscreen',preventDefault:true});
 assert.deepEqual(shortcutFor(key('ㄹ',{code:'KeyF'})),{action:'fullscreen',preventDefault:true});
 assert.deepEqual(shortcutFor(key('f'),{mode:'tactics'}),{action:'fullscreen',preventDefault:true});
 assert.deepEqual(shortcutFor(key('f',{repeat:true})),{action:'ignore',preventDefault:true});
 assert.equal(shortcutFor(key('f',{target:el('INPUT')})),null);
 assert.equal(shortcutFor(key('F',{shiftKey:true})),null);
 assert.equal(shortcutFor(key('f',{ctrlKey:true})),null);
 assert.deepEqual(shortcutFor(key('ㅡ',{code:'KeyM'})),{action:'minimap',preventDefault:false});
});
