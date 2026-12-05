// #26 코치 지시(영상 위 그리기) 계산: 화면 없이 시험할 수 있는 부분. 설계 docs/design/telestrator-26.md.
// 선수 자료는 player_core.indexPlayers 결과(ix). 좌표: 지면 m(표본 열 8·9) ↔ 영상 px(1280×720)는 프레임별 h.
import {FPS, sampleAt, hAt, susAt, applyH} from './player_core.mjs';

export const COACH_COLOR = '#FFD166';
export const SPANS = [3, 5, 8, 10];          // 표시 구간 고르기(초)
export const DEFAULT_SPAN = 5;
export const GAP_FRAMES = 15;                // 관측 점 사이가 0.6초 넘게 비면 '가림 추정'(성긴 점선)
export const REACH_M = 3;                    // 화살표 끝 3 m 안에 들어오면 도달
export const ATTACH_M = 5, ATTACH_SEC = 4;   // 이어 붙일 후보: 끊긴 곳 반경 5 m, 끊긴 뒤 4초 안에 시작한 추적(1Q 측정: 2초면 끊김의 47%, 4초면 55%에 후보)

// 지면 → 영상 px의 역변환(영상 px → 지면 m). 3×3 역행렬
export function invH(h) {
  const [a, b, c, d, e, f, g, i, j] = h;
  const A = e * j - f * i, B = -(d * j - f * g), C = d * i - e * g;
  const det = a * A + b * B + c * C;
  if (!det) return null;
  return [A / det, -(b * j - c * i) / det, (b * f - c * e) / det, B / det, (a * j - c * g) / det, -(a * f - c * d) / det, C / det, -(a * i - b * g) / det, (a * e - b * d) / det];
}
export const toGround = (h, x, y) => { const k = invH(h); return k ? applyH(k, x, y) : null; };
// 화살표 점으로 받는 지면 범위(m): 경기장(약 X 0–100, Y ±28) 둘레 여유. 지평선 근처·밖을 누르면 수백 m로 튀므로 받지 않는다
export const onPitch = g => !!g && Number.isFinite(g[0]) && Number.isFinite(g[1]) && g[0] >= -10 && g[0] <= 110 && g[1] >= -40 && g[1] <= 40;

// 지시가 이 시각에 보이는가(표시 구간 안)
export const activeAt = (note, t) => t >= note.t0 - 1e-6 && t <= note.t1 + 1e-6;
export const notesAt = (notes, t) => (notes || []).filter(n => activeAt(n, t));

// 시각 t에 따라가는 추적 키(이어 붙인 목록에서 from ≤ t인 마지막)
export function followKeyAt(note, t) {
  let k = null;
  for (const f of note.follow || []) if (f.from <= t + 1e-6) k = f.key;
  return k;
}
const trackOf = (ix, key) => ix?.byKey?.get(key) || ix?.tracks.find(x => x.key === key) || null;
export function withKeys(ix) { if (ix && !ix.byKey) ix.byKey = new Map(ix.tracks.map(t => [t.key, t])); return ix; }

// #53 같은 묶음 다음 추적으로 자동 넘어가기(ix.next가 있을 때만). 손 이음이 앞서고 autoSkip에 든 키로는 넘어가지 않는다. 저장하지 않고 그릴 때마다 계산한다
export function effectiveFollow(note, ix) {
  const segs = note.follow || [];
  if (!ix?.next || !segs.length) return segs;
  const skip = new Set(note.autoSkip || []), out = [];
  segs.forEach((seg, i) => {
    out.push(seg);
    const until = i + 1 < segs.length ? segs[i + 1].from : note.t1;
    let k = seg.key, last = seg.from;
    for (const seen = new Set([k]); ;) {
      const nx = ix.next.get(k), t = nx && !skip.has(nx) && !seen.has(nx) && trackOf(ix, nx);
      if (!t) break;
      const from = +(t.start / FPS).toFixed(2);
      if (from <= last + 1e-6 || from >= until - 1e-6) break;
      out.push({key: nx, from, auto: true}); seen.add(nx); k = nx; last = from;
    }
  });
  return out;
}
export const withAuto = (note, ix) => ix?.next && !note.draft ? {...note, follow: effectiveFollow(note, ix)} : note;

// 선수 강조 원의 상태: follow(그 추적의 지금 표본) / lost(마지막 관측 표본, 다른 선수로 옮기지 않음) / none
export function followState(note, ix, f) {
  const key = followKeyAt(note, f / FPS);
  if (!key || !ix) return {state: 'none'};
  const t = trackOf(ix, key);
  if (!t) return {state: 'none', key};
  const s = f >= t.start && f <= t.end ? sampleAt(t, f, ix.step) : null;
  if (s) return {state: 'follow', key, s, t};
  const past = t.s.filter(r => r[0] <= f);
  if (!past.length) return {state: 'none', key};
  return {state: 'lost', key, s: past[past.length - 1], t, endFrame: t.end};
}

