// RF-DETR 최소 검출 실험 페이지 모듈. analysis/browser/frame_probe.js(self.probe)가 먼저 주입돼 있어야 한다.
// 승인된 로컬 파일만 쓴다: /analysis/models/onnxruntime-web-1.31.1/, /analysis/models/rfdetr_base-7b18fa8/
import * as core from './detect_core.mjs';

const ORT_DIR = '/analysis/models/onnxruntime-web-1.31.1/';
const MODEL_URL = '/analysis/models/rfdetr_base-7b18fa8/model.onnx';
let ort = null, session = null;
const S = core.MODEL_INPUT;
const inCanvas = new OffscreenCanvas(S, S);
const ictx = inCanvas.getContext('2d', {willReadFrequently: true});
const now = () => performance.now();
const r2 = v => Math.round(v * 100) / 100;

export async function load(provider = 'webgpu', wasmFiles = 'default') {
  const t0 = now();
  ort = await import(ORT_DIR + 'ort.webgpu.bundle.min.mjs');
  // 'jsep': 승인받은 jsep 파일을 명시 지정(1.31.1 번들의 기본값은 asyncify 파일이며 승인 목록에 없다).
  ort.env.wasm.wasmPaths = wasmFiles === 'jsep'
    ? {mjs: ORT_DIR + 'ort-wasm-simd-threaded.jsep.mjs', wasm: ORT_DIR + 'ort-wasm-simd-threaded.jsep.wasm'}
    : ORT_DIR;
  if (self.crossOriginIsolated) ort.env.wasm.numThreads = Math.min(8, navigator.hardwareConcurrency || 4);
  const t1 = now();
  try {
    session = await ort.InferenceSession.create(MODEL_URL, {executionProviders: [provider]});
  } catch (error) {
    return {ok: false, provider, wasmFiles, error: String(error && error.stack || error), importMs: r2(t1 - t0)};
  }
  const t2 = now();
  const plain = x => { try { return JSON.parse(JSON.stringify(x)); } catch { return String(x); } };
  return {ok: true, provider, wasmFiles, ortVersion: ort.env.versions, inputNames: session.inputNames, outputNames: session.outputNames,
          inputMetadata: plain(session.inputMetadata ?? null), outputMetadata: plain(session.outputMetadata ?? null),
          importMs: r2(t1 - t0), createMs: r2(t2 - t1), crossOriginIsolated: self.crossOriginIsolated, numThreads: ort.env.wasm.numThreads};
}

let MIN_SCORE = 0.05, KEEP_RAW = false;
async function infer(src, region, normalize, source) {
  const t0 = now();
  ictx.imageSmoothingEnabled = true;
  ictx.drawImage(src, region.x, region.y, region.w, region.h, 0, 0, S, S);
  const data = core.toTensorData(ictx.getImageData(0, 0, S, S).data, S, normalize);
  const tensor = new ort.Tensor('float32', data, [1, 3, S, S]);
  const t1 = now();
  const out = await session.run({[session.inputNames[0]]: tensor});
  const t2 = now();
  const {boxes, logits} = core.pickOutputs(out);
  const L = out[logits], B = out[boxes];
  const cands = core.decodeCandidates({logits: L.data, boxes: B.data, numQueries: L.dims[1], numClasses: L.dims[2], region, source, minScore: MIN_SCORE});
  const t3 = now();
  return {cands, dims: {logits: [logits, L.dims], boxes: [boxes, B.dims]}, t: {pre: t1 - t0, infer: t2 - t1, post: t3 - t2}};
}

function finish(raw) {
  const out = [];
  for (const c of raw) {
    const b = core.clipBox(c.bbox_px);
    if (!b) continue;
    out.push({...c, bbox_px: b.map(v => +v.toFixed(2)), in_ignore_region: core.ignoreRegionOf(b)});
  }
  return out;
}

