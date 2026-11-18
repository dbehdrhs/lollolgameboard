// 탭 녹화 spike: 녹화 파일(페이지로 밀어 넣은 self.__tcin base64 조각)을 한 프레임씩 재생·정지하며
// 승인된 RF-DETR Base(ORT-web WebGPU) 기존 처리(processFrame)로 검출한다. 기능 구현이 아니다.
// 원본 대응(로컬 녹화만): 원본 프레임 [a,b)의 64x36 회색 서명을 만들고, 녹화 프레임마다 가장 가까운 원본 프레임을 찾는다.
import * as D from './detect_run.mjs';
const W = 1280, H = 720, SW = 64, SH = 36;
const now = () => performance.now(), r2 = v => Math.round(v * 100) / 100;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sctx = new OffscreenCanvas(SW, SH).getContext('2d', {willReadFrequently: true});
function sig(src) {
  sctx.drawImage(src, 0, 0, SW, SH);
  const d = sctx.getImageData(0, 0, SW, SH).data, g = new Float32Array(SW * SH);
  for (let i = 0; i < SW * SH; i++) g[i] = .299 * d[4 * i] + .587 * d[4 * i + 1] + .114 * d[4 * i + 2];
  return g;
}
// 아래 촬영시각 띠(원본 하단 약 16%)는 원본과 녹화에 똑같이 있으므로 그대로 두되, 비교 지표는 평균 절대차.
const mad = (a, b) => { let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s / a.length; };

export async function analyze(cfg) {
  const report = {cfg, startedIso: new Date().toISOString()};
  report.load = await D.load('webgpu', 'default');
  if (!report.load.ok) return report;
  const bytes = self.__tcin.map(b => Uint8Array.from(atob(b), c => c.charCodeAt(0)));
  const blob = new Blob(bytes, {type: cfg.mime});
  report.bytes = blob.size;
  const v = document.createElement('video'); v.muted = true; v.playsInline = true;
  v.src = URL.createObjectURL(blob); document.body.append(v);
  await new Promise((ok, fail) => { v.onloadeddata = ok; v.onerror = () => fail(Error('decode error ' + v.error?.code + ' ' + v.error?.message)); });
  report.video = {w: v.videoWidth, h: v.videoHeight, durationReported: String(v.duration), seekable: v.seekable.length ? [v.seekable.start(0), v.seekable.end(v.seekable.length - 1)] : []};
  const canvas = new OffscreenCanvas(W, H), cx = canvas.getContext('2d', {willReadFrequently: true});
  // 원본 서명
  const orig = [];
  if (cfg.orig) {
    const t0 = now();
    await probe.open(cfg.orig);
    for (let i = cfg.origRange[0]; i < cfg.origRange[1]; i++) { const f = await probe.grabFrame(i); orig.push({i, aligned: f.aligned, g: sig(probe.getCanvas())}); }
    report.origSigMs = r2(now() - t0); report.origSigFrames = orig.length;
  }
  const frames = [], prev = {};
  const t0 = now(); let lastMt = -1, stuck = 0;
  while (!v.ended && frames.length < (cfg.maxFrames || 2000)) {
    const meta = await Promise.race([new Promise(r => v.requestVideoFrameCallback((n, m) => { v.pause(); r(m); })), sleep(3000).then(() => null)]);
    if (!meta) { if (v.ended) break; stuck++; if (stuck > 3) break; await v.play().catch(() => {}); continue; }
    if (meta.mediaTime === lastMt) { await v.play(); continue; }
    lastMt = meta.mediaTime;
    cx.drawImage(v, 0, 0, W, H);
    const row = {k: frames.length, mt: r2(meta.mediaTime * 1000) / 1000, pf: meta.presentedFrames};
    if (orig.length) {
      const g = sig(canvas); let best = null, second = Infinity;
      for (const o of orig) { const c = mad(g, o.g); if (!best || c < best.c) { if (best) second = Math.min(second, best.c); best = {i: o.i, c}; } else second = Math.min(second, c); }
      row.match = best.i; row.cost = r2(best.c); row.cost2 = r2(second);
    }
    const td = now();
    row.modes = await D.processFrame(canvas, cfg.modes || ['full', 'sq420'], false, prev);
    row.detMs = r2(now() - td);
    for (const m of Object.values(row.modes)) delete m.dims;
    frames.push(row);
    if (cfg.shotAt && cfg.shotAt.includes(frames.length - 1)) {
      const b = await canvas.convertToBlob({type: 'image/jpeg', quality: .9}); const u = new Uint8Array(await b.arrayBuffer()); let s = '';
      for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768));
      (report.shots ||= []).push({k: frames.length - 1, b64: btoa(s)});
    }
    if (!v.ended) await v.play();
  }
  report.loopMs = r2(now() - t0); report.frames = frames; report.ended = v.ended;
  report.finishedIso = new Date().toISOString();
  return report;
}
