// #46 탑뷰 영상(보정 점검 개발 도구, 개발 패널에서만): 영상을 경기장 바닥 기준으로 펴서(원근 보정) 작전판과 같은 모양으로 본다.
// WebGL 조각 셰이더가 판의 각 점 → (y_map 되돌림) → 지면 → 프레임별 호모그래피 → 영상 텍스처로 읽는다. 계산은 topview_core.mjs.
// 바닥만 바르게 펴지므로 서 있는 선수는 길게 늘어진다(발 위치는 맞음). 먼 곳은 커지지만 흐리다(새 정보 없음).
// 영상 기본 컨트롤(아래 64 px, 시간 표시 줄 포함)은 가리지 않는다. 링크 재생(#40)에서는 YouTube 정책상 쓰지 않는다. 외부 요청 없음.
import {frameMapping, boardScale, BOARD_W, BOARD_H, IW, IH} from './topview_core.mjs';
import {pitchLines} from './field_view.mjs';
import {frameIndexAt} from './auto_overlay.mjs';

const VS = `attribute vec2 p;varying vec2 uv;void main(){uv=p*0.5+0.5;gl_Position=vec4(p,0.,1.);}`;
const FS = `precision highp float;varying vec2 uv;uniform sampler2D tex;uniform mat3 H;uniform float L,K,bh,to,hw,sh,s0;
// gy: topview_core.groundY와 같은 식(GLSL이라 JS 함수를 못 씀)
float gy(float yb){float y=yb-sh,a=abs(y),s=y<0.?-1.:1.;if(hw<=0.||a<=bh)return y;if(a<=hw)return s*(bh+(a-bh)*(to-bh)/(hw-bh));return s*(to+(a-hw));}
void main(){float u=uv.x,v=1.-uv.y;float X=L-(u-.5)*${BOARD_W.toFixed(1)}/K,Y=gy((v-.5)*${BOARD_H.toFixed(1)}/K);
vec3 q=H*vec3(X,Y,1.);if(q.z*s0<=0.){gl_FragColor=vec4(.05,.1,.12,1.);return;}vec2 t=q.xy/q.z/vec2(${IW.toFixed(1)},${IH.toFixed(1)});
if(t.x<0.||t.x>1.||t.y<0.||t.y>1.){gl_FragColor=vec4(.05,.1,.12,1.);return;}gl_FragColor=texture2D(tex,t);}`;

