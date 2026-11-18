// 경기장 좌표 작전판(실험, 기본 꺼짐) — 작업 qitem-20261117150642-0e27f12a6ee05c30.
// 미리 계산한 /app/auto-v5/field-*.json(1Q 150–260초)의 경기장 좌표(미터, 가정 치수)를 영상 시각에 맞춰 그린다.
// 수동 기록을 바꾸지 않는다. 팀 색·수동 팀 지정은 기존 자동 레이어와 같은 키를 쓴다.
import {FPS, frameIndexAt, presentedFrame, teamOf} from './auto_overlay.mjs';

export const FIELD_WARNING = '실험 · 경기장 좌표(1–4Q) · ⚠ 골문 쪽은 수 m 이상 틀릴 수 있음(독립 확인: 골포스트 시각 중앙 약 14m, 흐리지 않은 점도 틀릴 수 있음) · 독립 검증 오차 중앙값 1Q 1.2m · 2Q 1.2m · 3Q 1.4m · 4Q 1.1m(구간마다 0.6m–수 m, 일부는 크게 틀림) · 흐린 점 = 보정 의심, 보정 실패 시각은 제외 · 가정 치수(실제 모름) · 점 = 박스 하단 중앙 근사(발 접점 아님) · 공은 지면 가정(공중이면 틀림)';
const BOARD_W = 105, BOARD_H = 68;
const GAP = Symbol('excluded');

// 경기장(X: 오른쪽 골라인에서 하프라인 쪽, Y: 카메라 쪽 +) → 판 비율 좌표(0–1). 오른쪽 골문이 오른쪽, 카메라 쪽이 아래. 비율 유지.
export function boardScale(d) { return Math.min(0.94 * BOARD_W / d.length, 0.9 * BOARD_H / d.width); }
export function toBoard(X, Y, d) {
  const k = boardScale(d), L = d.length / 2;
  return [0.5 + (L - X) * k / BOARD_W, 0.5 + Y * k / BOARD_H];
}

// 경기장 선(가정 치수). 양쪽 절반은 대칭 가정. 반환: 판 좌표(0–100) 다각선 목록.
export function pitchLines(d) {
  const len = d.length, hw = d.width / 2, out = [];
  const P = (X, Y) => toBoard(X, Y, d).map(v => +(v * 100).toFixed(2));
  const half = (m) => {   // m: 0 = 오른쪽 골(X=0), 1 = 왼쪽 골(X=len) — 대칭
    const X = x => m ? len - x : x, Y = y => m ? -y : y;
    const bw = d.box_width / 2, gw = d.goal_area_width / 2;
    out.push([[X(0), Y(-bw)], [X(d.box_depth), Y(-bw)], [X(d.box_depth), Y(bw)], [X(0), Y(bw)]].map(([a, b]) => P(a, b)));
    out.push([[X(0), Y(-gw)], [X(d.goal_area_depth), Y(-gw)], [X(d.goal_area_depth), Y(gw)], [X(0), Y(gw)]].map(([a, b]) => P(a, b)));
    const a0 = Math.acos(Math.min(1, (d.box_depth - d.spot) / d.arc_r)), arc = [];
    for (let i = 0; i <= 16; i++) { const t = -a0 + 2 * a0 * i / 16; arc.push(P(X(d.spot + d.arc_r * Math.cos(t)), Y(d.arc_r * Math.sin(t)))); }
    out.push(arc);
    out.push([P(X(0), Y(-d.goal_width / 2)), P(X(-1.2), Y(-d.goal_width / 2)), P(X(-1.2), Y(d.goal_width / 2)), P(X(0), Y(d.goal_width / 2))]);
  };
  out.push([P(0, -hw), P(len, -hw), P(len, hw), P(0, hw), P(0, -hw)]);
  out.push([P(len / 2, -hw), P(len / 2, hw)]);
  const c = []; for (let i = 0; i <= 40; i++) { const t = 2 * Math.PI * i / 40; c.push(P(len / 2 + d.circle_r * Math.cos(t), d.circle_r * Math.sin(t))); }
  out.push(c);
  half(0); half(1);
  return out;
}

export function frameOfField(doc, frame) {
  if (!doc || frame < doc.start_frame || frame > doc.end_frame) return null;
  const f = doc.frames[frame - doc.frames[0].i];
  return f && f.i === frame ? f : doc.frames.find(x => x.i === frame) || null;
}

