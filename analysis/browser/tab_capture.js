// 탭 녹화 spike 페이지 스크립트(작업 qitem-20261117022302). 기능 구현이 아니다.
// 현재 탭을 getDisplayMedia(preferCurrentTab)로 잡아 MediaRecorder로 녹화하고, 결과를 base64 조각으로 꺼낼 수 있게 한다.
// 로컬 원본 녹화 때는 같은 탭의 원본 <video> 재생을 rVFC로 기록(녹화 프레임 ↔ 원본 프레임 대응 확인용 dev 기록).
(()=>{
const S=self.__tc={recs:{},log:[],chunks:{},CH:2*1024*1024};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
S.localPage=async(name,startSec)=>{
 document.body.style.cssText='margin:0;background:#000;overflow:hidden';
 const v=document.createElement('video');v.muted=true;v.playsInline=true;v.style.cssText='position:fixed;left:0;top:0;width:100vw;height:100vh;object-fit:contain;background:#000';
 v.src='/video/'+encodeURIComponent(name);document.body.append(v);S.video=v;
 await new Promise((ok,fail)=>{v.onloadeddata=ok;v.onerror=()=>fail(Error('video error'))});
 v.currentTime=startSec;await new Promise(r=>v.addEventListener('seeked',r,{once:true}));
 return {w:v.videoWidth,h:v.videoHeight,inner:[innerWidth,innerHeight],dpr:devicePixelRatio};
};
S.start=async(opts={})=>{
 const stream=await navigator.mediaDevices.getDisplayMedia({video:{frameRate:opts.fps||30,width:opts.w||1280,height:opts.h||720},audio:false,preferCurrentTab:true,selfBrowserSurface:'include'});
 S.keepPlaying=!!opts.keepPlaying;S.stream=stream;const tr=stream.getVideoTracks()[0];S.settings=tr.getSettings();S.t0=performance.now();
 for(const [key,mime] of Object.entries(opts.types||{mp4:'video/mp4;codecs=avc1.640028',webm:'video/webm;codecs=vp9'})){
  if(!MediaRecorder.isTypeSupported(mime))continue;
  const rec=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:opts.bps||8000000});const parts=[];
  rec.ondataavailable=e=>{if(e.data.size)parts.push(e.data)};S.recs[key]={rec,parts,mime,startedAt:null};
 }
 const v=S.video;
 if(v){const cb=(now,meta)=>{S.log.push({t:+(now-S.t0).toFixed(1),mt:meta.mediaTime,pf:meta.presentedFrames});if(!S.stopped)v.requestVideoFrameCallback(cb)};v.requestVideoFrameCallback(cb);}
 for(const r of Object.values(S.recs)){r.rec.start(1000);r.startedAt=+(performance.now()-S.t0).toFixed(1);}
 if(v)await v.play();
 return {settings:S.settings,recs:Object.fromEntries(Object.entries(S.recs).map(([k,r])=>[k,r.mime]))};
};
S.stop=async()=>{
 S.stopped=true;const out={};
 for(const [k,r] of Object.entries(S.recs)){await new Promise(ok=>{r.rec.onstop=ok;r.rec.stop()});const blob=new Blob(r.parts,{type:r.mime});S.chunks[k]=new Uint8Array(await blob.arrayBuffer());out[k]={bytes:blob.size,mime:r.mime,startedAt:r.startedAt};}
 if(!S.keepPlaying)S.video?.pause();S.stream.getTracks().forEach(t=>t.stop());
 out.stoppedAt=+(performance.now()-S.t0).toFixed(1);out.mediaTimeEnd=S.video?.currentTime;out.rvfc=S.log.length;
 return out;
};
S.count=k=>Math.ceil(S.chunks[k].length/S.CH);
S.chunk=(k,i)=>{const a=S.chunks[k].subarray(i*S.CH,(i+1)*S.CH);let s='';for(let j=0;j<a.length;j+=32768)s+=String.fromCharCode.apply(null,a.subarray(j,j+32768));return btoa(s)};
S.recordFor=async(ms,opts)=>{const st=await S.start(opts);await sleep(ms);const sp=await S.stop();return {start:st,stop:sp,log:S.log}};
})();