export function createTopView({video, wrap, toggleEl, getQuarter, isYouTube = () => false, notice = () => {}, base = '/app/auto-v5/'}) {
  const layer = document.createElement('div'); layer.className = 'tv-layer'; layer.hidden = true;
  const box = document.createElement('div'); box.className = 'tv-box';
  const canvas = document.createElement('canvas'); canvas.className = 'tv-canvas'; canvas.setAttribute('role', 'img'); canvas.setAttribute('aria-label', '경기장 바닥 기준으로 편 영상(탑뷰)');
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'tv-lines');
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('aria-hidden', 'true');
  const status = document.createElement('p'); status.className = 'tv-status'; status.setAttribute('role', 'status');
  box.append(canvas, svg); layer.append(box, status); wrap.append(layer);
  const gl = canvas.getContext('webgl', {premultipliedAlpha: false, preserveDrawingBuffer: true});
  let prog = null, uni = {}, tex = null, on = false, linesFor = '', lastKey = '';
  const docs = new Map(), times = [], px1 = new Uint8Array(4);
  if (gl) {
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o; };
    try {
      prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(prog); gl.useProgram(prog);
      const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      for (const n of ['tex', 'H', 'L', 'K', 'bh', 'to', 'hw', 'sh', 's0']) uni[n] = gl.getUniformLocation(prog, n);
      tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
      for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE],
          [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    } catch (e) { console.warn('탑뷰 셰이더 실패', e); prog = null; }
  }
  const supported = !!prog;
  if (toggleEl) { toggleEl.checked = false; if (!supported) { toggleEl.disabled = true; toggleEl.closest('label')?.setAttribute('title', '이 브라우저는 WebGL을 쓸 수 없어 펴서 보기를 할 수 없습니다.'); } }

  function doc(q, f) {
    const s = Math.floor(f / 1500) * 1500, key = `${q}|${s}`;
    if (!docs.has(key)) {
      docs.set(key, null);
      fetch(base + `field-q${q}-${String(s).padStart(6, '0')}.json`).then(r => r.ok ? r.json() : false).then(d => {
        if (d) d.byI = new Map(d.frames.map(x => [x.i, x]));
        docs.set(key, d || false); draw(true);
      }).catch(() => docs.set(key, false));
    }
    return docs.get(key);
  }
  function fit() {   // 영상 칸(아래 컨트롤 띠 64 px 위) 안에 판 비율 105:68로
    const W = wrap.clientWidth, Hh = Math.max(40, wrap.clientHeight - 64), k = Math.min(W / BOARD_W, Hh / BOARD_H);
    const w = Math.round(BOARD_W * k), h = Math.round(BOARD_H * k);
    Object.assign(box.style, {width: w + 'px', height: h + 'px', left: Math.round((W - w) / 2) + 'px', top: Math.round((Hh - h) / 2) + 'px'});
    const dpr = Math.min(2, devicePixelRatio || 1);
    if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  }
  function lines(d) {
    const key = `${d.length}|${d.width}`; if (key === linesFor) return; linesFor = key;
    svg.replaceChildren(...pitchLines(d).map(pl => {
      const e = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
      e.setAttribute('points', pl.map(p => p.join(',')).join(' '));
      return e;
    }));
  }
  function say(t, cls = '') { if (status.textContent !== t) status.textContent = t; status.className = 'tv-status' + (cls ? ' ' + cls : ''); }
  function draw(force = false, mediaTime = null) {
    if (!on) return;
    const q = getQuarter(), f = frameIndexAt(mediaTime ?? video.currentTime ?? 0), d = doc(q, f);
    const key = `${q}|${f}|${wrap.clientWidth}x${wrap.clientHeight}`;
    if (!force && key === lastKey && !(mediaTime != null)) return;
    lastKey = key; fit();
    if (d === null) { say('경기장 보정 자료를 불러오는 중'); return; }
    const fr = d && d.byI.get(f), m = fr && frameMapping(fr, d);
    if (!d || !m) { gl.clearColor(.05, .1, .12, 1); gl.clear(gl.COLOR_BUFFER_BIT); say('이 시각은 경기장 보정이 없어 펼 수 없습니다', 'warn'); return; }
    lines(d.dims_assumed);
    const t0 = performance.now();
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    try { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, video); } catch { say('영상을 읽을 수 없어 펼 수 없습니다', 'warn'); return; }
    const ym = d.y_map || null, ref = fr.v[2];   // 아래 변 가운데 = 늘 지평선 안쪽
    const H = m.H, s0 = Math.sign(H[6] * ref[0] + H[7] * ref[1] + H[8]) || 1;   // 호모그래피 w 부호
    gl.uniformMatrix3fv(uni.H, false, new Float32Array([H[0], H[3], H[6], H[1], H[4], H[7], H[2], H[5], H[8]]));
    gl.uniform1f(uni.L, d.dims_assumed.length / 2); gl.uniform1f(uni.K, boardScale(d.dims_assumed));
    gl.uniform1f(uni.bh, ym ? ym.box_half : 0); gl.uniform1f(uni.to, ym ? ym.touch_obs : 0); gl.uniform1f(uni.hw, ym ? ym.touch_board : 0);
    gl.uniform1f(uni.sh, +d.y_shift || 0); gl.uniform1f(uni.s0, s0); gl.uniform1i(uni.tex, 0);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px1);   // 처리 시간(영상 올리기 + 그리기 끝)을 정직하게 재려고 1 px을 읽어 GPU를 기다린다(Chrome의 finish는 기다리지 않음)
    times.push(performance.now() - t0); if (times.length > 600) times.shift();
    say(m.sus ? '탑뷰 · 보정 불확실: 펴진 모양이 비뚤 수 있습니다' : '탑뷰 · 먼 곳은 흐리고 서 있는 선수는 길게 늘어져 보입니다(발 위치는 맞음)', m.sus ? 'warn' : '');
    window.__topviewLast = {q, f, n: m.n, resid: +m.resid.toFixed(2), sus: m.sus};
  }
  function tick(_, meta) { if (!on) return; draw(false, meta?.mediaTime); video.requestVideoFrameCallback(tick); }
  function set(v) {
    if (v && isYouTube()) { notice('링크 재생(YouTube)에서는 영상 펴서 보기를 쓸 수 없습니다(YouTube 정책: 재생기 화면을 바꾸지 않음). 로컬 파일로 돌아가면 쓸 수 있습니다.', true); v = false; }
    if (toggleEl) toggleEl.checked = v;
    on = !!v && supported; layer.hidden = !on; wrap.classList.toggle('tv-on', on);
    if (on) { lastKey = ''; draw(true); if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(tick); }
  }
  toggleEl?.addEventListener('change', () => set(toggleEl.checked));
  for (const ev of ['seeked', 'loadeddata', 'pause']) video.addEventListener(ev, () => draw(true));
  video.addEventListener('timeupdate', () => { if (video.paused) draw(); });
  new ResizeObserver(() => { if (on) draw(true); }).observe(wrap);
  const median = () => { const a = [...times].sort((x, y) => x - y); return a.length ? +a[a.length >> 1].toFixed(2) : null; };
  return {supported, set, get on() {
    return on;
  }, refresh: () => draw(true),
      stats: () => ({n: times.length, medianMs: median(), p90Ms: times.length ? +[...times].sort((x, y) => x - y)[Math.floor(times.length * 0.9)].toFixed(2) : null}),
       resetStats: () => {
    times.length = 0;
  }};
}