export function fieldStatus({enabled, quarter, frame, doc, f, index = null, loaded = false}) {
  if (!enabled) return '';
  const ranges = index?.ranges || (index?.quarter ? {[index.quarter]: index} : doc ? {[doc.quarter]: doc} : null);
  if (!ranges) return '경기장 좌표 자료를 불러오는 중';
  const range = ranges[quarter] || ranges[String(quarter)];
  if (range && (index?.protected || []).some(([a, b]) => frame >= a && frame <= b)) return '평가 보호 구간(validation/holdout) · 경기장 좌표를 만들지 않았습니다';
  if (!range || frame < range.start_frame || frame > range.end_frame) {
    const have = Object.keys(ranges).sort().map(k => `${k}Q`).join('·');
    return `경기장 좌표(실험) 자료 없음: 이 쿼터·시각에는 없습니다(있는 쿼터: ${have}) · 화면 기준 보기를 표시합니다`;
  }
  if (loaded && !f) return '이 시각은 경기장 보정이 실패해 제외했습니다 · 화면 기준 보기를 표시합니다';
  if (!doc || !f) return '경기장 좌표 자료를 불러오는 중';
  return `경기장 좌표(실험) ${doc.quarter}Q 프레임 ${frame}${f?.sus ? ' · 보정 의심 구간(점을 흐리게 표시)' : ''} · 가정 치수 ${doc.dims_assumed.length}×${doc.dims_assumed.width}m`;
}

export function createFieldView({video, pitch, toggleEl, statusEl, warnEl, getQuarter, getMode, getViewMode, getTeams, dimsForm = null, base = '/app/auto-v5/', teamsBase = '/app/auto/'}) {
  let enabled = false, doc = null, teamsDoc = null, lastKey = '', index = null, staticDrawn = false;
  const docs = new Map(), loading = new Set();   // 파일 → 자료(현재·다음 파일만, 최근 4개)
  try { enabled = localStorage.getItem('lollolfc-field-view-v1') === '1'; } catch { /* 저장 불가여도 계속 */ }
  toggleEl.checked = enabled;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 100 100'); svg.setAttribute('preserveAspectRatio', 'none'); svg.classList.add('field-svg'); svg.setAttribute('aria-hidden', 'true');
  const layer = document.createElement('div'); layer.className = 'field-layer'; layer.setAttribute('aria-hidden', 'true');
  pitch.append(svg, layer);
  fetch(base + 'index.json').then(r => r.ok ? r.json() : null).then(ix => { index = ix; if (ix?.clips?.[0]) load(ix.clips[0].file); render(true); })
    .catch(() => { statusEl.textContent = '경기장 좌표 자료를 불러오지 못했습니다'; });
  function load(file) {
    if (docs.has(file) || loading.has(file)) return;
    loading.add(file);
    fetch(base + file).then(r => r.ok ? r.json() : null).then(d => {
      loading.delete(file); if (!d) return;
      docs.set(file, d); while (docs.size > 4) docs.delete(docs.keys().next().value);
      if (!staticDrawn) { doc = d; drawStatic(); staticDrawn = true; }
      render(true);
    }).catch(() => loading.delete(file));
  }
  function docFor(q, frame) {
    if (!index) return null;
    const qs = index.clips.filter(c => (c.quarter ?? index.quarter) === q);
    const k = qs.findIndex(c => frame >= c.start_frame && frame <= c.end_frame);
    if (k < 0) {   // 쿼터 범위 안인데 덮는 파일이 없음 = 보정 실패로 제외된 시각
      const r = index.ranges?.[q] || index.ranges?.[String(q)];
      return r && frame >= r.start_frame && frame <= r.end_frame ? GAP : null;
    }
    load(qs[k].file); if (qs[k + 1]) load(qs[k + 1].file);
    return docs.get(qs[k].file) || null;
  }
  fetch(teamsBase + 'teams-q1.json').then(r => r.ok ? r.json() : null).then(t => { teamsDoc = t; render(true); }).catch(() => {});

  function drawStatic() {
    if (!doc) return;
    const d = doc.dims_assumed;
    svg.replaceChildren(...pitchLines(d).map(pts => { const pl = document.createElementNS('http://www.w3.org/2000/svg', 'polyline'); pl.setAttribute('points', pts.map(p => p.join(',')).join(' ')); pl.classList.add('field-line'); return pl; }));
    const view = document.createElementNS('http://www.w3.org/2000/svg', 'polygon'); view.classList.add('field-view'); svg.append(view);
    const [cu, cv] = toBoard(doc.camera.X, doc.camera.Y, d);
    const cam = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    const x = cu * 100, y = Math.min(99, cv * 100);
    cam.setAttribute('points', `${x},${y - 1.8} ${x - 1.4},${y + 1.4} ${x + 1.4},${y + 1.4}`); cam.classList.add('field-camera'); svg.append(cam);
    if (dimsForm) dimsForm.render(d);
  }

  function render(force = false, frameOverride = null) {
    const q = getQuarter(), frame = frameOverride ?? frameIndexAt(video.currentTime || 0);
    const key = `${enabled}|${q}|${frame}|${getMode()}|${getViewMode()}|${docs.size}|${!!index}|${!!teamsDoc}|${JSON.stringify(getTeams()?.settings || {})}|${Object.keys(getTeams()?.fixes || {}).length}`;
    if (!force && key === lastKey) return;
    lastKey = key;
    const got = enabled ? docFor(q, frame) : null, cur = got === GAP ? null : got;
    const f = cur ? frameOfField(cur, frame) : null;
    const on = !!(enabled && f && getMode() !== 'tactics' && getViewMode() !== '3d');
    pitch.classList.toggle('field-on', on);
    svg.style.display = on ? '' : 'none'; layer.hidden = !on; warnEl.hidden = !enabled;
    warnEl.textContent = FIELD_WARNING;
    statusEl.textContent = fieldStatus({enabled, quarter: q, frame, doc: cur || doc, f, index, loaded: !!cur || got === GAP});
    if (!on) { layer.replaceChildren(); return; }
    const d = doc.dims_assumed;
    const vpoly = svg.querySelector('.field-view');
    vpoly.setAttribute('points', f.v.map(([X, Y]) => toBoard(Math.max(-5, Math.min(d.length + 5, X)), Math.max(-d.width / 2 - 6, Math.min(d.width / 2 + 6, Y)), d).map(v => (v * 100).toFixed(2)).join(',')).join(' '));
    const ts = getTeams(), ours = ts?.settings?.ours ?? null;
    layer.replaceChildren(...f.o.filter(o => o.X > -8 && o.X < d.length + 8 && Math.abs(o.Y) < d.width / 2 + 8).map(o => {
      const el = document.createElement('span');
      const [u, v] = toBoard(o.X, o.Y, d);
      el.style.left = `${u * 100}%`; el.style.top = `${v * 100}%`;
      if (o.k === 'b') { el.className = 'auto-marker ball field-marker'; el.title = '공(B2 선택, 지면 가정 · 공중이면 틀림)'; }
      else {
        const t = teamOf({k: 'p', id: o.id}, {doc: {data_version: 'auto-board-v4'}, seg: {coord_seg: +o.key.split(':')[0]}, teamsDoc, fixes: ts?.fixes || {}, frame});
        el.className = `auto-marker person field-marker team team-${t?.team || 'unknown'}${t?.src === 'manual' ? ' team-manual' : ''}`;
        el.title = `경기장 좌표(실험) X ${o.X.toFixed(1)}m · Y ${o.Y.toFixed(1)}m(가정 치수) · 추적 ${o.id} · 팀 ${t?.team || '불명'}${ours ? '' : ''}`;
      }
      if (f.sus) el.classList.add('field-sus');
      return el;
    }));
  }
  function tick(now, meta) { render(false, presentedFrame(meta)); video.requestVideoFrameCallback(tick); }
  toggleEl.addEventListener('change', () => { enabled = toggleEl.checked; try { localStorage.setItem('lollolfc-field-view-v1', enabled ? '1' : '0'); } catch { /* 무시 */ } render(true); });
  video.addEventListener('seeked', () => render());
  video.addEventListener('timeupdate', () => { if (video.paused) render(); });
  if ('requestVideoFrameCallback' in video) video.requestVideoFrameCallback(tick);
  return {refresh() { render(true); }, doc: () => doc};
}

