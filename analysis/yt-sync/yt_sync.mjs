// 2번 방식 spike: YouTube IFrame 재생기 시각(getCurrentTime)으로 이미 만든 1Q 작전판을 구동하고,
// 현재 탭 녹화 프레임(MediaStreamTrackProcessor, 파일로 저장하지 않음)을 원본 프레임 서명과 대응시켜 동기 오차를 잰다.
// 공식 IFrame Player API만 쓴다. 스트림 추출·다운로드·광고 차단은 하지 않는다. 기능 구현이 아니다.
import * as ST from './stats.mjs';
import {PLAN, PLAN_SEEKS} from './plan.mjs';
import {filesFor, findSegment, objectsFor} from '/app/auto_overlay.mjs';

const ORIG = '롤롤F.C VS 원스F.C 1Q (26.11.1).mp4';
const SW = 64, SH = 36, WIN = 75;   // 서명 크기, 원본 대응 탐색 창(±3초)
const sleep = ms => new Promise(r => setTimeout(r, ms));
const now = () => performance.now();
const S = self.__ys = {samples: [], events: [], caps: [], phase: 'idle', offset: 0, origSig: new Map(), docs: [], loading: new Set()};
const ev = (type, data) => { const e = {t: +now().toFixed(1), type, data}; S.events.push(e); S.onEvent?.(e); return e; };

// ---------- 재생기 ----------
function loadApi() {
  if (self.YT?.Player) return Promise.resolve();
  return new Promise((ok, fail) => {
    self.onYouTubeIframeAPIReady = ok;
    const s = document.createElement('script'); s.src = 'https://www.youtube.com/iframe_api'; s.onerror = () => fail(Error('iframe_api 로드 실패'));
    document.head.append(s); setTimeout(() => fail(Error('iframe_api 시간 초과')), 20000);
  });
}

S.init = async ({videoId = 'laD1_TPChw8', start = 30, controls = 0, mute = 1} = {}) => {
  await loadApi();
  return await new Promise(ok => {
    const done = r => { ok({...r, iframeSrc: S.player?.getIframe?.()?.src?.replace(/origin=[^&]+/, 'origin=…')}); };
    const tm = setTimeout(() => done({ready: false, timeout: true}), 25000);
    S.player = new YT.Player('player', {
      videoId, width: 960, height: 540,
      playerVars: {controls, start, mute, playsinline: 1, rel: 0, iv_load_policy: 3, disablekb: 1, fs: 0, enablejsapi: 1, origin: location.origin},
      events: {
        onReady: () => { clearTimeout(tm); ev('ready', null); done({ready: true, rates: S.player.getAvailablePlaybackRates(), duration: S.player.getDuration(), url: S.player.getVideoUrl()}); },
        onStateChange: e => ev('state', e.data),
        onPlaybackQualityChange: e => ev('quality', e.data),
        onPlaybackRateChange: e => ev('rate', e.data),
        onError: e => { ev('error', e.data); clearTimeout(tm); done({ready: false, error: e.data}); },
        onAutoplayBlocked: () => ev('autoplayBlocked', null),
      },
    });
  });
};

