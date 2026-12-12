// 경기장 좌표 작전판: 자동 추적 위치를 경기장 전체 위에 보인다(#29부터 늘 켜짐).
// 미리 계산한 /app/auto-v5/field-*.json(1Q 150–260초)의 경기장 좌표(미터, 가정 치수)를 영상 시각에 맞춰 그린다.
// 수동 기록을 바꾸지 않는다. 팀 색·수동 팀 지정은 기존 자동 레이어와 같은 키를 쓴다.
import {FPS, frameIndexAt, presentedFrame, teamOf} from './auto_overlay.mjs';
import {BOARD_W, BOARD_H, boardScale} from './topview_core.mjs';

// 치수 출처 표기: v5.2부터 자료에 dims_label_ko(예: 사용자 제공 치수(대략 95×56m))가 있다. 없으면 이전 표기.
export const dimsLabel = doc => doc?.dims_label_ko || '가정 치수';
export const FIELD_WARNING = '경기장 좌표 v5.5(1·2Q)·v5.5d(3·4Q)(자동 추정, 흰 선 기준 폭) · 사용자 치수(대략 95×56m)·카메라 하프라인 근처 · ⚠ 독립 하프라인 검증 중앙값 약 0.5m, 일부 시각은 수 m 이상 틀림(사람 판정 전) · 흐린 점 = 보정 의심 · 위치 없음 = 보정 실패·흰 선으로 확인 못 한 시각 · 점선 테두리 = 먼 쪽 위치 보정(지평선 근처 깊이 오차로 카메라 방향으로 당김) · 점 = 박스 하단 중앙 근사(발 접점 아님) · 공 = B2t(지면 가정, 공중이면 틀림, 점선 = 낮은 신뢰)';
const GAP = Symbol('excluded');
export const GOAL_EXCLUDED = '위치 없음: 골 근처 위치 확인 불가로 제외했습니다(골라인 뒤에 여러 선수가 찍히고 길이 척도를 확인하지 못한 초)';

// 경기장(X: 오른쪽 골라인에서 하프라인 쪽, Y: 카메라 쪽 +) → 판 비율 좌표(0–1). 오른쪽 골문이 오른쪽, 카메라 쪽이 아래. 비율 유지.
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

// 시야(화면 테두리의 지면 투영)를 경기장 사각형(여유 m)으로 자른다(Sutherland–Hodgman, 볼록 사각형 기준).
export function clipToPitch(poly, d, margin = 1) {
  let out = poly.map(p => [p[0], p[1]]);
  const edges = [[p => p[0] >= -margin, (a, b) => cut(a, b, 0, -margin)], [p => p[0] <= d.length + margin, (a, b) => cut(a, b, 0, d.length + margin)],
                 [p => p[1] >= -d.width / 2 - margin, (a, b) => cut(a, b, 1, -d.width / 2 - margin)], [p => p[1] <= d.width / 2 + margin, (a, b) => cut(a, b, 1, d.width / 2 + margin)]];
  function cut(a, b, k, v) { const t = (v - a[k]) / (b[k] - a[k]); return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]; }
  for (const [inside, inter] of edges) {
    const src = out; out = [];
    for (let i = 0; i < src.length; i++) {
      const a = src[i], b = src[(i + 1) % src.length];
      if (inside(b)) { if (!inside(a)) out.push(inter(a, b)); out.push(b); } else if (inside(a)) out.push(inter(a, b));
    }
    if (!out.length) return [];
  }
  return out;
}
// 지평선 너머 점 정리(#17): 화면 테두리를 호모그래피로 지면에 투영하면 지평선보다 위쪽 점은 카메라 뒤로 뒤집혀 찍힌다.
// 그대로 자르면 시야가 X자로 꼬이고 부채꼴 끝이 카메라 옆에 잡힌다. 이 자료는 Y+가 카메라 쪽이고 카메라는 가까운 터치라인 밖에서
// 경기장 쪽(Y−)을 본다. 그래서 카메라보다 Y가 작은 점만 '앞'으로 남기고, 끊긴 자리는 바로 옆 앞쪽 점의 카메라 방향으로
// 멀리(far m) 늘려 시야가 먼 쪽으로 뻗게 한다. 앞쪽 점이 3개 미만이면 시야 없음.
export function frontView(cam, poly, far = 200) {
  if (!poly || poly.length < 3) return [];
  const ok = poly.map(p => p[1] < cam[1]);
  if (ok.filter(Boolean).length < 3) return [];
  if (ok.every(Boolean)) return poly.map(p => [p[0], p[1]]);
  const n = poly.length, out = [];
  const farOf = p => { const dx = p[0] - cam[0], dy = p[1] - cam[1], r = Math.hypot(dx, dy) || 1e-9; return [cam[0] + dx / r * far, cam[1] + dy / r * far]; };
  for (let i = 0; i < n; i++) {
    if (!ok[i]) continue;
    if (!ok[(i - 1 + n) % n]) out.push(farOf(poly[i]));
    out.push([poly[i][0], poly[i][1]]);
    if (!ok[(i + 1) % n]) out.push(farOf(poly[i]));
  }
  return out;
}
// 카메라에서 본 시야 양 끝(방위각 최소·최대) 꼭짓점: 카메라에서 퍼지는 부채꼴 선을 그린다.
// farFrac>0이면 카메라에서 가장 먼 꼭짓점 거리의 farFrac 이상인 꼭짓점만 본다(#17: 화면 아래 모서리는 카메라 기울기 때문에
// 방위가 먼 쪽 경계보다 바깥으로 벌어져, 그 방향으로 늘린 선이 시야 밖으로 나간다).
export function fanEnds(cam, poly, farFrac = 0) {
  if (!poly.length) return [];
  if (farFrac > 0) {
    const dist = p => Math.hypot(p[0] - cam[0], p[1] - cam[1]), m = Math.max(...poly.map(dist));
    poly = poly.filter(p => dist(p) >= m * farFrac);
  }
  const ang = p => Math.atan2(p[1] - cam[1], p[0] - cam[0]);
  const ref = ang(poly[0]); const rel = p => { let a = ang(p) - ref; while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI; return a; };
  let lo = poly[0], hi = poly[0];
  for (const p of poly) { if (rel(p) < rel(lo)) lo = p; if (rel(p) > rel(hi)) hi = p; }
  return [lo, hi];
}

