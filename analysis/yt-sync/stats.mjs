// 2번 방식 spike 통계(순수 함수, node 테스트 가능). 기능 구현이 아니다.
// d = (대응 원본 프레임 가운데 시각) − (그 순간 재생기 getCurrentTime) : 프레임마다의 '오프셋 관측값'(초).
// 작전판은 frame = floor((ct + offset) * 25)로 그린다. 오차 = 그린 프레임 − 실제 화면 원본 프레임.
export const FPS = 25;

export function quantile(xs, q) {
  if (!xs.length) return null;
  const a = [...xs].sort((x, y) => x - y), p = (a.length - 1) * q, lo = Math.floor(p), hi = Math.ceil(p);
  return a[lo] + (a[hi] - a[lo]) * (p - lo);
}
const r1 = v => v == null ? null : Math.round(v * 10) / 10, r3 = v => v == null ? null : Math.round(v * 1000) / 1000;

// 재생 중(state 1) rAF 표본에서 getCurrentTime 값이 바뀌는 간격(ms)과 '멈춰 보이는' 비율.
export function updateStats(samples) {
  const play = samples.filter(s => s.st === 1);
  const gaps = []; let changed = 0, last = null;
  for (const s of play) {
    if (last && s.ct !== last.ct) { changed++; gaps.push(s.t - last.tChange); }
    if (!last || s.ct !== last.ct) last = {ct: s.ct, tChange: s.t};
  }
  // 재생기 시각 진행 속도: (ct 변화) / (실제 시간 변화). 1배속이면 1.
  let slope = null;
  if (play.length > 10) { const a = play[0], b = play[play.length - 1]; if (b.t > a.t && b.rate === a.rate) slope = r3((b.ct - a.ct) / ((b.t - a.t) / 1000)); }
  return {samples: play.length, changes: changed, changeRatio: play.length ? r3(changed / play.length) : null,
          gapMs: {p50: r1(quantile(gaps, .5)), p90: r1(quantile(gaps, .9)), max: r1(gaps.length ? Math.max(...gaps) : null)}, slope};
}

// 좋은 대응: 비용이 작고, 최선 ±1 밖의 2위보다 확실히 작다(인접 프레임 모호성은 허용).
// 비용 = 행 정규화한 64x36 회색 서명(영상 높이 12–80% 띠, 가운데 아이콘 칸 제외)의 평균 절대차.
export function goodMatch(r, costMax = 0.5, ratioMin = 1.3) {
  return r.i != null && r.cost <= costMax && (r.cost2 == null || r.cost2 / Math.max(r.cost, 1e-6) >= ratioMin);
}

// ctc: 녹화 프레임 캡처 순간으로 보정한 재생기 시각(없으면 읽은 순간 값 ct).
export const ctOf = r => r.ctc ?? r.ct;
export function offsetObs(r) { return (subframe(r) + .5) / FPS - ctOf(r); }

// 녹화 프레임을 읽은 순간(t)과 캡처 순간(VideoFrame.timestamp) 사이의 '변하는' 지연만큼 재생기 시각을 되돌린다.
// timestamp(µs)와 performance.now()는 기준점이 달라 절대 지연은 모른다 → 가장 짧은 지연(상위 1%)을 0으로 두고, 상수 부분은 오프셋에 흡수된다.
export function captureCorrect(rows) {
  if (!rows.length || rows[0].ts == null) return {applied: false};
  const dl = rows.map(r => r.ts / 1000 - r.t), ref = quantile(dl, .99);
  rows.forEach((r, k) => { const extra = Math.max(0, ref - dl[k]); r.readDelayMs = r1(extra); r.ctc = r.ct - extra / 1000 * (r.st === 1 ? r.rate : 0); });
  const ex = rows.map(r => r.readDelayMs);
  return {applied: true, extraReadDelayMs: {p50: r1(quantile(ex, .5)), p90: r1(quantile(ex, .9)), max: r1(Math.max(...ex))}};
}

// 최선과 양옆 비용으로 포물선 꼭짓점(±0.5프레임 안)을 구해 프레임 안 위치를 다듬는다.
export function subframe(r) {
  if (r.cm == null || r.cp == null) return r.i;
  const den = r.cm - 2 * r.cost + r.cp;
  if (!(den > 1e-9)) return r.i;
  return r.i + Math.max(-.5, Math.min(.5, (r.cm - r.cp) / (2 * den)));
}

