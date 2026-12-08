// 기존 Chrome 디코더로 원본 MP4 프레임을 읽고 영상 특성을 측정하는 페이지 주입 스크립트.
// 설치·다운로드 없음. 같은 출처(scripts/serve_local.py, 127.0.0.1)에서 실행해야 canvas를 읽을 수 있다.
// 측정값은 원본 1280x720 픽셀 기준으로 환산해 보고한다. 검출·추적은 하지 않는다.
(()=>{
const FPS_TICKS=512, TIMESCALE=12800; // analysis/mp4_index.py로 4개 파일 모두 확인한 값
const SMALL_W=160, SMALL_H=90;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let video=null, canvas=null, ctx=null, small=null, sctx=null;

// frame(#64, 원스FC 외 영상): {width,height,maxGap}. 캔버스를 이 크기로 고정해 줄여 그리고, 프레임 i = 시각 (i+0.5)/25의 표시 프레임(25fps 격자).
// 그래서 뒤 단계(추적·보드·앱)의 25fps·1280x720 가정이 그대로 맞는다. 원본 파일은 바꾸지 않는다. 없으면 원본 크기·원스FC 틱 정렬 그대로.
let FRAME=null,lastMedia=null,FRAME_DEFAULT=null;
function setFrame(f){FRAME_DEFAULT=f;}
async function open(name,frame=FRAME_DEFAULT){
 video?.remove();FRAME=frame;lastMedia=null;
 video=document.createElement('video');video.muted=true;video.preload='auto';video.crossOrigin='anonymous';
 video.src='/video/'+encodeURIComponent(name);document.body.append(video);
 await new Promise((ok,fail)=>{video.onloadeddata=ok;video.onerror=()=>fail(Error('video error '+video.error?.code));});
 canvas=new OffscreenCanvas(FRAME?FRAME.width:video.videoWidth,FRAME?FRAME.height:video.videoHeight);ctx=canvas.getContext('2d',{willReadFrequently:true});
 small=new OffscreenCanvas(SMALL_W,SMALL_H);sctx=small.getContext('2d',{willReadFrequently:true});
 return {name,width:video.videoWidth,height:video.videoHeight,duration:video.duration,canvas:[canvas.width,canvas.height]};
}

// 프레임 index의 표시 구간 가운데로 이동해 실제로 표시된 프레임의 mediaTime(PTS)을 받는다.
async function grabFrame(index){
 const target=(index*FPS_TICKS+FPS_TICKS/2)/TIMESCALE;
 const presented=new Promise(resolve=>video.requestVideoFrameCallback((now,meta)=>resolve(meta)));
 video.currentTime=target;
 await new Promise(r=>video.addEventListener('seeked',r,{once:true}));
 const meta=await Promise.race([presented,sleep(2000).then(()=>null)]);
 if(!FRAME){
  ctx.drawImage(video,0,0);
  const mediaTime=meta?meta.mediaTime:null;
  const ptsTicks=mediaTime==null?null:Math.round(mediaTime*TIMESCALE);
  return {requestedIndex:index,requestedTime:target,mediaTime,ptsTicks,decodedIndex:ptsTicks==null?null:ptsTicks/FPS_TICKS,aligned:ptsTicks===index*FPS_TICKS};
 }
 ctx.drawImage(video,0,0,canvas.width,canvas.height);
 // 새 프레임이 안 오면(원본 프레임 빠짐: 격자 두 점이 같은 원본 프레임) 직전 표시 프레임이 그대로 보이는 것이다.
 const repeated=!meta,mediaTime=meta?meta.mediaTime:lastMedia;lastMedia=mediaTime;
 const ptsTicks=mediaTime==null?null:Math.round(mediaTime*TIMESCALE);
 const aligned=mediaTime!=null&&mediaTime<=target+1e-6&&target-mediaTime<FRAME.maxGap;
 return {requestedIndex:index,requestedTime:target,mediaTime,ptsTicks,decodedIndex:index,aligned,repeated};
}

function grayFrom(c,w,h,source){c.drawImage(source,0,0,w,h);const d=c.getImageData(0,0,w,h).data,g=new Float32Array(w*h);for(let i=0;i<w*h;i++)g[i]=.299*d[4*i]+.587*d[4*i+1]+.114*d[4*i+2];return g;}

// 아래쪽 촬영시각/워터마크 띠와 가장자리를 빼고 비교한다.
const ROI={x0:12,x1:SMALL_W-12,y0:8,y1:Math.round(SMALL_H*.84)};
function sample(g,x,y){const xi=Math.floor(x),yi=Math.floor(y);if(xi<0||yi<0||xi>=SMALL_W-1||yi>=SMALL_H-1)return NaN;const fx=x-xi,fy=y-yi,i=yi*SMALL_W+xi;return g[i]*(1-fx)*(1-fy)+g[i+1]*fx*(1-fy)+g[i+SMALL_W]*(1-fx)*fy+g[i+SMALL_W+1]*fx*fy;}
// 이전 프레임 a의 점 p가 다음 프레임 b의 c+s*(p-c)+t 에 보인다고 보고 평균 절대차가 가장 작은 (tx,ty,s)를 찾는다.
function globalMotion(a,b){
 const cx=SMALL_W/2,cy=SMALL_H/2;let best={cost:Infinity};
 const cost=(tx,ty,s)=>{let sum=0,n=0;for(let y=ROI.y0;y<ROI.y1;y+=2)for(let x=ROI.x0;x<ROI.x1;x+=2){const v=sample(b,cx+s*(x-cx)+tx,cy+s*(y-cy)+ty);if(Number.isNaN(v))continue;sum+=Math.abs(v-a[y*SMALL_W+x]);n++;}return n>500?sum/n:Infinity;};
 for(const s of [.94,.96,.98,1,1.02,1.04,1.06])for(let ty=-6;ty<=6;ty++)for(let tx=-14;tx<=14;tx++){const c=cost(tx,ty,s);if(c<best.cost)best={tx,ty,s,cost:c};}
 for(const step of [.5,.25])for(const ds of [0,-.005,.005]){for(const dy of [-step,0,step])for(const dx of [-step,0,step]){const c=cost(best.tx+dx,best.ty+dy,best.s+ds);if(c<best.cost)best={tx:best.tx+dx,ty:best.ty+dy,s:best.s+ds,cost:c};}}
 const identity=cost(0,0,1);
 return {...best,identityCost:identity};
}
function histogram(g){const h=new Float32Array(32);for(let y=ROI.y0;y<ROI.y1;y++)for(let x=ROI.x0;x<ROI.x1;x++)h[Math.min(31,g[y*SMALL_W+x]>>3)]++;const n=(ROI.x1-ROI.x0)*(ROI.y1-ROI.y0);return h.map(v=>v/n);}
// 640x360 회색조 라플라시안 분산(상대적 선명도). 아래 워터마크 띠 제외.
function sharpness(){const w=640,h=360,c=new OffscreenCanvas(w,h),x=c.getContext('2d',{willReadFrequently:true});const g=grayFrom(x,w,h,canvas);let s=0,s2=0,n=0;for(let y=1;y<Math.round(h*.84);y++)for(let i=1;i<w-1;i++){const k=y*w+i,l=4*g[k]-g[k-1]-g[k+1]-g[k-w]-g[k+w];s+=l;s2+=l*l;n++;}const m=s/n;return s2/n-m*m;}
function grassRatio(){const d=sctx.getImageData(0,0,SMALL_W,SMALL_H).data;let n=0;for(let i=0;i<SMALL_W*SMALL_H;i++){const r=d[4*i],g=d[4*i+1],b=d[4*i+2];if(g>r*1.08&&g>b*1.05&&g>50)n++;}return n/(SMALL_W*SMALL_H);}
async function jpeg(quality=.92){const blob=await canvas.convertToBlob({type:'image/jpeg',quality});const buf=new Uint8Array(await blob.arrayBuffer());let s='';for(let i=0;i<buf.length;i+=32768)s+=String.fromCharCode.apply(null,buf.subarray(i,i+32768));return btoa(s);}

// [t0,t1) 초 구간을 stepFrames 간격으로 읽어 연속 측정한다. saveEveryFrames 간격 프레임은 JPEG로 돌려준다.
async function characterize(name,t0,t1,stepFrames=5,saveEveryFrames=50){
 const info=await open(name);const startIdx=Math.round(t0*TIMESCALE/FPS_TICKS),endIdx=Math.round(t1*TIMESCALE/FPS_TICKS);
 const rows=[],saved=[];let prev=null,prevHist=null;const t=performance.now();
 for(let i=startIdx;i<endIdx;i+=stepFrames){
  const f=await grabFrame(i);const g=grayFrom(sctx,SMALL_W,SMALL_H,canvas),hist=histogram(g);
  const row={...f,sharpness:+sharpness().toFixed(1),grass:+grassRatio().toFixed(3)};
  if(prev){const m=globalMotion(prev,g);row.motion={tx_px:+(m.tx*8).toFixed(2),ty_px:+(m.ty*8).toFixed(2),scale:+m.s.toFixed(4),residual:+m.cost.toFixed(2),noMotionResidual:+m.identityCost.toFixed(2)};row.histL1=+hist.reduce((s,v,k)=>s+Math.abs(v-prevHist[k]),0).toFixed(3);}
  if((i-startIdx)%saveEveryFrames===0)saved.push({index:i,ptsTicks:f.ptsTicks,b64:await jpeg()});
  rows.push(row);prev=g;prevHist=hist;
 }
 return {info,t0,t1,stepFrames,elapsedMs:Math.round(performance.now()-t),rows,saved};
}

// 연속 프레임(모든 프레임) 묶음을 JPEG로 돌려준다.
async function burst(name,t0,count,quality=.95){await open(name);const start=Math.round(t0*TIMESCALE/FPS_TICKS),out=[];for(let i=start;i<start+count;i++){const f=await grabFrame(i);out.push({...f,b64:await jpeg(quality)});}return out;}

async function capabilities(){
 const out={userAgent:navigator.userAgent,webcodecs:'VideoDecoder' in self,webgpu:'gpu' in navigator,hardwareConcurrency:navigator.hardwareConcurrency};
 if(out.webcodecs){try{out.h264HwSupport=await VideoDecoder.isConfigSupported({codec:'avc1.640028',codedWidth:1280,codedHeight:720,hardwareAcceleration:'prefer-hardware'});out.h264HwSupport={supported:out.h264HwSupport.supported};}catch(e){out.h264HwSupport=String(e);}}
 if(out.webgpu){try{const a=await navigator.gpu.requestAdapter({powerPreference:'high-performance'});out.webgpuAdapter=a?{vendor:a.info?.vendor,architecture:a.info?.architecture,device:a.info?.device,description:a.info?.description,maxBufferSize:a.limits.maxBufferSize,maxStorageBufferBindingSize:a.limits.maxStorageBufferBindingSize,features:[...a.features].slice(0,20)}:null;}catch(e){out.webgpuAdapter=String(e);}}
 return out;
}

// 원본 프레임의 [x,y,w,h] 영역을 zoom배 최근접 확대하고 10px마다 격자(50px마다 진하게)를 그려 PNG로 돌려준다.
// 격자 좌표는 원본 픽셀이다. 크기 측정은 사람이 이 격자를 읽어 기록한다.
async function crop(name,index,rects,zoom=6){await open(name);const f=await grabFrame(index);const out=[];
 for(const [x,y,w,h] of rects){const c=new OffscreenCanvas(w*zoom,h*zoom),k=c.getContext('2d');k.imageSmoothingEnabled=false;k.drawImage(canvas,x,y,w,h,0,0,w*zoom,h*zoom);
  for(let gx=Math.ceil(x/10)*10;gx<x+w;gx+=10){k.strokeStyle=gx%50===0?'rgba(255,0,255,.9)':'rgba(255,0,255,.35)';k.beginPath();k.moveTo((gx-x)*zoom+.5,0);k.lineTo((gx-x)*zoom+.5,h*zoom);k.stroke();}
  for(let gy=Math.ceil(y/10)*10;gy<y+h;gy+=10){k.strokeStyle=gy%50===0?'rgba(255,0,255,.9)':'rgba(255,0,255,.35)';k.beginPath();k.moveTo(0,(gy-y)*zoom+.5);k.lineTo(w*zoom,(gy-y)*zoom+.5);k.stroke();}
  k.fillStyle='#ff0';k.font='14px monospace';k.fillText(`x${x} y${y} ${w}x${h} z${zoom}`,4,16);
  const blob=await c.convertToBlob({type:'image/png'});const buf=new Uint8Array(await blob.arrayBuffer());let s='';for(let i=0;i<buf.length;i+=32768)s+=String.fromCharCode.apply(null,buf.subarray(i,i+32768));out.push({rect:[x,y,w,h],zoom,b64:btoa(s)});}
 return {...f,crops:out};}
// 공 후보 주변 고리(반지름 r1..r2)의 픽셀이 그 프레임 잔디 색 모델과 맞는 비율.
// 잔디 모델: 프레임 아래쪽 띠(y 62–82%, x 10–90%)의 채널별 중앙값과 MAD(사람·선이 섞여도 견디도록).
// 나무도 초록이라 '초록 여부'가 아니라 '이 프레임 경기장 바닥 색과 비슷한가'를 잰다. 판정이 아니라 표시용.
async function turfRing(name,items,k=3){await open(name);const out=[];const W=canvas.width,H=canvas.height;
 const med=a=>{const s=[...a].sort((x,y)=>x-y);return s[s.length>>1];};
 for(const it of items){const f=await grabFrame(it.index);
  const y0=Math.round(.62*H),bh=Math.round(.20*H),band=ctx.getImageData(0,y0,W,bh).data,ch=[[],[],[]];
  for(let y=0;y<bh;y+=4)for(let x=Math.round(.1*W);x<.9*W;x+=4){const i=4*(y*W+x);for(let c=0;c<3;c++)ch[c].push(band[i+c]);}
  const m=ch.map(med),mad=ch.map((a,c)=>Math.max(4,1.4826*med(a.map(v=>Math.abs(v-m[c])))));
  const fr=it.points.map(([cx,cy,size])=>{const r1=Math.max(4,size*.9),r2=Math.max(10,size*2.2);
   const x0=Math.max(0,Math.floor(cx-r2)),yy0=Math.max(0,Math.floor(cy-r2)),x1=Math.min(W,Math.ceil(cx+r2)),y1=Math.min(H,Math.ceil(cy+r2));
   if(x1<=x0||y1<=yy0)return null;const d=ctx.getImageData(x0,yy0,x1-x0,y1-yy0).data;let n=0,ok=0;
   for(let y=yy0;y<y1;y++)for(let x=x0;x<x1;x++){const r=Math.hypot(x+.5-cx,y+.5-cy);if(r<r1||r>r2)continue;const i=4*((y-yy0)*(x1-x0)+(x-x0));n++;
    if([0,1,2].every(c=>Math.abs(d[i+c]-m[c])<=k*mad[c]))ok++;}
   return n?+(ok/n).toFixed(3):null;});
  out.push({index:it.index,ptsTicks:f.ptsTicks,aligned:f.aligned,turfMedian:m,turfMad:mad.map(v=>+v.toFixed(1)),fractions:fr});}
 return out;}
// 프레임 시트: 셀마다 프레임 index의 crop 영역을 zoom배로 그리고 박스(원본 좌표)와 설명을 겹친다. 판정 없이 자료만 만든다.
async function sheet(name,cells,cols=6,zoom=1.5){await open(name);const cw=Math.round(cells[0].crop[2]*zoom),chh=Math.round(cells[0].crop[3]*zoom),cap=18;
 const rows=Math.ceil(cells.length/cols),c=new OffscreenCanvas(cols*cw,rows*(chh+cap)),k=c.getContext('2d');k.fillStyle='#000';k.fillRect(0,0,c.width,c.height);const meta=[];
 for(let n=0;n<cells.length;n++){const it=cells[n],f=await grabFrame(it.index),[x,y,w,h]=it.crop,ox=(n%cols)*cw,oy=Math.floor(n/cols)*(chh+cap);
  k.drawImage(canvas,x,y,w,h,ox,oy+cap,cw,chh);k.save();k.beginPath();k.rect(ox,oy+cap,cw,chh);k.clip();
  for(const b of it.boxes||[]){k.strokeStyle=b.color;k.lineWidth=2;k.setLineDash(b.dashed?[4,3]:[]);k.strokeRect(ox+(b.b[0]-x)*zoom,oy+cap+(b.b[1]-y)*zoom,(b.b[2]-b.b[0])*zoom,(b.b[3]-b.b[1])*zoom);
   k.fillStyle=b.color;k.font='12px monospace';k.fillText(b.label||'',ox+(b.b[0]-x)*zoom,oy+cap+(b.b[1]-y)*zoom-2);}
  k.restore();k.fillStyle='#fff';k.font='12px monospace';k.fillText(it.caption||`f${it.index}`,ox+3,oy+13);meta.push({index:it.index,ptsTicks:f.ptsTicks,aligned:f.aligned});}
 const blob=await c.convertToBlob({type:'image/png'}),buf=new Uint8Array(await blob.arrayBuffer());let s='';for(let i=0;i<buf.length;i+=32768)s+=String.fromCharCode.apply(null,buf.subarray(i,i+32768));
 return {meta,b64:btoa(s),width:c.width,height:c.height};}
// 박스 상체 영역(높이 20–50%, 폭 가운데 60%) 평균 RGB. 재연결 전후 같은 사람인지 검토하는 참고 자료(판정 아님).
async function boxColors(name,items){await open(name);const out=[];
 for(const it of items){const f=await grabFrame(it.index);const cols=it.boxes.map(b=>{const w=b[2]-b[0],h=b[3]-b[1];const x0=Math.max(0,Math.round(b[0]+.2*w)),x1=Math.min(canvas.width,Math.round(b[2]-.2*w)),y0=Math.max(0,Math.round(b[1]+.2*h)),y1=Math.min(canvas.height,Math.round(b[1]+.5*h));
  if(x1<=x0||y1<=y0)return null;const d=ctx.getImageData(x0,y0,x1-x0,y1-y0).data;let r=0,g=0,bb=0,n=0;for(let i=0;i<d.length;i+=4){r+=d[i];g+=d[i+1];bb+=d[i+2];n++;}return [+(r/n).toFixed(1),+(g/n).toFixed(1),+(bb/n).toFixed(1)];});
  out.push({index:it.index,ptsTicks:f.ptsTicks,aligned:f.aligned,colors:cols});}
 return out;}
// 연속 처리용: 현재 canvas 프레임과 직전 호출 프레임 사이 카메라 움직임(characterize와 같은 방식). 첫 호출은 null.
let motionPrev=null,histPrev=null;
function resetMotion(){motionPrev=null;histPrev=null;}
function motionStep(){const g=grayFrom(sctx,SMALL_W,SMALL_H,canvas),hist=histogram(g);let out=null;
 if(motionPrev){const m=globalMotion(motionPrev,g);out={tx_px:+(m.tx*8).toFixed(2),ty_px:+(m.ty*8).toFixed(2),scale:+m.s.toFixed(4),residual:+m.cost.toFixed(2),noMotionResidual:+m.identityCost.toFixed(2),histL1:+hist.reduce((s,v,k)=>s+Math.abs(v-histPrev[k]),0).toFixed(3)};}
 motionPrev=g;histPrev=hist;return out;}
// 팀 구분용 상체 색 특징(작업 qitem-20261117093547): 박스 가로 25–75%, 세로 18–48% 영역에서 잔디색 픽셀을 빼고
// 색상 12칸(30°) + 무채색 3칸(어두움/회색/흰색) 비율 15개, 비잔디 비율, 비잔디 평균 RGB. 저장 없이 숫자만 돌려준다.
function torsoFeat(b,rg=[.25,.75,.18,.48]){const w=b[2]-b[0],h=b[3]-b[1];const x0=Math.max(0,Math.round(b[0]+rg[0]*w)),x1=Math.min(canvas.width,Math.round(b[0]+rg[1]*w)),y0=Math.max(0,Math.round(b[1]+rg[2]*h)),y1=Math.min(canvas.height,Math.round(b[1]+rg[3]*h));
 if(x1<=x0||y1<=y0)return null;const d=ctx.getImageData(x0,y0,x1-x0,y1-y0).data;const hist=new Array(15).fill(0);let n=0,k=0,R=0,G=0,B=0;
 for(let i=0;i<d.length;i+=4){n++;const r=d[i]/255,g=d[i+1]/255,bl=d[i+2]/255,mx=Math.max(r,g,bl),mn=Math.min(r,g,bl),v=mx,s=mx?(mx-mn)/mx:0;let hu=0;
  if(mx>mn){hu=mx===r?60*(((g-bl)/(mx-mn))%6):mx===g?60*((bl-r)/(mx-mn)+2):60*((r-g)/(mx-mn)+4);if(hu<0)hu+=360;}
  if(hu>=60&&hu<=170&&s>.18&&v>.15)continue;k++;R+=d[i];G+=d[i+1];B+=d[i+2];
  if(s<.22||v<.2)hist[v<.3?12:v<.65?13:14]++;else hist[Math.min(11,Math.floor(hu/30))]++;}
 return {n,nonGrass:+(k/n).toFixed(3),rgb:k?[+(R/k).toFixed(1),+(G/k).toFixed(1),+(B/k).toFixed(1)]:null,hist:k?hist.map(x=>+(x/k).toFixed(4)):null};}
async function boxFeats(name,items,rg){await open(name);const out=[];
 for(const it of items){const f=await grabFrame(it.index);out.push({index:it.index,ptsTicks:f.ptsTicks,aligned:f.aligned,feats:it.boxes.map(b=>torsoFeat(b,rg||undefined))});}
 return out;}
self.probe={setFrame,open,grabFrame,characterize,burst,capabilities,crop,turfRing,sheet,boxColors,boxFeats,resetMotion,motionStep,getCanvas:()=>canvas};
})();true