// 부채꼴 선(#17 "카메라 각도는 직선으로"): 카메라에서 시야 양 끝 방향으로 곧게 뻗어 경기장(+margin m) 먼 쪽 경계에서 끝나는 점.
// 화면 아래 모서리처럼 카메라 가까이에서 끝나지 않게 한다. 경기장과 만나지 않으면 원래 점을 쓴다.
export function rayExit(cam, p, d, margin = 1) {
  const dx = p[0] - cam[0], dy = p[1] - cam[1];
  let t0 = -Infinity, t1 = Infinity;
  for (const [o, v, lo, hi] of [[cam[0], dx, -margin, d.length + margin], [cam[1], dy, -d.width / 2 - margin, d.width / 2 + margin]]) {
    if (Math.abs(v) < 1e-12) { if (o < lo || o > hi) return [p[0], p[1]]; continue; }
    const a = (lo - o) / v, b = (hi - o) / v;
    t0 = Math.max(t0, Math.min(a, b)); t1 = Math.min(t1, Math.max(a, b));
  }
  return t1 > 0 && t1 >= t0 ? [cam[0] + dx * t1, cam[1] + dy * t1] : [p[0], p[1]];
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
    return `위치 없음: 이 쿼터·시각에는 경기장 좌표 자료가 없습니다(있는 쿼터: ${have})`;
  }
  if (loaded && !f && (range?.goal_excluded_sec || []).includes(Math.floor(frame / FPS))) return GOAL_EXCLUDED;
  if (loaded && !f) return '위치 없음: 이 시각은 경기장 보정이 실패해 제외했습니다';
  if (!doc || !f) return '경기장 좌표 자료를 불러오는 중';
  return `경기장 좌표(실험) ${doc.quarter}Q 프레임 ${frame}${f?.b ? (f.b === '불확실' ? ' · 통합: B 카메라 불확실(A만)' : f.b === 'none' ? ' · 통합: B 영상 없음(A만)' : ' · 통합: A+B') : ''}${f?.sus ? ' · 보정 의심 구간(점을 흐리게 표시)' : ''}${f?.gh ? ` · 골 근처 위치 불확실 ${f.gh}명(숨김)` : ''} · ${dimsLabel(doc)} ${doc.dims_assumed.length}×${doc.dims_assumed.width}m`;
}

// 작전판 움직임 P1(표시만, 자료·속도·점유 계산은 자료 파일 그대로): docs/research/reference-board-motion.md
// 표시 위치는 '영상 프레임 → 위치'의 순수 함수다(필터 상태 없음). 그래서 탐색·쿼터 전환 뒤에도 바로 같은 값이 나오고, 재생 속도와 무관하다.
// 잇는 범위(run): 같은 추적 key, 같은 보정 의심(sus) 상태, 사이 프레임이 모두 자료에 있음(위치 없음·컷·쿼터 경계에서 끊김).
//   추적 key = '좌표 구간:ID'라 다른 ID·다른 좌표 구간(컷·기준 화면 재시작)은 잇지 않는다.
// 선수: 관측 프레임은 run 안 앞뒤 ±smoothHalf 프레임 관측의 삼각 가중 1차(선형) 국소 회귀값. 미리 계산된 자료라 앞 프레임도 쓸 수 있어
//   등속 이동·방향 전환에 지연이 거의 없다(측정: 전환 지연 평균 0프레임 안팎). 원관측에서 maxOffset(m) 넘게 벗어나지 않게 자른다.
//   창 크기는 고정한다(속도에 따라 바꾸면 잡음 섞인 속도로 창이 프레임마다 바뀌어 오히려 점이 뛴다 — 측정으로 확인).
//   끊긴 프레임(1–personGap)은 앞뒤 관측의 표시 위치를 선형 보간(est, 점선).
// 공: 평활하지 않는다(킥이 늦어 보이지 않게). 5fps 샘플 사이를 앞뒤 샘플로 선형 보간한다.
//   샘플이 하나 빠진 공백(≤ballGap)은 보간하되 'interp'(점선·?)로, 두 샘플 사이 속도가 ballMaxSpeed(m/s)를 넘으면 다른 공으로 보고 잇지 않는다
//   (그때는 예전처럼 직전 샘플을 4프레임 안에서만 유지).
export const MOTION = {personGap: 10, smoothHalf: 6, maxOffset: 1.5, bridgeSpeed: 10, bridgeSlack: 1.0, ballGap: 10, ballMaxSpeed: 40};

function runOf(frameAt, frame, f, key, dir, limit, opt = MOTION, from = null) {
  // frame에서 dir(±1) 쪽으로, 같은 run에서 key가 관측된 프레임 [j, o] 목록(최대 limit 프레임 거리). 끊기면 멈춘다.
  // 검출 공백을 사이에 두고 사람 속도 상한(잇기와 같은 기준)을 넘게 떨어진 관측은 다른 사람(ID 바뀜·좌표 계단)으로 보고 거기서 멈춘다.
  const out = []; let last = [frame, from];
  for (let j = 1; j <= limit; j++) {
    const g = frameAt(frame + dir * j);
    if (!g || !!g.sus !== !!f.sus) break;
    const o = g.o.find(x => x.key === key);
    if (!o) continue;
    const gap = j - Math.abs(last[0] - frame);
    if (last[1] && gap > 1 && Math.hypot(o.X - last[1].X, o.Y - last[1].Y) > opt.bridgeSpeed * gap / FPS + opt.bridgeSlack) break;
    out.push([frame + dir * j, o]); last = [frame + dir * j, o];
  }
  return out;
}