// 단계 시작(탐색·재개·배속 명령) 뒤 과도 구간. seeks = {단계: 탐색 목표 초}.
// newContentMs: 탐색 목표 장면이 화면에 처음 보인 시각, playingMs: 재생기 상태가 1(재생)로 돌아온 시각,
// bufferLagFrames: 그 사이(상태 3인데 화면은 이미 움직임) 작전판이 늦은 최대 프레임 수,
// first1sMaxErr: 명령 뒤 1초 안 좋은 대응의 최대 |오차|(프레임), settleMs: 그 뒤로 |오차|≤1이 처음 된 시각.
export function settle(rows, events, off, seeks = {}) {
  const out = {};
  const ph = events.filter(e => e.type === 'phase');
  ph.forEach((p, k) => {
    const t0 = p.t, t1 = ph[k + 1]?.t ?? Infinity, rs = rows.filter(r => r.t >= t0 && r.t < t1);
    const err = r => Math.floor((ctOf(r) + off) * FPS + 1e-6) - r.i;
    const o = {};
    const target = seeks[p.data];
    let from = t0;
    if (target != null) {
      const fresh = rs.find(r => goodMatch(r) && Math.abs(r.i - target * FPS) < 2 * FPS);
      const play = events.find(e => e.type === 'state' && e.data === 1 && e.t > t0 && e.t < t1);
      o.newContentMs = fresh ? r1(fresh.t - t0) : null; o.playingMs = play ? r1(play.t - t0) : null;
      const buf = rs.filter(r => fresh && r.t >= fresh.t && r.st === 3 && goodMatch(r)).map(r => Math.abs(err(r)));
      o.bufferLagFrames = buf.length ? Math.max(...buf) : 0;
      if (fresh) from = fresh.t;
    }
    const g1 = rs.filter(r => r.t >= from && r.t < from + 1000 && goodMatch(r)).map(r => Math.abs(err(r)));
    o.first1sMaxErr = g1.length ? Math.max(...g1) : null;
    const ok = rs.find(r => r.t >= from && r.st === 1 && goodMatch(r) && Math.abs(err(r)) <= 1);
    o.settleMs = ok ? r1(ok.t - t0) : null;
    out[p.data] = o;
  });
  return out;
}

// rows: 녹화 프레임별 {phase, st, ct, i, cost, cost2}. offset 미지정이면 'base' 단계 좋은 대응의 중앙값.
export function summarize(rows, {offset = null, basePhases = ['base']} = {}) {
  const good = rows.filter(r => goodMatch(r) && r.st === 1);
  const base = good.filter(r => basePhases.includes(r.phase));
  const off = offset ?? quantile((base.length ? base : good).map(offsetObs), .5);
  const phases = {};
  for (const r of rows) {
    const p = phases[r.phase] ||= {frames: 0, playing: 0, good: 0, errMs: [], errFrames: {}, d: []};
    p.frames++; if (r.st === 1) p.playing++;
    if (!goodMatch(r) || off == null) continue;
    p.good++;
    const d = offsetObs(r); p.d.push(d);
    p.errMs.push(Math.abs(d - off) * 1000);
    const e = Math.floor((ctOf(r) + off) * FPS + 1e-6) - r.i;
    const k = Math.abs(e) >= 3 ? (e > 0 ? '+3+' : '-3+') : String(e);
    p.errFrames[k] = (p.errFrames[k] || 0) + 1;
  }
  const out = {};
  for (const [name, p] of Object.entries(phases)) {
    const within1 = (p.errFrames['0'] || 0) + (p.errFrames['1'] || 0) + (p.errFrames['-1'] || 0);
    out[name] = {frames: p.frames, playing: p.playing, good: p.good, offsetMedian: r3(quantile(p.d, .5)),
                 errMs: {p50: r1(quantile(p.errMs, .5)), p90: r1(quantile(p.errMs, .9)), max: r1(p.errMs.length ? Math.max(...p.errMs) : null)},
                 errFrames: p.errFrames, exactRatio: p.good ? r3((p.errFrames['0'] || 0) / p.good) : null, within1Ratio: p.good ? r3(within1 / p.good) : null};
  }
  return {offset: r3(off), baseFrames: base.length, phases: out};
}

// 상태 변화 이벤트에서 구간별 버퍼링(state 3) 시간 합.
export function bufferingMs(events) {
  let total = 0, since = null; const spans = [];
  for (const e of events) {
    if (e.type !== 'state') continue;
    if (e.data === 3 && since == null) since = e.t;
    else if (e.data !== 3 && since != null) { spans.push(r1(e.t - since)); total += e.t - since; since = null; }
  }
  return {totalMs: r1(total), spans};
}
