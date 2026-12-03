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
// action: 'toggle' | 'seek'(delta 포함) | 'setA' | 'setB'(#33) | 'fullscreen' | 'minimap'(#38) | 'blocked'(작전 모드) | 'ignore'(반복 Space 등, 기본동작만 막음)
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
  if(isSliderTarget(event.target))return null; // #33 타임라인 막대·손잡이(role=slider)는 방향키를 스스로 처리한다(AC12)
  if(mode==='tactics')return {action:'blocked',preventDefault:true};
  return {action:'seek',delta:key==='ArrowRight'?SEEK_STEP:-SEEK_STEP,preventDefault:true};
 }
 // #33 A–B: [ = 현재 위치를 A로, ] = 현재 위치를 B로(B면 반복 켬). 한글 입력에서도 조합되지 않는 키
 if(key==='['||key===']'){
  if(event.repeat)return {action:'ignore',preventDefault:true};
  if(mode==='tactics')return {action:'blocked',preventDefault:true};
  return {action:key==='['?'setA':'setB',preventDefault:true};
 }
 // #38 F = 영상+미니맵 전체 화면 들어가기/나가기, M = 전체 화면에서 미니맵 보이기/숨기기. 한글 자판(ㄹ·ㅡ)에서도 같은 자리 키(code)로 받는다
 if(event.code==='KeyF'||key==='f'||key==='F'){if(event.repeat)return {action:'ignore',preventDefault:true};return {action:'fullscreen',preventDefault:true};}
 if(event.code==='KeyM'||key==='m'||key==='M'){if(event.repeat)return {action:'ignore',preventDefault:true};return {action:'minimap',preventDefault:false};}
 return null;
}

// role=slider 요소(또는 그 안)인지
export function isSliderTarget(target){return !!(target&&typeof target.closest==='function'&&target.closest('[role=slider]'));}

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