function fitAt(obs, frame, half) {
  // 삼각 가중 1차 회귀의 frame 값. obs: [[프레임, o], ...]
  let sw = 0, st = 0, stt = 0, sx = 0, sy = 0, stx = 0, sty = 0;
  for (const [i, o] of obs) {
    const t = i - frame, w = 1 - Math.abs(t) / (half + 1);
    if (w <= 0) continue;
    sw += w; st += w * t; stt += w * t * t; sx += w * o.X; sy += w * o.Y; stx += w * t * o.X; sty += w * t * o.Y;
  }
  const den = sw * stt - st * st;
  if (Math.abs(den) < 1e-9) return [sx / sw, sy / sw];
  return [(sx * stt - st * stx) / den, (sy * stt - st * sty) / den];
}

// key가 frame에서 관측됐을 때의 표시 위치(평활). o = 그 프레임의 관측.
export function smoothPerson(frameAt, frame, f, o, opt = MOTION) {
  const h = opt.smoothHalf;
  const obs = [...runOf(frameAt, frame, f, o.key, -1, h, opt, o), [frame, o], ...runOf(frameAt, frame, f, o.key, 1, h, opt, o)];
  if (obs.length < 3) return [o.X, o.Y];
  let [X, Y] = fitAt(obs, frame, h);
  const dx = X - o.X, dy = Y - o.Y, d = Math.hypot(dx, dy);
  if (d > opt.maxOffset) { X = o.X + dx * opt.maxOffset / d; Y = o.Y + dy * opt.maxOffset / d; }
  return [X, Y];
}

// #22 공 추적(app/auto-v5/balltrack-qN.json): 표본·E 프레임 행 [프레임, 상태(0 obs·1 est·2 unknown), X, Y, 반경, 이유/출처, 점수].
// 그 사이 프레임은 앞뒤 행(10프레임 안)을 잇는다: 둘 다 obs/est이고 평균 속도 ≤ ballMaxSpeed면 위치·반경 보간(상태는 약한 쪽), 아니면 가까운 행(같으면 앞).
// #64 통합(A+B) 자료의 점 출처
const VIA_KO = {A: 'A', B: 'B', AB: '둘 다(A·B)', T: '앞뒤 관측으로 채움(#68)'};

export const BALL_WHY = {hold: '가까운 선수에게 붙여 옮김(#68)', pass: '선수에서 다음 관측까지 직선(#68)', lin: '앞뒤 관측 사이 직선(#68)', occluded: '가려짐', gap: '검출 공백', sus: '경기장 보정 의심 구간', cut: '카메라 전환', timeout: '2초 넘게 못 찾음', no_velocity: '움직임을 알 수 없음',
  deflect: '굴절·다른 선수 터치 의심', unsupported: '앞뒤 관측이 불확실', out: '경기장 밖으로 나감', lost: '검출 없음'};
export function ballTrackIndex(doc) {
  const rows = new Map(), keys = [];
  for (const r of doc?.rows || []) { rows.set(r[0], r); keys.push(r[0]); }
  keys.sort((a, b) => a - b);
  return {keys, rows, r0: doc?.params?.R0 ?? 2.5};
}
function rowObj(r) {
  if (r[1] === 2) return {k: 'bu', why: r[5]};
  if (r[1] === 1) return {k: 'b', X: r[2], Y: r[3], conf: 'est', r: r[4], why: r[5]};
  return {k: 'b', X: r[2], Y: r[3], conf: (r[6] ?? 1) < 0.3 ? 'low' : 'obs', src: r[5]};
}
export function trackBallAt(ix, frame, opt = MOTION) {
  if (!ix || !ix.keys.length) return null;
  const ex = ix.rows.get(frame);
  if (ex) return rowObj(ex);
  let lo = 0, hi = ix.keys.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (ix.keys[m] < frame) lo = m + 1; else hi = m; }
  if (lo === 0 || lo >= ix.keys.length) return null;
  const ia = ix.keys[lo - 1], ib = ix.keys[lo];
  if (ib - ia > 10) return null;
  const a = rowObj(ix.rows.get(ia)), b = rowObj(ix.rows.get(ib));
  if (a.k === 'b' && b.k === 'b' && Math.hypot(b.X - a.X, b.Y - a.Y) / ((ib - ia) / FPS) <= opt.ballMaxSpeed) {
    const w = (frame - ia) / (ib - ia), est = a.conf === 'est' || b.conf === 'est';
    const o = {k: 'b', X: a.X + (b.X - a.X) * w, Y: a.Y + (b.Y - a.Y) * w, conf: est ? 'est' : (a.conf === 'low' || b.conf === 'low' ? 'low' : 'obs'),
        why: b.why || a.why, ...(est ? {} : {src: a.src ?? b.src})};
    if (est) o.r = Math.max(ix.r0, (a.r || 0) + ((b.r || 0) - (a.r || 0)) * w);
    return o;
  }
  return frame - ia <= ib - frame ? a : b;
}