// 실제 이동(관측) 지면 점: 표시 구간 시작부터 upTo 프레임까지, 이은 추적 순서대로. [[X, Y, 프레임, 구간 번호]]
export function actualPoints(note, ix, upToFrame) {
  if (!ix || !(note.follow || []).length) return [];
  const f0 = Math.round(note.t0 * FPS), f1 = Math.min(Math.round(note.t1 * FPS), upToFrame), out = [];
  const segs = note.follow;
  segs.forEach((seg, i) => {
    const a = Math.max(f0, Math.round(seg.from * FPS)), b = i + 1 < segs.length ? Math.round(segs[i + 1].from * FPS) - 1 : f1;
    const t = trackOf(ix, seg.key); if (!t) return;
    for (const r of t.s) if (r[0] >= a && r[0] <= Math.min(b, f1) && r[8] != null && r[9] != null) out.push([r[8], r[9], r[0], i]);
  });
  return out;
}
// 점을 이음 조각으로: 0.6초 넘게 빈 곳·이음 경계는 '추정'(성긴 점선) 조각
export function pathPieces(pts) {
  const out = [];
  for (let k = 1; k < pts.length; k++) {
    const a = pts[k - 1], b = pts[k], est = b[2] - a[2] > GAP_FRAMES || a[3] !== b[3];
    const last = out[out.length - 1];
    if (last && last.est === est) last.pts.push(b); else out.push({est, pts: [a, b]});
  }
  return out;
}

// 비교 요약(표시 구간 전체 기준). 화살표 = 선수와 연결된 첫 이동 화살표.
// 반환 {kind: 'ok'|'no_link'|'no_obs'|'lost'|'uncertain', arrive, closest, closestAt, reachAt, reachVsEnd}
export function compare(note, ix) {
  const arrow = (note.items || []).find(it => it.kind === 'move' && it.link);
  if (!arrow) return {kind: 'no_link'};
  const f1 = Math.round(note.t1 * FPS), pts = actualPoints(note, ix, f1);
  if (!pts.length) return {kind: 'no_obs'};
  const [EX, EY] = arrow.pts[1], d = p => Math.hypot(p[0] - EX, p[1] - EY);
  let best = pts[0]; for (const p of pts) if (d(p) < d(best)) best = p;
  const reach = pts.find(p => d(p) <= REACH_M);
  const out = {closest: d(best), closestAt: best[2] / FPS - note.t0, reachAt: reach ? reach[2] / FPS - note.t0 : null};
  out.reachVsEnd = reach ? reach[2] / FPS - note.t1 : null;
  const fs = followState(note, ix, f1);
  if (fs.state !== 'follow' || fs.s[8] == null) return {...out, kind: 'lost'};
  out.arrive = Math.hypot(fs.s[8] - EX, fs.s[9] - EY);
  if (susAt(ix, f1)) return {...out, kind: 'uncertain'};
  return {...out, kind: 'ok'};
}
export function compareText(c) {
  const m = v => `${v.toFixed(1)} m`;
  if (c.kind === 'no_link') return '관측 없음 · 선수와 연결된 화살표가 없어 비교하지 않음';
  if (c.kind === 'no_obs') return '관측 없음 · 표시 구간에 실제 위치가 없어 비교하지 않음';
  const reach = c.reachAt == null ? '3 m 안 도달 안 함' : `3 m 안 도달 +${c.reachAt.toFixed(1)}초`;
  if (c.kind === 'uncertain') return `위치 불확실로 m 숨김 · ${reach}`;
  const near = `가장 가까이 ${m(c.closest)} · +${c.closestAt.toFixed(1)}초`;
  if (c.kind === 'lost') return `도착 차이: 추적 끊김으로 계산 못 함 · ${near} · ${reach} (근사)`;
  return `도착 차이 ${m(c.arrive)} · ${near} · ${reach} (근사)`;
}

// 이어 붙일 후보: 끊긴 추적의 마지막 관측 뒤 ATTACH_SEC초 안에 시작한 같은 팀 추적, 시작 위치가 ATTACH_M m 안. 같은 번호(사람 보정·판독)는 앞에.
// idOf(t, f) → {team, number}. 반환 [{key, d, sameNumber}]
export function attachCandidates(ix, lostTrack, idOf) {
  if (!ix || !lostTrack) return [];
  const last = [...lostTrack.s].reverse().find(r => r[8] != null);
  if (!last) return [];
  const me = idOf(lostTrack, last[0]), out = [];
  for (const t of ix.tracks) {
    if (t === lostTrack || t.start <= last[0] || t.start > last[0] + ATTACH_SEC * FPS) continue;
    const first = t.s.find(r => r[8] != null); if (!first) continue;
    const id = idOf(t, t.start);
    const known = x => x === 'team1' || x === 'team2';
    if (known(me.team) && known(id.team) && me.team !== id.team) continue;   // 팀 불명·갈림은 후보에 둔다(색이 애매한 경우가 많다)
    const d = Math.hypot(first[8] - last[8], first[9] - last[9]);
    if (d > ATTACH_M) continue;
    out.push({key: t.key, d, sameNumber: me.number != null && id.number === me.number});
  }
  return out.sort((a, b) => (b.sameNumber - a.sameNumber) || a.d - b.d);
}

// 지면 점을 영상 px로(그 프레임 h). h가 없으면 null
export function project(ix, f, X, Y) { const h = hAt(ix, f); return h ? applyH(h, X, Y) : null; }

// 체크포인트 줄 나누기: 시작 순, 겹치면 아래 줄(최대 maxLanes), 넘치면 overflow
export function layoutNotes(items, maxLanes = 2) {
  const ends = [], placed = [], overflow = [];
  for (const it of [...items].sort((a, b) => a.a - b.a)) {
    let lane = ends.findIndex(e => e <= it.a);
    if (lane < 0 && ends.length < maxLanes) { lane = ends.length; ends.push(0); }
    if (lane < 0) { overflow.push(it); continue; }
    ends[lane] = it.b; placed.push({...it, lane});
  }
  return {placed, overflow, lanes: Math.max(1, ends.length)};
}

// 저장 구간과 겹치는 지시 수(정보 줄 '이 구간 안 지시 N개')
export const notesInRange = (notes, a, b) => (notes || []).filter(n => n.t0 < b && n.t1 > a).length;