// ---- 최소형 재보정(수동 대응점) ----
// 기준점 경기장 좌표(가정 치수). 오른쪽 골 = 1Q 179초 장면의 골(X=0), 왼쪽 골 = X=length(대칭 가정). Y+ = 카메라 쪽.
export function landmarks(d) {
  const L = d.length / 2, len = d.length, bw = d.box_width / 2, gw = d.goal_area_width / 2, pw = d.goal_width / 2, hw = d.width / 2;
  const side = (m, label) => {
    const X = x => m ? len - x : x, Y = y => m ? -y : y, near = m ? '먼 쪽' : '카메라 쪽', far = m ? '카메라 쪽' : '먼 쪽';
    return [
      [`${label} 골포스트 밑동(${far})`, X(0), Y(-pw)], [`${label} 골포스트 밑동(${near})`, X(0), Y(pw)],
      [`${label} 박스·골라인 모서리(${far})`, X(0), Y(-bw)], [`${label} 박스·골라인 모서리(${near})`, X(0), Y(bw)],
      [`${label} 박스 앞 모서리(${far})`, X(d.box_depth), Y(-bw)], [`${label} 박스 앞 모서리(${near})`, X(d.box_depth), Y(bw)],
      [`${label} 골 에어리어 앞 모서리(${far})`, X(d.goal_area_depth), Y(-gw)], [`${label} 골 에어리어 앞 모서리(${near})`, X(d.goal_area_depth), Y(gw)],
      [`${label} 페널티 스폿`, X(d.spot), 0]];
  };
  return [...side(0, '오른쪽 골'), ...side(1, '왼쪽 골'),
    ['센터마크', L, 0], ['하프라인·센터서클 교점(먼 쪽)', L, -d.circle_r], ['하프라인·센터서클 교점(카메라 쪽)', L, d.circle_r],
    ['하프라인·터치라인 교점(먼 쪽, 폭 가정)', L, -hw], ['하프라인·터치라인 교점(카메라 쪽, 폭 가정)', L, hw]]
    .map(([name, X, Y]) => ({name, X: +X.toFixed(2), Y: +Y.toFixed(2)}));
}