export function motionObjects(frameAt, frame, f, opt = MOTION, ballTrack = null) {
  const out = [];
  const here = new Map(f.o.filter(o => o.k === 'p').map(o => [o.key, o]));
  for (const o of here.values()) {
    const [X, Y] = smoothPerson(frameAt, frame, f, o, opt);
    out.push({...o, X, Y, obsX: o.X, obsY: o.Y});
  }
  // 끊긴 선수: 같은 run 안에서 앞뒤 관측 사이(공백 ≤ personGap)를 표시 위치로 선형 보간
  const back = new Map();
  for (let j = 1; j <= opt.personGap; j++) {
    const g = frameAt(frame - j);
    if (!g || !!g.sus !== !!f.sus) break;
    for (const o of g.o) if (o.k === 'p' && !here.has(o.key) && !back.has(o.key)) back.set(o.key, [frame - j, o, g]);
  }
  for (let j = 1; j <= opt.personGap && back.size; j++) {
    const g = frameAt(frame + j);
    if (!g || !!g.sus !== !!f.sus) break;
    for (const o of g.o) {
      const b = o.k === 'p' && back.get(o.key);
      if (!b) continue;
      back.delete(o.key);
      if (frame + j - b[0] - 1 > opt.personGap) continue;
      const [ax, ay] = smoothPerson(frameAt, b[0], b[2], b[1], opt), [bx, by] = smoothPerson(frameAt, frame + j, g, o, opt);
      // 사람 속도 상한: 앞뒤 표시 위치 거리가 bridgeSpeed(m/s) × 공백 시간 + bridgeSlack(m, 관측 잡음 여유)을 넘으면
      // ID 바뀜·좌표 계단으로 보고 잇지 않는다
      // 상한을 넘으면 미끄러지게 잇지 않고 직전 표시 위치에 '추정'(점선)으로 멈춰 둔다(점이 사라지지 않게). 공백이 끝나면 새 위치로 넘어간다.
      if (Math.hypot(bx - ax, by - ay) > opt.bridgeSpeed * (frame + j - b[0]) / FPS + opt.bridgeSlack) { out.push({...b[1], X: ax, Y: ay, held: 'est', stay: true}); continue; }
      const t = (frame - b[0]) / (frame + j - b[0]);
      out.push({...b[1], X: ax + (bx - ax) * t, Y: ay + (by - ay) * t, held: 'est'});
    }
  }
  // 공
  if (ballTrack) {   // #22: 추적 자료가 있으면 실측/추정/위치 불명을 그대로 쓴다(없는 시각은 아래 기존 규칙)
    const t = trackBallAt(ballTrack, frame, opt);
    if (t) { out.push(t); return out; }
  }
  const ball = f.o.find(o => o.k === 'b');
  if (ball) { out.push(ball); return out; }
  let prev = null, pj = 0;
  for (let j = 1; j <= opt.ballGap; j++) {
    const g = frameAt(frame - j);
    if (!g || !!g.sus !== !!f.sus) break;
    const o = g.o.find(x => x.k === 'b'); if (o) { prev = o; pj = j; break; }
  }
  if (!prev) return out;
  let next = null, nj = 0;
  for (let j = 1; j + pj <= opt.ballGap; j++) {
    const g = frameAt(frame + j);
    if (!g || !!g.sus !== !!f.sus) break;
    const o = g.o.find(x => x.k === 'b'); if (o) { next = o; nj = j; break; }
  }
  const span = pj + nj;
  if (next && Math.hypot(next.X - prev.X, next.Y - prev.Y) / (span / FPS) <= opt.ballMaxSpeed) {
    const t = pj / span;
    out.push({...prev, X: prev.X + (next.X - prev.X) * t, Y: prev.Y + (next.Y - prev.Y) * t,
      conf: prev.conf === 'low' || next.conf === 'low' ? 'low' : prev.conf, held: span <= 5 ? 'sample' : 'interp'});
  } else if (pj <= 4) out.push({...prev, held: 'stay'});                 // 잇지 않음(다음 샘플 없음·너무 멂): 직전 위치에 잠깐 머무름
  else if (next) out.push({...prev, held: 'stay', gap: true});            // 샘플이 빠진 공백 + 잇지 않음: 직전 위치 유지
  return out;
}

