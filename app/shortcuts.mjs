// 영상 단축키 판단 로직. DOM 없이 테스트할 수 있도록 순수 함수로 둔다.
// Space: 재생/일시정지, ArrowRight: +10초, ArrowLeft: -10초 (0~duration 범위)
export const SEEK_STEP=10;

const TEXT_INPUT_TAGS=new Set(['INPUT','TEXTAREA','SELECT']);

// 입력 중인 요소에서는 키를 가로채지 않는다(range 슬라이더의 방향키 포함).
export function isEditableTarget(target){
 if(!target)return false;
 if(TEXT_INPUT_TAGS.has(String(target.tagName||'').toUpperCase()))return true;
 if(target.isContentEditable)return true;
 if(typeof target.closest==='function'&&target.closest('[contenteditable]:not([contenteditable="false"])'))return true;
 return false;
}

// 반환값: null(관여하지 않음) 또는 {action,preventDefault}
// action: 'toggle' | 'seek'(delta 포함) | 'blocked'(작전 모드) | 'ignore'(반복 Space 등, 기본동작만 막음)
export function shortcutFor(event,{mode='analysis'}={}){
 if(!event||event.defaultPrevented)return null;
 if(event.isComposing||event.keyCode===229)return null;
 if(event.ctrlKey||event.altKey||event.metaKey||event.shiftKey)return null;
 if(isEditableTarget(event.target))return null;
 const key=event.key===' '||event.key==='Spacebar'||event.code==='Space'?'Space':event.key;
 if(key==='Space'){
  if(event.repeat)return {action:'ignore',preventDefault:true};
  if(mode==='tactics')return {action:'blocked',preventDefault:true};
  return {action:'toggle',preventDefault:true};
 }
 if(key==='ArrowRight'||key==='ArrowLeft'){
  if(mode==='tactics')return {action:'blocked',preventDefault:true};
  return {action:'seek',delta:key==='ArrowRight'?SEEK_STEP:-SEEK_STEP,preventDefault:true};
 }
 return null;
}

// 버튼에 초점이 있을 때 Space keyup이 버튼 클릭으로 이어지지 않게 막을지 판단한다.
export function suppressSpaceKeyup(event){
 if(!event||event.defaultPrevented)return false;
 if(!(event.key===' '||event.key==='Spacebar'||event.code==='Space'))return false;
 if(event.ctrlKey||event.altKey||event.metaKey||event.shiftKey)return false;
 return !isEditableTarget(event.target);
}

export function seekTarget(current,delta,duration){
 const now=Number.isFinite(current)?current:0;
 const end=Number.isFinite(duration)&&duration>0?duration:Math.max(0,now);
 return Math.max(0,Math.min(end,now+delta));
}
