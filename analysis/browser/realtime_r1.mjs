// #56 실시간 R1 측정: 앱 링크 재생(#40) 탭이 자기 탭을 화면 공유로 받아(재생기 iframe만 잘라) 같은 탭에서 검출한다.
// 프레임은 메모리에서만 쓰고 바로 닫는다. 결과로는 시각·처리 시간·검출 상자 좌표만 남긴다(이미지 저장 없음).
// 검출은 오프라인과 같은 RF-DETR Base(ORT-web WebGPU)와 같은 후처리(detect_core)다. 입력 크기만 단계별로 바꾼다.
import * as core from './detect_core.mjs';

const ORT_DIR = '/analysis/models/onnxruntime-web-1.31.1/';
const MODEL_URL = '/analysis/models/rfdetr_base-7b18fa8/model.onnx';
const W = 1280, H = 720;
const PERSON_MIN = 0.5, BALL_MIN = 0.3;
const now = () => performance.now();
const r1 = v => Math.round(v * 10) / 10;
const sleep = ms => new Promise(r => setTimeout(r, ms));

let ort = null, session = null;
const frameCanvas = new OffscreenCanvas(W, H);
const frameCtx = frameCanvas.getContext('2d', {willReadFrequently: true});
// #60 앱 실시간 모드가 같은 캡처·검출을 쓴다: 프레임을 1280×720 판에 그리고, 상자 일부 화소를 읽는다
export const drawFrame = f => frameCtx.drawImage(f, 0, 0, W, H);
export function regionPixels(x0, y0, x1, y1) {
  x0 = Math.max(0, Math.round(x0)); y0 = Math.max(0, Math.round(y0)); x1 = Math.min(W, Math.round(x1)); y1 = Math.min(H, Math.round(y1));
  return x1 > x0 && y1 > y0 ? frameCtx.getImageData(x0, y0, x1 - x0, y1 - y0).data : null;
}
const inputs = new Map();

function inputCtx(size) {
  if (!inputs.has(size)) inputs.set(size, new OffscreenCanvas(size, size).getContext('2d', {willReadFrequently: true}));
  return inputs.get(size);
}

export async function load() {
  const t0 = now();
  ort = await import(ORT_DIR + 'ort.webgpu.bundle.min.mjs');
  ort.env.wasm.wasmPaths = ORT_DIR;
  session = await ort.InferenceSession.create(MODEL_URL, {executionProviders: ['webgpu']});
  return {createMs: r1(now() - t0), crossOriginIsolated: self.crossOriginIsolated};
}

async function inferRegion(region, size) {
  const ctx = inputCtx(size);
  ctx.drawImage(frameCanvas, region.x, region.y, region.w, region.h, 0, 0, size, size);
  const data = core.toTensorData(ctx.getImageData(0, 0, size, size).data, size, false);
  const out = await session.run({[session.inputNames[0]]: new ort.Tensor('float32', data, [1, 3, size, size])});
  const {boxes, logits} = core.pickOutputs(out);
  const L = out[logits], B = out[boxes];
  return core.decodeCandidates({logits: L.data, boxes: B.data, numQueries: L.dims[1], numClasses: L.dims[2], region});
}

// 오프라인과 같은 후처리: full은 클래스별 NMS, 타일은 잘린 상자 제거 + 전역 NMS
export async function detect(mode, size) {
  const regions = core.inputRegions(mode);
  let raw = [];
  for (const region of regions) raw = raw.concat(await inferRegion(region, size));
  const boxes = raw.map(c => ({...c, bbox_px: core.clipBox(c.bbox_px)})).filter(c => c.bbox_px);
  return core.TILED_MODES.has(mode) ? core.globalNms(core.dropTruncated(boxes, regions)) : core.nms(boxes);
}

export const persons = cands => cands.filter(c => c.raw_class === 'person' && c.score >= PERSON_MIN)
  .map(c => [...c.bbox_px.map(Math.round), Math.round(c.score * 100) / 100]);