// 한 프레임(canvas 1280x720)을 입력 방식별로 처리한다. (탭 녹화 spike 모듈이 같은 처리를 쓰도록 export, 동작 변경 없음)
export async function processFrame(canvas, modes, normalize, prevBall) {
  const result = {};
  for (const mode of modes) {
    const t = {pre: 0, infer: 0, post: 0};
    let raw = [], dims = null;
    for (const region of core.inputRegions(mode)) {
      const r = await infer(canvas, region, normalize, mode);
      raw = raw.concat(r.cands); dims = r.dims;
      for (const k in t) t[k] += r.t[k];
    }
    const t0 = now();
    const all = finish(raw);
    // full·tile2x2는 실험 1과 같은 처리(클래스별 NMS 0.5). 겹침 타일은 절단 제거 + 전역 NMS.
    const tiled = mode === 'sq560' || mode === 'sq420';
    const kept = tiled ? core.dropTruncated(all, core.inputRegions(mode)) : all;
    const merged = tiled ? core.globalNms(kept) : core.nms(all, 0.5);
    const ball = core.selectBall(merged, prevBall[mode]);
    prevBall[mode] = ball ? core.center(ball.bbox_px) : prevBall[mode];
    t.post += now() - t0;
    result[mode] = {raw_count: raw.length, after_truncation: kept.length, candidates: merged,
                    ...(KEEP_RAW ? {raw_balls: all.filter(c => c.raw_class === 'sports_ball'), kept_balls: kept.filter(c => c.raw_class === 'sports_ball')} : {}), ball_selected: ball ? merged.indexOf(ball) : null,
                    dims, t: Object.fromEntries(Object.entries(t).map(([k, v]) => [k, r2(v)]))};
  }
  return result;
}

function overlay(canvas, frameResult, mode) {
  const c = new OffscreenCanvas(canvas.width, canvas.height), x = c.getContext('2d');
  x.drawImage(canvas, 0, 0);
  const r = frameResult[mode];
  r.candidates.forEach((cand, i) => {
    const b = cand.bbox_px;
    if (cand.raw_class === 'person' && cand.score < 0.5) return;
    if (cand.raw_class === 'sports_ball' && cand.score < 0.3 && i !== r.ball_selected) return;
    x.lineWidth = 2;
    x.strokeStyle = i === r.ball_selected ? '#ff00ff' : cand.raw_class === 'person' ? '#00ff66' : '#ffee00';
    x.strokeRect(b[0], b[1], b[2] - b[0], b[3] - b[1]);
    x.fillStyle = x.strokeStyle; x.font = '12px monospace';
    x.fillText(`${cand.raw_class === 'person' ? 'P' : 'B'}${cand.score.toFixed(2)}`, b[0], b[1] - 2);
  });
  return c;
}

async function jpeg(c) {
  const blob = await c.convertToBlob({type: 'image/jpeg', quality: 0.9});
  const buf = new Uint8Array(await blob.arrayBuffer()); let s = '';
  for (let i = 0; i < buf.length; i += 32768) s += String.fromCharCode.apply(null, buf.subarray(i, i + 32768));
  return btoa(s);
}

// 같은 프레임을 정규화 없음/있음으로 넣어 비교한다(그래프 내 정규화 여부 판단 근거).
async function normalizationCheck(canvas) {
  const out = {};
  for (const normalize of [false, true]) {
    const r = await infer(canvas, core.inputRegions('full')[0], normalize, 'full');
    const persons = r.cands.filter(c => c.raw_class === 'person').map(c => c.score).sort((a, b) => b - a);
    out[normalize ? 'imagenet_normalized' : 'rescale_only'] = {persons_ge_0_5: persons.filter(s => s >= .5).length,
      persons_ge_0_3: persons.filter(s => s >= .3).length, top5: persons.slice(0, 5), balls_ge_0_3: r.cands.filter(c => c.raw_class === 'sports_ball' && c.score >= .3).length};
  }
  return out;
}