export function createFieldView({video, pitch, warnText = null, statusEl, warnEl, getQuarter, getMode, getViewMode, getTeams, dimsForm = null,
    base = '/app/auto-v5/', teamsBase = '/app/auto/', speedToggleEl = null, speedPanel = null, ballTrackToggleEl = null, ballTrackFtToggleEl = null,
    getSelected = null, getView = null}) {
  // #22 공 추적(실험, 기본 꺼짐): 켜면 balltrack-qN.json으로 실측/추정/위치 불명을 보이고, 끄면 기존 B2t 공 표시 그대로
  let ballTrackOn = false;
  if (ballTrackToggleEl) ballTrackToggleEl.checked = false;
  // #25 학습 검출기(실험, 기본 꺼짐): 켜면 공 추적을 balltrack-ft-qN.json(예측 영역 안 재탐색 + 영역 밖 새 관측, 4단계)으로 보인다. 표시 규칙은 #22와 같다
  let ballTrackFt = false;
  if (ballTrackFtToggleEl) ballTrackFtToggleEl.checked = false;
  let speedOn = false; const speedDocs = new Map();   // 쿼터 → 속도 자료(기본 꺼짐, 켤 때만 불러옴)
  if (speedToggleEl) speedToggleEl.checked = false;
  // 작전판은 경기장 전체 위 위치만 보인다. 늘 켠다(저장값은 지우지 않아 예전 자료와 호환).
  let enabled = true, doc = null, teamsDoc = null, lastKey = '', index = null, staticDrawn = false;
  const docs = new Map(), loading = new Set(), teamsDocs = new Map(), ballTracks = new Map();   // ballTracks: 쿼터 → #22 공 추적 색인(없으면 null)   // 파일 → 자료(현재·다음 파일만, 최근 4개), 쿼터 → 팀 자료
  // #29 경기장 좌표는 늘 켜짐(켜고 끄는 칸 없음)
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
  function ballTrackFor(q, ft = false) {   // #22 공 추적 자료(쿼터마다 한 번, #25 학습 검출 자료는 따로). 파일이 없으면 기존 공 표시 규칙을 쓴다
    const key = ft ? `ft${q}` : q, file = ft ? `balltrack-ft-q${q}.json` : `balltrack-q${q}.json`;
    if (!ballTracks.has(key)) {
      ballTracks.set(key, null);
      fetch(base + file).then(r => r.ok ? r.json() : null).then(t => { if (t) {
        ballTracks.set(key, ballTrackIndex(t));
        render(true);
      } }).catch(() => {});
    }
    return ballTracks.get(key);
  }
  function teamsFor(q) {   // 쿼터별 팀 자료(예전에는 1Q 자료만 읽어 2Q 이후 팀 색이 틀렸다)
    if (!teamsDocs.has(q)) { teamsDocs.set(q, null); fetch(teamsBase + `teams-q${q}.json`).then(r => r.ok ? r.json() : null).then(t => { teamsDocs.set(q, t); render(true); }).catch(() => {}); }
    return teamsDocs.get(q);
  }

  function drawStatic() {
    if (!doc) return;
    const d = doc.dims_assumed;
    svg.replaceChildren(...pitchLines(d).map(pts => {
      const pl = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
      pl.setAttribute('points', pts.map(p => p.join(',')).join(' '));
      pl.classList.add('field-line');
      return pl;
    }));
    const view = document.createElementNS('http://www.w3.org/2000/svg', 'polygon'); view.classList.add('field-view'); svg.append(view);
    if (doc.camera_b) {   // #65 통합 자료: 두 번째 카메라(B)의 시야와 자리
      const vb = document.createElementNS('http://www.w3.org/2000/svg', 'polygon'); vb.classList.add('field-view', 'field-view-b'); svg.append(vb);
      const [bu, bv] = toBoard(doc.camera_b.X, doc.camera_b.Y, d), bx = bu * 100, by = Math.min(99, bv * 100);
      const cb = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
      cb.setAttribute('points', `${bx},${by - 1.8} ${bx - 1.4},${by + 1.4} ${bx + 1.4},${by + 1.4}`); cb.classList.add('field-camera', 'field-camera-b'); svg.append(cb);
    }
    const [cu, cv] = toBoard(doc.camera.X, doc.camera.Y, d);
    const fan = document.createElementNS('http://www.w3.org/2000/svg', 'polyline'); fan.classList.add('field-fan'); svg.append(fan);
    const cam = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    const x = cu * 100, y = Math.min(99, cv * 100);
    cam.setAttribute('points', `${x},${y - 1.8} ${x - 1.4},${y + 1.4} ${x + 1.4},${y + 1.4}`); cam.classList.add('field-camera'); svg.append(cam);
    if (dimsForm) dimsForm.render(d);
  }

  function render(force = false, frameOverride = null) {
    const q = getQuarter(), frame = frameOverride ?? frameIndexAt(video.currentTime || 0);
    teamsDoc = teamsFor(q);
    const bt = ballTrackOn ? ballTrackFor(q, ballTrackFt) : null;
    for (const el of document.querySelectorAll('.ball-track-legend')) el.hidden = !ballTrackOn;
    for (const el of document.querySelectorAll('.ball-track-ft-legend')) el.hidden = !(ballTrackOn && ballTrackFt);
    const key = `${!!bt}|${ballTrackFt}|${speedOn}|${speedDocs.size}|${enabled}|${q}|${frame}|${getMode()}|${getViewMode()}|${docs.size}|${!!index}|${!!teamsDoc}|${JSON.stringify(getTeams()?.settings || {})}|${Object.keys(getTeams()?.fixes || {}).length}|${getSelected?.() ?? ''}|${getView?.() ?? ''}`;
    if (!force && key === lastKey) return;
    lastKey = key;
    pitch.dataset.frame = frame;   // #40: 작전판이 지금 그린 원본 프레임(링크 재생 동기화 점검용)
    renderSpeedPanel(q);
    const got = enabled ? docFor(q, frame) : null, cur = got === GAP ? null : got;
    const f = cur ? frameOfField(cur, frame) : null;
    const on = !!(enabled && f && getMode() !== 'tactics' && getViewMode() !== '3d');
    pitch.classList.toggle('field-on', on);
    pitch.closest('.board-panel')?.classList.toggle('field-active', on);   // #27 P1-5: 범례는 켜진 층 항목만
    svg.style.display = on ? '' : 'none'; layer.hidden = !on; warnEl.hidden = !enabled;
    warnEl.textContent = warnText ?? FIELD_WARNING;   // #36: 서비스 모드는 한 줄, 전문은 개발 모드
    statusEl.textContent = fieldStatus({enabled, quarter: q, frame, doc: cur || doc, f, index, loaded: !!cur || got === GAP});
    if (!on) { layer.replaceChildren(); return; }
    const d = doc.dims_assumed;
    const vpoly = svg.querySelector('.field-view');
    const camA = [doc.camera.X, doc.camera.Y];
    const visA = clipToPitch(frontView(camA, f.v || []), d, 1);   // 시야: 카메라 뒤로 뒤집힌 점(지평선 너머)을 빼고 경기장(+1m)에서 자름
    const P = ([X, Y]) => toBoard(X, Y, d).map(v => (v * 100).toFixed(2)).join(',');
    vpoly.setAttribute('points', visA.map(P).join(' '));
    // #65: 통합 자료는 두 카메라 시야를 함께 그리고, 크게 보는 영상 쪽을 진하게·부채꼴 선으로 보인다(B 카메라 미확정 프레임 vbu는 '대략'으로 점선만)
    const bpoly = svg.querySelector('.field-view-b'), bigB = !!bpoly && getView?.() === 'b';
    const camB = bpoly ? [doc.camera_b.X, doc.camera_b.Y] : null, visB = bpoly ? clipToPitch(frontView(camB, f.vb || []), d, 1) : [];
    if (bpoly) {
      bpoly.setAttribute('points', visB.map(P).join(' '));
      vpoly.classList.toggle('field-view-dim', bigB); bpoly.classList.toggle('field-view-dim', !bigB); bpoly.classList.toggle('field-view-rough', !!f.vbu);
      svg.querySelector('.field-camera-b').classList.toggle('field-camera-dim', !bigB);
      svg.querySelector('.field-camera:not(.field-camera-b)').classList.toggle('field-camera-dim', bigB);
    }
    const camXY = bigB ? camB : camA, vis = bigB ? visB : visA;
    const ends = fanEnds(camXY, vis, 0.5);   // 먼 쪽 꼭짓점 기준: 선이 시야의 먼 쪽 양 끝을 지난다
    svg.querySelector('.field-fan').setAttribute('points', ends.length ? [rayExit(camXY, ends[0], d, 1), camXY, rayExit(camXY, ends[1], d, 1)].map(P).join(' ') : '');
    const ts = getTeams(), ours = ts?.settings?.ours ?? null;
    const frameAt = i => { const g = docFor(q, i); return g && g !== GAP ? frameOfField(g, i) : null; };
    const objs = motionObjects(frameAt, frame, f, MOTION, bt);
    const unknownBall = objs.find(o => o.k === 'bu');
    const extra = [];
    if (bigB && (!visB.length || f.vbu)) {   // B를 크게 보는데 B 카메라 방향이 없거나 미확정인 시각: 알린다
      const n = document.createElement('span'); n.className = 'ball-unknown-note view-b-note';
      n.textContent = f.b === 'none' ? 'B 영상이 이 시각을 덮지 않음' : visB.length ? 'B 시야 대략(카메라 방향 미확정) · 이 시각 점은 A만' : 'B 카메라 방향 불명 · B 시야 표시 없음'; extra.push(n);
    }
    if (unknownBall) {   // 위치 불명: 공을 그리지 않고 상태 문구만
      const n = document.createElement('span'); n.className = 'ball-unknown-note';
      n.textContent = `공 위치 불명 · ${BALL_WHY[unknownBall.why] || unknownBall.why}`; extra.push(n);
    }
    for (const o of objs) if (o.k === 'b' && o.conf === 'est' && o.r > 0) {   // 추정 범위 원(반경 m → 판 비율)
      const [u, v] = toBoard(o.X, o.Y, d), ring = document.createElement('span');
      ring.className = 'ball-range'; ring.style.left = `${u * 100}%`; ring.style.top = `${v * 100}%`;
      ring.style.width = `${(2 * o.r / d.length) * 100}%`; ring.style.height = `${(2 * o.r / d.width) * 100}%`; extra.push(ring);
    }
    layer.replaceChildren(...extra, ...objs.filter(o => o.k !== 'bu' && o.X > -8 && o.X < d.length + 8 && Math.abs(o.Y) < d.width / 2 + 8).map(o => {
      const el = document.createElement('span');
      const [u, v] = toBoard(o.X, o.Y, d);
      el.style.left = `${u * 100}%`; el.style.top = `${v * 100}%`;
      if (o.k === 'b' && o.conf === 'est') {
        el.className = 'auto-marker ball field-marker ball-est';
        el.title = `공 추정${o.via === 'T' ? '' : '(#22)'} · 범위 반경 ${o.r.toFixed(1)}m · ${BALL_WHY[o.why] || o.why || ''} · 앞뒤 실측 공으로 낸 위치(검출 아님)`;
      }
      else if (o.k === 'b' && bt && o.src !== undefined) {
        el.className = `auto-marker ball field-marker ball-obs${o.conf === 'low' ? ' low' : ''}`;
        el.title = `공 실측(#22 추적${o.conf === 'low' ? ' · 낮은 점수 후보' : ''}${String(o.src).startsWith('E') ? ' · 확대 재탐색으로 찾음' : ''}${o.src === 'ft' ? ' · 학습 검출기가 예측 영역 안에서 다시 찾음(#25)' : ''}${o.src === 'ftnew' ? ' · 학습 검출기 새 관측(예측 영역 밖, 경기장 안·앞뒤 0.2초 연속, #25)' : ''})`;
        if (o.src === 'ftnew') el.classList.add('ftnew');
      }
      else if (o.k === 'b') {
        el.className = `auto-marker ball field-marker${o.conf === 'low' ? ' low' : ''}${o.held === 'interp' || o.gap ? ' interp' : ''}`;
        el.title = `공(B2t${o.conf === 'low' ? ' · 낮은 신뢰' : ' · 관측'}${o.held === 'sample' ? ' · 표시: 0.2초 샘플 사이를 앞뒤 샘플로 이음' : ''}${o.held === 'interp' ? ' · 추정: 샘플이 빠진 짧은 공백을 앞뒤 샘플로 이음' : ''}${o.held === 'stay' ? ' · 표시: 직전 샘플 위치에 머무름(다음 샘플이 없거나 너무 멀어 다른 공일 수 있어 잇지 않음)' : ''}, 지면 가정 · 공중이면 틀림)`;
        if (o.via) { el.classList.add('via-' + o.via.toLowerCase()); el.title += ` · 출처 ${VIA_KO[o.via] ?? o.via}`; }   // #64 통합 자료(v5i)
      }
      else {
        const t = teamOf({k: 'p', id: o.id}, {doc: {data_version: 'auto-board-v4'}, seg: {coord_seg: +o.key.split(':')[0]}, teamsDoc, fixes: ts?.fixes || {}, frame});
        el.className = `auto-marker person field-marker team team-${t?.team || 'unknown'}${t?.src === 'manual' ? ' team-manual' : ''}`;
        el.dataset.key = o.key;   // #34 작전판 표식 선택: 영상 선수 표시와 같은 추적 키
        const selK = getSelected?.(); if (selK) el.classList.add(selK === o.key ? 'pl-board-sel' : 'pl-board-dim');
        el.title = `경기장 좌표(실험) ${o.est ? '추정' : '관측'} X ${(o.obsX ?? o.X).toFixed(1)}m · Y ${(o.obsY ?? o.Y).toFixed(1)}m(${dimsLabel(doc)}) · 추적 ${o.id ?? o.key} · 팀 ${t?.team || '불명'}${ours ? '' : ''}`;
        if (speedOn) { const sp = speedAt(speedDocs.get(q), o.key, frame); el.title += speedTitle(sp); }
        if (o.held === 'est') {
          el.classList.add('est');
          el.title += o.stay ? ' · 추정: 검출이 끊긴 동안 직전 위치에 멈춰 표시(다음 관측이 사람 속도로 닿을 수 없을 만큼 멀어 잇지 않음 — ID 바뀜·좌표 튐 가능)' : ' · 추정: 검출이 1–10프레임 끊긴 동안 앞뒤 관측 사이를 이어 표시';
        }
        else if (o.est) { el.classList.add('est'); el.title += ' · 추정: 추적이 끊긴 사이를 앞뒤 관측으로 이어 채움(#68, 검출 아님)'; }
        else if (o.obsX != null) el.title += ' · 표시 위치는 앞뒤 관측으로 떨림을 줄인 값(자료·속도 계산은 관측 그대로)';
        if (o.via) { el.classList.add('via-' + o.via.toLowerCase()); el.title += ` · 출처 ${VIA_KO[o.via] ?? o.via}`; }   // #64 통합 자료(v5i)
        if (o.adj === 'far_depth') { el.classList.add('field-adj'); el.title += ` · 먼 쪽 위치 보정(원래 Y ${o.raw[1].toFixed(1)}m: 지평선 근처 깊이 오차로 먼 터치라인 밖에 찍혀 카메라 방향으로 당김)`; }
      }
      if (f.sus) el.classList.add('field-sus');
      return el;
    }));
  }
  function renderSpeedPanel(q) {
    if (!speedPanel) return;
    speedPanel.hidden = !(speedOn && enabled);
    if (speedPanel.hidden) return;
    if (!speedDocs.has(q)) { speedDocs.set(q, null); fetch(base + `speed-q${q}.json`).then(r => r.ok ? r.json() : null).then(d => { speedDocs.set(q, d); render(true); }).catch(() => {}); }
    const sm = speedSummary(speedDocs.get(q));
    if (!sm) { speedPanel.textContent = '속도 자료를 불러오는 중이거나 없습니다'; return; }
    const row = cells => `<tr>${cells.map(c => `<td>${c}</td>`).join('')}</tr>`;
    // #34 N3(#32 검토): 390에서 머리글이 2–3줄로 접히고 설명이 7–8줄이던 것 → 머리글은 짧게, 설명·한계는 접어 둔다(내용은 그대로)
    speedPanel.innerHTML = `<strong>속도·이동거리 ${q}Q (근사·자동 추정)</strong><details class="speed-note"><summary>읽는 법·한계</summary><span class="team-note">거리* = 보정 의심(흐림) 프레임 제외, 먼 쪽 걸음 ${sm.farPct ?? '?'}% 포함(과대 가능) · 거리+흐림 = 흐림 포함 · ${SPEED_NOTE} · 걸러진 걸음 ${sm.filteredPct}%</span></details>`
      + `<table class="speed-table"><thead><tr><th>팀</th><th>ID 수</th><th>거리*</th><th>보인 시간</th><th>거리+흐림</th></tr></thead><tbody>${sm.teams.map(r => row([r.team, r.ids, `${(r.m / 1000).toFixed(2)} km`, `${Math.round(r.s / 60)}분`, `${(r.allM / 1000).toFixed(2)} km`])).join('')}</tbody></table>`
      + `<table class="speed-table"><thead><tr><th>추적 ID</th><th>팀</th><th>거리(먼 쪽 포함)</th><th>보인 시간</th></tr></thead><tbody>${sm.ids.map(r => row([r.key, r.team, `${Math.round(r.m)} m${r.farPct ? ` (먼 쪽 ${r.farPct}%)` : ''}`, `${Math.round(r.s)} 초`])).join('')}</tbody></table>`
      + `<details class="speed-max"${maxOpen ? ' open' : ''}><summary>최고 속도(1초) 보기 · 참고, 과대 가능</summary><table class="speed-table"><thead><tr><th>추적 ID</th><th>최고(1초 · 참고, 과대 가능)</th></tr></thead><tbody>${sm.ids.map(r => row([r.key, r.max ? `${r.max} km/h` : '—'])).join('')}</tbody></table></details>`;
    speedPanel.querySelector('details.speed-max')?.addEventListener('toggle', e => { maxOpen = e.target.open; });
  }
  let maxOpen = false;   // 최고 속도 열은 기본 접힘
  function tick(now, meta) { render(false, presentedFrame(meta)); video.requestVideoFrameCallback(tick); }
  speedToggleEl?.addEventListener('change', () => { speedOn = speedToggleEl.checked; render(true); });
  ballTrackToggleEl?.addEventListener('change', () => {
    ballTrackOn = ballTrackToggleEl.checked;
    if (!ballTrackOn && ballTrackFtToggleEl) ballTrackFt = ballTrackFtToggleEl.checked = false;   // 학습 검출은 공 추적 위에만 얹는다
    render(true);
  });
  ballTrackFtToggleEl?.addEventListener('change', () => {
    ballTrackFt = ballTrackFtToggleEl.checked;
    if (ballTrackFt && ballTrackToggleEl && !ballTrackOn) ballTrackOn = ballTrackToggleEl.checked = true;   // 켜면 공 추적도 함께 켠다
    render(true);
  });
  video.addEventListener('seeked', () => render());
  video.addEventListener('timeupdate', () => { if (video.paused) render(); });
  if ('requestVideoFrameCallback' in video) video.requestVideoFrameCallback(tick);
  // #34 작전판 표식 선택: 누른 점에서 가장 가까운 사람 표식(반경 radius px 안)의 추적 키, 없으면 null
  function pickPerson(cx, cy, radius = 16) {
    if (layer.hidden) return null;
    let best = null, bd = radius;
    for (const m of layer.querySelectorAll('.auto-marker.person[data-key]')) {
      const r = m.getBoundingClientRect(); if (!r.width) continue;   // #44 2회차: 숨긴 심판·기타 표식은 고르지 않는다
      const d = Math.hypot(r.left + r.width / 2 - cx, r.top + r.height / 2 - cy);
      if (d <= bd) { bd = d; best = m.dataset.key; }
    }
    return best;
  }
  return {refresh() { render(true); }, doc: () => doc, pickPerson};
}