// #58 2판: 사람 상자 상체(가로 25–75%, 세로 20–50%) 평균 RGB. 숫자 3개만 남긴다
function torsoColor(b) {
  const w = b[2] - b[0], h = b[3] - b[1];
  const x = Math.round(b[0] + 0.25 * w), y = Math.round(b[1] + 0.2 * h), cw = Math.max(1, Math.round(0.5 * w)), ch = Math.max(1, Math.round(0.3 * h));
  const d = frameCtx.getImageData(x, y, cw, ch).data;
  const sum = [0, 0, 0];
  for (let i = 0; i < d.length; i += 4) { sum[0] += d[i]; sum[1] += d[i + 1]; sum[2] += d[i + 2]; }
  const n = d.length / 4;
  return sum.map(v => Math.round(v / n));
}

export function ball(cands) {
  const b = cands.filter(c => c.raw_class === 'sports_ball' && c.score >= BALL_MIN && !core.ignoreRegionOf(c.bbox_px))
    .sort((a, b2) => b2.score - a.score)[0];
  return b ? [...core.center(b.bbox_px).map(Math.round), Math.round(b.score * 100) / 100] : null;
}

// #57 공 추적: 예측 위치 둘레 420 px 칸 1개만 본다. 1초 동안 못 받으면 4칸 전체 검색(docs/research/realtime-ball-57.md 0.1)
const ROI = 420, GATE_PX = 40, GATE_PX_S = 600, LOST_S = 1.0;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

const roiAt = (id, cx, cy) => ({id, x: clamp(cx - ROI / 2, 0, W - ROI), y: clamp(cy - ROI / 2, 0, H - ROI), w: ROI, h: ROI});
const SQ420 = core.inputRegions('sq420');

// version 1: 예측 칸 → 잃으면 4칸 전체. version 2(#57 2판, 문서 3.1): 못 찾으면 2칸으로 넓혀 보기 → 잃으면 sq420 3칸씩 돌아가며
async function ballStep(tr, t, version = 1) {
  const dt = tr.pos ? (t - tr.at) / 1000 : Infinity;
  let regions, pred = null, mode;
  if (dt <= LOST_S) {
    pred = [tr.pos[0] + tr.vel[0] * dt, tr.pos[1] + tr.vel[1] * dt];
    if (version === 2 && tr.miss > 0) {
      regions = [roiAt('w0', pred[0] - ROI / 2, pred[1]), roiAt('w1', pred[0] + ROI / 2, pred[1])];
      mode = 'wide';
    } else {
      regions = [roiAt('roi', pred[0], pred[1])];
      mode = 'roi';
    }
  } else if (version === 2) {
    const c = tr.cycle || 0;
    regions = SQ420.slice(3 * c, 3 * c + 3);
    tr.cycle = (c + 1) % 4;
    mode = 'search';
  } else {
    regions = core.inputRegions('tile2x2');
    mode = 'search';
  }
  let raw = [];
  for (const region of regions) raw = raw.concat(await inferRegion(region, core.MODEL_INPUT));
  const boxes = raw.map(c => ({...c, bbox_px: core.clipBox(c.bbox_px)})).filter(c => c.bbox_px);
  const cands = core.globalNms(core.dropTruncated(boxes, regions))
    .filter(c => c.raw_class === 'sports_ball' && c.score >= BALL_MIN && !core.ignoreRegionOf(c.bbox_px))
    .map(c => [...core.center(c.bbox_px), c.score]);
  let pick = null, rejected = 0;
  if (pred) {
    const gate = GATE_PX + GATE_PX_S * dt;
    const near = cands.map(c => [Math.hypot(c[0] - pred[0], c[1] - pred[1]), c]).sort((x, y) => x[0] - y[0]);
    rejected = near.filter(([d]) => d > gate).length;
    pick = near.length && near[0][0] <= gate ? near[0][1] : null;
  } else {
    pick = cands.sort((x, y) => y[2] - x[2])[0] || null;
  }
  if (pick) {
    const since = tr.pos ? (t - tr.at) / 1000 : 0;
    tr.vel = tr.pos && pred && since > 0 ? [(pick[0] - tr.pos[0]) / since, (pick[1] - tr.pos[1]) / since] : [0, 0];
    tr.pos = [pick[0], pick[1]];
    tr.at = t;
    tr.miss = 0;
  } else if (pred) {
    tr.miss = (tr.miss || 0) + 1;
  }
  return {mode, b: pick ? [Math.round(pick[0]), Math.round(pick[1]), Math.round(pick[2] * 100) / 100] : null, rejected};
}