export async function experiment(cfg) {
  const report = {cfg: {...cfg, reviewer: cfg.reviewer?.length}, startedIso: new Date().toISOString()};
  MIN_SCORE = cfg.minScore ?? 0.05; KEEP_RAW = !!cfg.keepRaw;
  report.load = await load(cfg.provider || 'webgpu', cfg.wasmFiles || 'default');
  if (!report.load.ok) return report;
  const modes = cfg.modes || ['full', 'tile2x2'];
  // 영상 프레임
  report.video = await probe.open(cfg.video, cfg.frame || null);
  const canvas = probe.getCanvas();
  const first = await probe.grabFrame(cfg.startIndex);
  const w0 = now(); await infer(canvas, core.inputRegions('full')[0], false, 'warmup'); report.warmupFirstRunMs = r2(now() - w0);
  const w1 = now(); await infer(canvas, core.inputRegions('full')[0], false, 'warmup'); report.secondRunMs = r2(now() - w1);
  report.normalization = await normalizationCheck(canvas);
  const normalize = cfg.normalize === true;
  report.normalizeUsed = normalize;
  report.firstFrame = first;
  const frames = [], overlays = [], prev = {};
  const step = cfg.step || 1;
  // 연속 움직임: 직전 프레임(seedIndex)으로 움직임 기준을 먼저 잡는다(출력하지 않음). 청크 경계에서 좌표 기준이 끊기지 않게.
  if (cfg.withMotion) {
    probe.resetMotion();
    if (cfg.seedIndex != null) { const sd = await probe.grabFrame(cfg.seedIndex); probe.motionStep(); report.seed = sd; }
  }
  for (let i = cfg.startIndex; i < cfg.endIndex; i += step) {
    // 이미 같은 프레임에 있으면 다시 seek해도 새 프레임 콜백이 오지 않는다 → 직전 검증 결과를 재사용.
    const t0 = now(); const f = (i === cfg.startIndex && first.aligned && cfg.seedIndex == null) ? {...first, reused: true} : await probe.grabFrame(i); const decode = now() - t0;
    const tm = now(); const motion = cfg.withMotion ? probe.motionStep() : undefined; const motionMs = now() - tm;
    const res = await processFrame(canvas, modes, normalize, prev);
    frames.push({index: i, ptsTicks: f.ptsTicks, aligned: f.aligned, decodeMs: r2(decode), ...(cfg.withMotion ? {motion, motionMs: r2(motionMs)} : {}), modes: res});
    if ((i - cfg.startIndex) % cfg.overlayEvery === 0) for (const m of modes) overlays.push({kind: 'video', index: i, mode: m, b64: await jpeg(overlay(canvas, res, m))});
  }
  report.frames = frames;
  // reviewer tuning 프레임(PNG, 해시 확인)
  const rframes = [];
  if (cfg.reviewer && cfg.reviewer.length) {
    const rc = new OffscreenCanvas(1280, 720), rx = rc.getContext('2d');
    for (const item of cfg.reviewer) {
      const t0 = now();
      const bytes = await (await fetch(item.url)).arrayBuffer();
      const hash = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(b => b.toString(16).padStart(2, '0')).join('');
      const bmp = await createImageBitmap(new Blob([bytes], {type: 'image/png'}));
      rx.drawImage(bmp, 0, 0);
      const decode = now() - t0;
      const res = await processFrame(rc, modes, normalize, {});
      rframes.push({...item, sha256_ok: hash === item.sha256, width: bmp.width, height: bmp.height, decodeMs: r2(decode), modes: res});
      if (item.overlay) for (const m of modes) overlays.push({kind: 'reviewer', image: item.url, mode: m, b64: await jpeg(overlay(rc, res, m))});
    }
  }
  report.reviewerFrames = rframes;
  report.overlays = overlays;
  report.ballRule = core.BALL_RULE;
  report.gridStats = Object.fromEntries(modes.map(m => [m, core.gridStats(core.inputRegions(m))]));
  report.ignoreRegions = core.IGNORE_REGIONS;
  report.finishedIso = new Date().toISOString();
  return report;
}

// #22 E: 공 재탐색. 지정한 프레임의 지정 영역(예측 위치 주변 정사각)만 모델 입력 크기로 늘려 검출한다.
// cfg = {video, provider, wasmFiles, minScore, items: [{index, rois: [{id, x, y, w, h}]}]}. 영역은 화면 안으로 옮겨 맞춘다(크기 유지).
export async function roiRun(cfg) {
  const report = {cfg: {...cfg, items: cfg.items.length}, startedIso: new Date().toISOString()};
  MIN_SCORE = cfg.minScore ?? 0.05; KEEP_RAW = false;
  report.load = await load(cfg.provider || 'webgpu', cfg.wasmFiles || 'default');
  if (!report.load.ok) return report;
  await probe.open(cfg.video);
  const canvas = probe.getCanvas();
  const frames = [];
  for (const it of cfg.items) {
    const t0 = now(); const f = await probe.grabFrame(it.index); const decode = now() - t0;
    let raw = []; const regions = [];
    for (const r of it.rois) {
      const w = Math.min(1280, Math.round(r.w)), h = Math.min(720, Math.round(r.h));
      const region = {id: r.id || 'roi', x: Math.max(0, Math.min(1280 - w, Math.round(r.x))), y: Math.max(0, Math.min(720 - h, Math.round(r.y))), w, h};
      regions.push(region);
      const res = await infer(canvas, region, false, 'roi');
      raw = raw.concat(res.cands);
    }
    const all = finish(raw);
    const kept = core.dropTruncated(all, regions);
    const merged = core.globalNms(kept);
    frames.push({index: it.index, ptsTicks: f.ptsTicks, aligned: f.aligned, decodeMs: r2(decode), regions, candidates: merged.filter(c => (cfg.classes || ['sports_ball']).includes(c.raw_class))});   // #45: cfg.classes(기본 공만)
  }
  report.frames = frames;
  report.finishedIso = new Date().toISOString();
  return report;
}