// ---- 속도·이동거리(추적 ID 단위, 근사·자동 추정; analysis/speed_stats.py 결과 speed-qN.json) ----
export const SPEED_NOTE = '추적 ID 단위(같은 선수도 추적이 끊기면 ID가 나뉨) · 근사·자동 추정 · 관측 프레임만 · 1초 평활 · 36 km/h 초과 걸음 제외 · 기본 집계는 보정 의심(흐림) 프레임 제외 · 화면에 보인 시간만 계산(경기 전체 이동거리 아님) · 좌표 튐(기준 화면 전환·여러 선수 동시 흐름)·상자 키 급변(ID 섞임) 걸음 제외 · 평균·최고·스프린트는 카메라에서 30m 안 걸음만(먼 쪽은 깊이 오차로 과대) · 최고 속도·스프린트는 참고값(과대 가능)';
// key의 0.2초 걸음 [frame, km/h, sus, far] 중 frame에 가장 가까운 값(±5프레임 안). 없으면 null.
export function speedAt(sdoc, key, frame) {
  const a = sdoc?.speed?.[key]; if (!a || !a.length) return null;
  let lo = 0, hi = a.length - 1;
  while (lo < hi) { const m = (lo + hi) >> 1; if (a[m][0] < frame) lo = m + 1; else hi = m; }
  const c = [a[lo], a[lo - 1]].filter(Boolean).sort((x, y) => Math.abs(x[0] - frame) - Math.abs(y[0] - frame))[0];
  return Math.abs(c[0] - frame) <= 5 ? {kmh: c[1], sus: !!c[2], far: !!c[3]} : null;
}
// 요약 표 행: 기본 집계(clean) 거리순 상위 n개 ID와 팀 합계.
// 점 설명 속도 문구. 먼 쪽(카메라에서 30m 초과) 걸음은 숫자를 보이지 않는다(깊이 오차로 과대).
export function speedTitle(sp) {
  if (!sp) return ' · 속도 없음(이 시각 걸음 없음)';
  if (sp.far) return ' · 먼 쪽: 속도 생략(카메라에서 멀어 깊이 오차로 과대)';
  return ` · 속도 약 ${sp.kmh.toFixed(1)} km/h(근사·자동 추정, 추적 ID 단위${sp.sus ? ', 보정 의심' : ''})`;
}
export function speedSummary(sdoc, n = 12) {
  if (!sdoc) return null;
  const pct = (far, all) => (all > 0 && far != null ? Math.round(100 * far / all) : null);
  const ids = Object.entries(sdoc.ids).map(([key, v]) => ({key, team: v.team, m: v.clean.distance_m, s: v.clean.time_s, max: v.clean.max_kmh_1s,
      allM: v.all.distance_m, farPct: pct(v.clean.far_distance_m, v.clean.distance_m)}))
    .filter(r => r.s > 0).sort((x, y) => y.m - x.m).slice(0, n);
  const teams = Object.entries(sdoc.team_totals).map(([team, v]) => ({team, ids: v.clean.ids, m: v.clean.distance_m, s: v.clean.time_s, allM: v.all.distance_m}));
  const tot = Object.values(sdoc.team_totals).map(v => v.clean);
  return {ids, teams, filteredPct: sdoc.stats.filtered_pct, farPct: pct(tot.reduce((a, t) => a + (t.far_distance_m ?? 0), 0), tot.reduce((a, t) => a + t.distance_m, 0))};
}

// ---- 최소형 재보정(수동 대응점) ----
// 기준점 경기장 좌표(자료의 치수: v5.2부터 사용자 제공 대략값). 오른쪽 골 = 1Q 179초 장면의 골(X=0), 왼쪽 골 = X=length(대칭 가정). Y+ = 카메라 쪽.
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
export const CALIB_HELP = '재보정: 일시정지한 화면에서 기준점을 골라 영상 위를 클릭합니다. 4점 이상(권장 5–6점, 약 30–60초). 서로 멀리 떨어진 점일수록 좋고, 한 직선 위의 점만으로는 안 됩니다.';