// 캡처: 최신 프레임 하나만 들고 있다. 새 프레임이 오면 이전 것은 닫는다(검출이 못 쓴 프레임 = 건너뜀).
export function startReader(track) {
  const reader = new MediaStreamTrackProcessor({track}).readable.getReader();
  const st = {latest: null, arrivedAt: 0, count: 0, arrivals: [], sizes: {}, stopped: false};
  (async () => {
    for (;;) {
      const {value, done} = await reader.read();
      if (done || st.stopped) { value?.close(); break; }
      const t = now();
      st.count++;
      st.arrivals.push(t);
      const key = `${value.displayWidth}x${value.displayHeight}`;
      st.sizes[key] = (st.sizes[key] || 0) + 1;
      st.latest?.close();
      st.latest = value;
      st.arrivedAt = t;
    }
  })();
  st.take = () => { const f = st.latest, at = st.arrivedAt; st.latest = null; return f ? {f, at} : null; };
  st.stop = () => { st.stopped = true; st.latest?.close(); st.latest = null; reader.cancel().catch(() => {}); };
  return st;
}

function gapStats(times) {
  const gaps = times.slice(1).map((t, i) => t - times[i]).sort((a, b) => a - b);
  if (!gaps.length) return null;
  const med = gaps[gaps.length >> 1];
  return {n: gaps.length + 1, fps: r1(1000 * gaps.length / (times.at(-1) - times[0])), gapMedianMs: r1(med),
          gapP90Ms: r1(gaps[Math.floor(gaps.length * 0.9)]), gapMaxMs: r1(gaps.at(-1)), longGaps: gaps.filter(g => g > 2.5 * med).length};
}

// 재생이 멈추면(헤드리스 YouTube는 수십 초 뒤 오류로 멈춘 적이 있다, docs/tab-capture-spike.md 2절) 다시 재생을 시도하고 기록한다
function watchPlayback(video, log) {
  let last = video.currentTime, lastMove = now(), tries = 0;
  const id = setInterval(() => {
    const t = video.currentTime;
    if (Math.abs(t - last) > 0.05) { last = t; lastMove = now(); tries = 0; return; }
    if (now() - lastMove > 2000) {
      tries++;
      log.push({at: r1(now()), t: r1(t), action: tries < 3 ? 'play' : 'seek+1'});
      if (tries < 3) video.play().catch(() => {});
      else video.currentTime = t + 1;
      lastMove = now();
    }
  }, 500);
  return () => clearInterval(id);
}