// rAF 표본: 재생기 시각을 매 화면 갱신마다 읽고 작전판을 그린다.
function tick() {
  const p = S.player;
  if (p?.getCurrentTime) {
    const s = {t: +now().toFixed(1), ct: p.getCurrentTime(), st: p.getPlayerState(), rate: p.getPlaybackRate(), phase: S.phase};
    if (S.recording) S.samples.push(s);
    S.last = s; drawBoard(s);
  }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

// ---------- 작전판(이미 만든 1Q 결과, 읽기만) ----------
async function ensureDocs(frame) {
  S.index ||= await (await fetch('/app/auto/index.json')).json();
  for (const f of filesFor(S.index, 1, frame)) {
    if (S.docs.some(d => d.__file === f) || S.loading.has(f)) continue;
    S.loading.add(f);
    fetch('/app/auto/' + f).then(r => r.json()).then(d => { d.__file = f; S.docs.push(d); if (S.docs.length > 4) S.docs.shift(); }).finally(() => S.loading.delete(f));
  }
}
function drawBoard(s) {
  const c = document.getElementById('board'); if (!c) return;
  const x = c.getContext('2d'), W = c.width, H = c.height, frame = Math.floor((s.ct + S.offset) * ST.FPS + 1e-6);
  ensureDocs(frame).catch(() => {});
  x.fillStyle = '#1d5a2c'; x.fillRect(0, 0, W, H);
  const hit = findSegment(S.docs, 1, frame);
  if (hit) {
    const f = hit.seg.frames[frame - (hit.seg.frames[0]?.i ?? hit.seg.start_frame)];
    if (f?.v) { x.strokeStyle = 'rgba(255,255,255,.35)'; x.strokeRect(f.v[0] * W, f.v[1] * H, (f.v[2] - f.v[0]) * W, (f.v[3] - f.v[1]) * H); }
    for (const o of objectsFor(hit.seg, frame)) {
      const px = (o.sx ?? o.x) * W, py = (o.sy ?? o.y) * H;
      x.fillStyle = o.k === 'b' ? '#ffd400' : '#fff'; x.beginPath(); x.arc(px, py, o.k === 'b' ? 3 : 4, 0, 7); x.fill();
    }
  }
  const info = document.getElementById('live');
  if (info) info.textContent = `재생기 ${s.ct.toFixed(3)}s · 상태 ${s.st} · ${s.rate}배 · 작전판 프레임 ${frame}${hit ? '' : ' (결과 없음/로드 중)'} · 오프셋 ${S.offset.toFixed(3)}s`;
}

// ---------- 현재 탭 녹화 → 프레임 서명(파일 저장 없음) ----------
const sctx = new OffscreenCanvas(SW, SH).getContext('2d', {willReadFrequently: true});
// 재생기가 재생·재개 직후 약 4초간 영상 위에 겹치는 제목(위)·공유·'동영상 더보기'·자막(아래)을 피하려고
// 영상 높이의 12–80% 띠만 쓰고, 가운데 일시정지 아이콘 칸은 비교에서 뺀다(원본도 같은 띠).
const BAND = [.12, .80];
const MASK = (() => { const m = new Uint8Array(SW * SH).fill(1); for (let y = 15; y < 25; y++) for (let x = 28; x < 37; x++) m[y * SW + x] = 0; return m; })();
function sigOf(src, sx, sy, sw, sh) {
  if (!sw) { sx = 0; sy = 0; sw = src.width; sh = src.height; }
  sctx.drawImage(src, sx, sy + sh * BAND[0], sw, sh * (BAND[1] - BAND[0]), 0, 0, SW, SH);
  const d = sctx.getImageData(0, 0, SW, SH).data, g = new Float32Array(SW * SH);
  for (let i = 0; i < SW * SH; i++) g[i] = .299 * d[4 * i] + .587 * d[4 * i + 1] + .114 * d[4 * i + 2];
  // 행마다 평균 0·표준편차 1로 맞춘다: 겹친 UI의 위아래 어둡게 하기(그라데이션)·화질 변화에 덜 흔들리게.
  for (let y = 0; y < SH; y++) {
    let s = 0, s2 = 0, n = 0;
    for (let x = 0; x < SW; x++) { const k = y * SW + x; if (MASK[k]) { s += g[k]; s2 += g[k] * g[k]; n++; } }
    const m = s / n, sd = Math.sqrt(Math.max(s2 / n - m * m, 1e-6));
    for (let x = 0; x < SW; x++) { const k = y * SW + x; g[k] = (g[k] - m) / sd; }
  }
  return g;
}
const mad = (a, b) => { let s = 0, n = 0; for (let i = 0; i < a.length; i++) if (MASK[i]) { s += Math.abs(a[i] - b[i]); n++; } return s / n; };

S.capStart = async ({fps = 60} = {}) => {
  const stream = await navigator.mediaDevices.getDisplayMedia({video: {frameRate: fps, width: 1280, height: 720}, audio: false, preferCurrentTab: true, selfBrowserSurface: 'include'});
  const track = stream.getVideoTracks()[0]; S.stream = stream; S.capSettings = track.getSettings();
  const reader = new MediaStreamTrackProcessor({track}).readable.getReader();
  S.recording = true; S.capT0 = now(); ev('capture', S.capSettings);
  (async () => {
    while (S.recording) {
      const {value: fr, done} = await reader.read(); if (done) break;
      const t = now(), p = S.player;
      const r = {t: +t.toFixed(1), ts: fr.timestamp, phase: S.phase, ct: p.getCurrentTime(), st: p.getPlayerState(), rate: p.getPlaybackRate()};
      const rect = document.getElementById('player').getBoundingClientRect(), k = fr.displayWidth / innerWidth;
      r.g = sigOf(fr, rect.x * k, rect.y * k, rect.width * k, rect.height * k); r.fw = fr.displayWidth; r.fh = fr.displayHeight;
      fr.close(); S.caps.push(r);
    }
  })();
  return S.capSettings;
};
S.capStop = () => { S.recording = false; S.stream?.getTracks().forEach(t => t.stop()); ev('captureStop', S.caps.length); return S.caps.length; };

// 녹화 프레임마다 재생기 시각 ±3초 안의 원본 프레임 중 가장 가까운 서명을 찾는다. 원본은 읽기만(frame_probe).
S.match = async ({guess = 0} = {}) => {
  const t0 = now(); await probe.open(ORIG);
  const need = new Set();
  for (const r of S.caps) { const c = Math.floor((r.ct + guess) * ST.FPS); for (let i = c - WIN; i <= c + WIN; i++) if (i >= 0 && !(i >= 7500 && i < 7750) && !(i >= 15000 && i < 15250)) need.add(i); }
  for (const i of [...need].sort((a, b) => a - b)) if (!S.origSig.has(i)) { await probe.grabFrame(i); S.origSig.set(i, sigOf(probe.getCanvas())); }
  for (const r of S.caps) {
    // 원본 25fps·YouTube 50fps라 바로 옆 프레임끼리는 비슷하다 → 2위는 최선 ±1 밖에서 찾는다(모호성 판단용).
    const c = Math.floor((r.ct + guess) * ST.FPS), costs = new Map(); let best = null;
    for (let i = c - WIN; i <= c + WIN; i++) {
      const o = S.origSig.get(i); if (!o) continue;
      const v = mad(r.g, o); costs.set(i, v); if (!best || v < best.c) best = {i, c: v};
    }
    let second = Infinity; for (const [i, v] of costs) if (Math.abs(i - best.i) >= 2) second = Math.min(second, v);
    const rd = v => v == null ? null : Math.round(v * 1e4) / 1e4;
    r.i = best?.i ?? null; r.cost = rd(best?.c); r.cost2 = Number.isFinite(second) ? rd(second) : null;
    r.cm = rd(costs.get(best?.i - 1)); r.cp = rd(costs.get(best?.i + 1));
  }
  return {origFrames: S.origSig.size, ms: Math.round(now() - t0)};
};

S.summary = (opts = {}) => {
  const rows = S.caps.map(({g, ...r}) => r);
  const corr = opts.noCorrect ? {applied: false} : ST.captureCorrect(rows);
  const sum = {...ST.summarize(rows, opts), captureCorrection: corr};
  if (sum.offset != null) S.offset = sum.offset;
  const byPhase = {};
  for (const ph of new Set(S.samples.map(s => s.phase))) byPhase[ph] = ST.updateStats(S.samples.filter(s => s.phase === ph));
  return {...sum, settle: ST.settle(rows, S.events, sum.offset ?? 0, PLAN_SEEKS), update: ST.updateStats(S.samples), updateByPhase: byPhase, buffering: ST.bufferingMs(S.events), capture: S.capSettings,
          capFrames: S.caps.length, capFps: S.caps.length > 1 ? Math.round(S.caps.length / ((S.caps.at(-1).t - S.caps[0].t) / 1000) * 10) / 10 : null};
};
S.dump = () => { const raw = S.summary({noCorrect: true}), summary = S.summary(); return {ua: navigator.userAgent, events: S.events, samples: S.samples, caps: S.caps.map(({g, ...r}) => r), summary, raw}; };

// ---------- 시험 순서(plan.mjs) ----------
S.PLAN = PLAN;
S.run = async (plan = PLAN) => {
  const p = S.player;
  for (const s of plan) {
    if (s.phase) { S.phase = s.phase; ev('phase', s.phase); }
    if (s.seek != null) p.seekTo(s.seek, true);
    if (s.play) p.playVideo();
    if (s.pause) p.pauseVideo();
    if (s.rate) p.setPlaybackRate(s.rate);
    if (s.wait) await sleep(s.wait);
  }
  S.phase = 'end'; return {events: S.events.length, samples: S.samples.length};
};
S.state = () => ({last: S.last, events: S.events.slice(-30), caps: S.caps.length, inner: [innerWidth, innerHeight], playerRect: JSON.parse(JSON.stringify(document.getElementById('player').getBoundingClientRect()))});
