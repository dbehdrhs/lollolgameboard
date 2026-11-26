// A–B 구간 반복 판단 로직(#21). DOM 없이 테스트할 수 있도록 순수 함수로 둔다.
// 상태: {a:number|null, b:number|null, on:boolean}. 함수는 상태를 바꾸지 않고 새 상태를 돌려준다.
export const AB_EMPTY=Object.freeze({a:null,b:null,on:false});
const num=t=>Number.isFinite(Number(t))&&t!==null&&t!==''?Math.max(0,Number(t)):null;

// 반복을 켤 수 있는지와, 켤 수 없으면 그 이유
export function canLoop(s){
 if(!s||s.a===null)return {ok:false,reason:'시작점 A를 먼저 지정해 주세요.'};
 if(s.b===null)return {ok:false,reason:'끝점 B를 지정하면 반복할 수 있습니다.'};
 if(!(s.b>s.a))return {ok:false,reason:'끝점 B는 시작점 A보다 뒤여야 합니다.'};
 return {ok:true,reason:''};
}

// A 지정: B 이상으로 다시 지정하면 B를 지우고 반복을 끈다.
export function setA(s,t){
 const a=num(t);if(a===null)return {state:s,message:'현재 영상 시각을 읽지 못했습니다.',ok:false};
 if(s.b!==null&&a>=s.b)return {state:{a,b:null,on:false},message:'A가 B 이후라 B를 지우고 반복을 껐습니다. B를 다시 지정해 주세요.',ok:true};
 return {state:{...s,a},message:'',ok:true};
}

// B 지정: A 이하이면 거절한다(상태 그대로).
export function setB(s,t){
 const b=num(t);if(b===null)return {state:s,message:'현재 영상 시각을 읽지 못했습니다.',ok:false};
 if(s.a!==null&&b<=s.a)return {state:s,message:'끝점 B는 시작점 A보다 뒤여야 합니다. 영상을 A 뒤로 옮긴 다음 지정해 주세요.',ok:false};
 return {state:{...s,b},message:'',ok:true};
}

// 반복 켜기/끄기. 켤 수 없으면 상태 그대로 두고 이유를 돌려준다.
export function toggleLoop(s){
 if(s.on)return {state:{...s,on:false},message:'',ok:true};
 const c=canLoop(s);if(!c.ok)return {state:s,message:c.reason,ok:false};
 return {state:{...s,on:true},message:'',ok:true};
}

// 반복 중 재생 위치 t가 B에 닿았거나 지나면 돌아갈 위치(A)를, 아니면 null.
// tolerance: 다음 프레임이 B를 넘을 때 미리 돌아가도록 주는 여유(초, 보통 반 프레임).
// ended: 영상 끝에 도달(B가 영상 끝인 경우).
export function loopTarget(s,t,{tolerance=0,ended=false}={}){
 if(!s?.on||!canLoop(s).ok)return null;
 if(ended)return s.a;
 if(!Number.isFinite(t))return null;
 return t+tolerance>=s.b?s.a:null;
}

// 재생 제어 영역에 보일 상태 문구
export function loopLabel(s,format){
 const p=v=>v===null?'–':format(v);
 const c=canLoop(s);
 const tail=s.on?'반복 켜짐':c.ok?'반복 꺼짐':`반복 꺼짐 · ${c.reason}`;
 const sep=s.a!==null&&s.b!==null?' – ':' · ';
 return `A ${p(s.a)}${sep}B ${p(s.b)} · ${tail}`;
}