async function phase(spec, reader, video) {
  const out = {name: spec.name, iters: [], error: null};
  // 입력 크기가 처음 쓰일 때의 준비 시간(셰이더 컴파일 등)은 단계 측정에서 뺀다
  const warm = reader.take();
  if (warm && (spec.person || spec.ball)) {
    frameCtx.drawImage(warm.f, 0, 0, W, H);
    const tw = now();
    if (spec.person) await detect('full', spec.person).catch(e => { out.error = String(e?.message || e).slice(0, 300); });
    if (spec.ball) await detect(spec.ball, core.MODEL_INPUT);
    out.warmupMs = r1(now() - tw);
  }
  warm?.f.close();
  if (out.error) return out;
  const arrivals0 = reader.arrivals.length, t0 = now(), tEnd = t0 + spec.seconds * 1000, vt0 = video.currentTime;
  let k = 0;
  const tracker = {pos: null, vel: [0, 0], at: 0};
  let lastBallAt = -Infinity;
  while (now() < tEnd) {
    if (!spec.person && !spec.ball && !spec.ballTrack) { await sleep(100); continue; }
    const startAt = now();
    const got = reader.take();
    if (!got) { await sleep(2); continue; }
    const playerT = video.currentTime;
    frameCtx.drawImage(got.f, 0, 0, W, H);
    got.f.close();
    const rec = {tc: r1(startAt - t0), age: r1(startAt - got.at), pt: Math.round(playerT * 100) / 100};
    try {
      const t1 = now();
      if (spec.person) { rec.p = persons(await detect('full', spec.person)); rec.pMs = r1(now() - t1); if (spec.color) rec.pc = rec.p.map(torsoColor); }
      const ballDue = spec.ballEveryMs ? startAt - lastBallAt >= spec.ballEveryMs : k % (spec.ballEvery || 1) === 0;
      if (spec.ball && ballDue) {
        lastBallAt = startAt;
        const t2 = now();
        rec.b = ball(await detect(spec.ball, core.MODEL_INPUT));
        rec.bMs = r1(now() - t2);
      }
      if (spec.ballTrack) {
        const t2 = now();
        const step = await ballStep(tracker, startAt, spec.ballTrack === 2 ? 2 : 1);
        rec.b = step.b; rec.bMode = step.mode; rec.bRej = step.rejected;
        rec.bMs = r1(now() - t2);
      }
    } catch (error) {
      out.error = String(error?.message || error).slice(0, 300);
      break;
    }
    rec.ms = r1(now() - startAt);
    out.iters.push(rec);
    k++;
    if (spec.targetFps) await sleep(Math.max(0, 1000 / spec.targetFps - (now() - startAt)));
  }
  const elapsed = now() - t0;
  out.seconds = r1(elapsed / 1000);
  out.videoAdvance = r1(video.currentTime - vt0);
  out.capture = gapStats(reader.arrivals.slice(arrivals0));
  out.detectFps = r1(out.iters.length / (elapsed / 1000));
  // GPU 사용률: 검출에 쓴 시간 합 ÷ 경과 시간(#57 B3)
  out.gpuBusy = Math.round(out.iters.reduce((a, i) => a + (i.pMs || 0) + (i.bMs || 0), 0) / elapsed * 1000) / 1000;
  if (spec.ballTrack) out.ballModes = out.iters.reduce((m, i) => (m[i.bMode] = (m[i.bMode] || 0) + 1, m), {});
  const ms = out.iters.map(i => i.ms).sort((a, b) => a - b);
  if (ms.length) out.msMedian = ms[ms.length >> 1], out.msP90 = ms[Math.floor(ms.length * 0.9)];
  return out;
}

// cfg = {phases: [{name, seconds, person?: 입력 크기, ball?: 'sq420'|'sq560'|'tile2x2', ballEvery? | ballEveryMs?, ballTrack?: true | 2, color?: true, targetFps?}]}
export async function run(cfg) {
  const report = {startedIso: new Date().toISOString(), cfg};
  const stream = self.__r1stream, yt = self.__yt, video = document.getElementById('video');
  const track = stream.getVideoTracks()[0];
  report.before = track.getSettings();
  const iframe = yt.holder.querySelector('iframe');
  try {
    await track.cropTo(await CropTarget.fromElement(iframe));
    report.crop = 'iframe';
  } catch (error) {
    report.crop = 'failed: ' + String(error?.message || error).slice(0, 200);
  }
  try { await track.applyConstraints({width: {ideal: W}, height: {ideal: H}, frameRate: 30}); } catch (error) { report.constraints = String(error).slice(0, 200); }
  await sleep(500);
  report.after = track.getSettings();
  report.iframeRect = (r => [r.x, r.y, r.width, r.height].map(Math.round))(iframe.getBoundingClientRect());
  report.load = await load();
  const reader = startReader(track);
  const stalls = [];
  const stopWatch = watchPlayback(video, stalls);
  report.phases = [];
  for (const spec of cfg.phases) {
    report.phases.push(await phase(spec, reader, video));
    if (track.stats) report.phases.at(-1).trackStats = JSON.parse(JSON.stringify(track.stats));
  }
  stopWatch();
  reader.stop();
  track.stop();
  report.stalls = stalls;
  report.sizes = reader.sizes;
  report.framesReceived = reader.count;
  report.finishedIso = new Date().toISOString();
  return report;
}