// 화면 px ↔ 경기장 m 평면 호모그래피(DLT, 4점 이상, 정규화). 반환 3×3(행 우선 9개) 또는 null.
export function homography(src, dst) {
  if (src.length < 4) return null;
  const norm = pts => { const n = pts.length, cx = pts.reduce((s, p) => s + p[0], 0) / n, cy = pts.reduce((s, p) => s + p[1], 0) / n;
    const s = Math.SQRT2 / (pts.reduce((a, p) => a + Math.hypot(p[0] - cx, p[1] - cy), 0) / n || 1); return [[s, 0, -s * cx], [0, s, -s * cy], [0, 0, 1]]; };
  const Ts = norm(src), Td = norm(dst), ap = (T, p) => [T[0][0] * p[0] + T[0][2], T[1][1] * p[1] + T[1][2]];
  const A = [];
  src.forEach((p, i) => { const [x, y] = ap(Ts, p), [u, v] = ap(Td, dst[i]);
    A.push([-x, -y, -1, 0, 0, 0, u * x, u * y, u], [0, 0, 0, -x, -y, -1, v * x, v * y, v]); });
  // AᵀA의 최소 고유벡터(야코비 회전)
  const M = Array.from({length: 9}, (_, i) => Array.from({length: 9}, (_, j) => A.reduce((s, r) => s + r[i] * r[j], 0)));
  const V = Array.from({length: 9}, (_, i) => Array.from({length: 9}, (_, j) => +(i === j)));
  for (let sweep = 0; sweep < 60; sweep++) {
    let off = 0;
    for (let p = 0; p < 9; p++) for (let q = p + 1; q < 9; q++) {
      off += M[p][q] ** 2; if (Math.abs(M[p][q]) < 1e-15) continue;
      const th = 0.5 * Math.atan2(2 * M[p][q], M[q][q] - M[p][p]), c = Math.cos(th), s = Math.sin(th);
      for (let k = 0; k < 9; k++) { const a = M[k][p], b = M[k][q]; M[k][p] = c * a - s * b; M[k][q] = s * a + c * b; }
      for (let k = 0; k < 9; k++) { const a = M[p][k], b = M[q][k]; M[p][k] = c * a - s * b; M[q][k] = s * a + c * b; }
      for (let k = 0; k < 9; k++) { const a = V[k][p], b = V[k][q]; V[k][p] = c * a - s * b; V[k][q] = s * a + c * b; }
    }
    if (off < 1e-24) break;
  }
  let mi = 0; for (let i = 1; i < 9; i++) if (M[i][i] < M[mi][mi]) mi = i;
  const h = V.map(r => r[mi]), Hn = [[h[0], h[1], h[2]], [h[3], h[4], h[5]], [h[6], h[7], h[8]]];
  const inv = T => [[1 / T[0][0], 0, -T[0][2] / T[0][0]], [0, 1 / T[1][1], -T[1][2] / T[1][1]], [0, 0, 1]];
  const mul = (X, Y) => X.map((r, i) => Y[0].map((_, j) => r.reduce((s, _, k) => s + X[i][k] * Y[k][j], 0)));
  const H = mul(mul(inv(Td), Hn), Ts);
  return H.flat().map(v => v / H[2][2]);
}
export function applyH(H, p) { const w = H[6] * p[0] + H[7] * p[1] + H[8]; return [(H[0] * p[0] + H[1] * p[1] + H[2]) / w, (H[3] * p[0] + H[4] * p[1] + H[5]) / w]; }
export const CALIB_HELP = '재보정: 일시정지한 화면에서 기준점을 골라 영상 위를 클릭합니다. 4점 이상(권장 5–6점, 약 30–60초). 서로 멀리 떨어진 점일수록 좋고, 한 직선 위의 점만으로는 안 됩니다.';
