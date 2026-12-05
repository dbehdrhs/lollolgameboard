// #34 영상 위 선수 표시의 계산(화면 없이 시험할 수 있는 부분). 자료: app/auto-v5/players-qN.json(analysis/player_id.py export).
// 표본 열: [프레임, x0, y0, x1, y1, 겹침, 판X, 판Y, 지면X, 지면Y]. 신원은 자료(판독) → 사람 보정 순으로 덮는다. 없는 신원은 만들지 않는다.
import {applyH, groundY} from './topview_core.mjs';

export {applyH};
export const FPS = 25;
export const KEY_PREFIX = 'auto-board-v4|';   // teamFix와 같은 키 꼴
export const OCC_LOW = 0.3;                    // 이 이상 겹치면 가림·경합(저신뢰)
export const RING_M = 0.7;                     // 원근 링 반지름(m)
export const POS_GROUPS = {GK: 'GK', DF: 'DF', LB: 'DF', CB: 'DF', RB: 'DF', LWB: 'DF', RWB: 'DF', MF: 'MF', DM: 'MF', CM: 'MF', AM: 'MF', LM: 'MF', RM: 'MF',
    FW: 'FW', LW: 'FW', RW: 'FW', CF: 'FW', ST: 'FW'};

export function indexPlayers(doc) {
  const tracks = (doc?.tracks || []).map(t => ({...t, s: [...t.s].sort((a, b) => a[0] - b[0])}));
  tracks.sort((a, b) => a.start - b.start);
  return {tracks, h: doc?.h || {}, sus: new Set(doc?.sus_frames || []), step: doc?.sample_every_frames || 5};
}

// #53 추적 잇기(실험): tracklinks-qN.json의 묶음 번호를 붙인 사본과 이음(next: 앞 키 → 뒤 키). 원 ix는 그대로 둔다
// 번호는 number_keys에만 붙인다(6판: 확신 팀이 번호 팀과 다른 추적은 export5가 뺌). 5판 파일(number_keys 없음)은 묶음 전체
export function applyGroups(ix, gdoc) {
  if (!ix || !gdoc) return ix;
  const byKey = new Map();
  for (const g of gdoc.groups || []) if (g.number != null) for (const k of g.number_keys || g.keys) byKey.set(k, g);
  const tracks = ix.tracks.map(t => {
    const g = byKey.get(t.key);
    return g ? {...t, number: g.number, number_source: 'ocr', number_conf: g.number_conf ?? null, number_rule: 'v5-group', status: 'estimated'} : t;
  });
  return {tracks, h: ix.h, sus: ix.sus, step: ix.step, next: new Map(Object.entries(gdoc.next || {}))};
}

const lerp = (a, b, w) => (a == null || b == null) ? (w < 0.5 ? a : b) : a + (b - a) * w;

// 프레임 f의 한 추적 위치(표본 사이는 선형 보간, 표본 간격보다 멀면 없음)
export function sampleAt(t, f, step = 5) {
  if (f < t.start || f > t.end) return null;
  const s = t.s; let lo = 0, hi = s.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (s[m][0] <= f) lo = m; else hi = m - 1; }
  const a = s[lo], b = s[Math.min(s.length - 1, lo + 1)];
  if (a[0] === f || b === a) return a[0] === f ? a.slice() : null;
  if (b[0] - a[0] > step * 2) return f - a[0] <= step ? a.slice() : null;
  const w = (f - a[0]) / (b[0] - a[0]);
  return [f, ...a.slice(1, 5).map((v, k) => v + (b[k + 1] - v) * w), Math.max(a[5], b[5]), lerp(a[6], b[6], w), lerp(a[7], b[7], w), lerp(a[8], b[8], w), lerp(a[9], b[9], w)];
}

// 프레임 f에 보이는 사람들
export function playersAt(ix, f) {
  const out = [];
  for (const t of ix.tracks) {
    if (t.start > f) break;
    if (t.end < f) continue;
    const s = sampleAt(t, f, ix.step);
    if (s) out.push({t, s});
  }
  return out;
}

// 신원: 자료(판독·추정) 위에 사람 보정(같은 추적, fromFrame ≤ f ≤ toFrame, 나중 보정이 우선)
export function identityAt(t, f, fixes = []) {
  let id = {number: t.number ?? null, position: t.position ?? null, team: t.team, status: t.status || 'unconfirmed',
    numberSource: t.number_source || null, numberConf: t.number_conf ?? null, positionSource: t.position_source || null, positionConf: t.position_conf ?? null};
  const key = KEY_PREFIX + t.key;
  const hit = fixes.filter(x => x.key === key && x.fromFrame <= f && f <= x.toFrame).sort((a, b) => a.at - b.at);
  for (const x of hit) {
    if (x.number != null) { id.number = x.number; id.numberSource = 'user'; id.numberConf = null; }
    if (x.position != null) { id.position = x.position; id.positionSource = 'user'; id.positionConf = null; }
    if (x.team) id.team = x.team;
    id.status = 'corrected';
  }
  return id;
}

export function isLow(s, id) { return s[5] >= OCC_LOW || id.status === 'low'; }

// 캡슐 글자(명세: 번호·포지션, 없으면 ?, 상태 글자)
export function capsuleText(id) {
  // #34: 번호와 포지션에 따로 ≈를 단다(영상 판독 번호 '24≈', 관측 추정 포지션 'MF≈'). 사람 보정은 ≈ 없음, 보정이 있으면 앞에 ✎
  const nEst = id.number != null && id.numberSource !== 'user' && (id.numberSource === 'ocr' || id.status === 'estimated');
  const pEst = !!id.position && id.positionSource !== 'user' && (id.positionSource === 'observed' || (id.status === 'estimated' && !id.positionSource));
  const n = id.number != null ? String(id.number) + (nEst ? '≈' : '') : '?';
  const p = id.position ? ' ' + id.position + (pEst ? '≈' : '') : '';
  if (id.status === 'corrected') return '✎' + n + p;
  return (id.number == null && !id.position) ? '?' : n + p;
}

// #44 기본 표시('번호만')의 작은 배지 글자: 번호가 있을 때만(판독 '28≈', 사람 보정 '✎28'), 없으면 null(링만)
export function badgeText(id) {
  if (id.number == null) return null;
  const nEst = id.numberSource !== 'user' && (id.numberSource === 'ocr' || id.status === 'estimated');
  return (id.status === 'corrected' ? '✎' : '') + String(id.number) + (nEst ? '≈' : '');
}

export function homeAway(team, ours) { const home = ours || 'team1'; return team === home ? 'home' : (team === 'team1' || team === 'team2') ? 'away' : null; }

// 필터: 포지션(all/FW/MF/DF/GK) + 팀({home, away}). 포지션 미확정은 'all'에서만 보인다. 선택한 선수는 늘 보인다.
export function passFilter(id, filt, ours, selected = false) {
  if (selected) return true;
  if (filt.pos && filt.pos !== 'all') { if (!id.position || POS_GROUPS[id.position] !== filt.pos) return false; }
  const ha = homeAway(id.team, ours);
  if (ha === 'home' && !filt.home) return false;
  if (ha === 'away' && !filt.away) return false;
  return true;
}


// 발밑 링: 보정 유효(h 있음, sus 아님, 지면 좌표 있음)면 반지름 0.7 m 원을 투영한 다각형, 아니면 박스 폭 타원(가로 0.9배, 세로 0.3배)
export function ringShape(s, h, sus) {
  const fx = (s[1] + s[3]) / 2, fy = s[4], bw = s[3] - s[1];
  if (h && !sus && s[8] != null && s[9] != null) {
    const pts = [];
    for (let k = 0; k < 16; k++) { const a = k / 16 * 2 * Math.PI; pts.push(applyH(h, s[8] + RING_M * Math.cos(a), s[9] + RING_M * Math.sin(a))); }
    const c = applyH(h, s[8], s[9]), dx = fx - c[0], dy = fy - c[1];   // 링 중심을 박스 하단 중앙에 맞춘다(AC2)
    return {kind: 'persp', pts: pts.map(([x, y]) => [x + dx, y + dy]), cx: fx, cy: fy};
  }
  return {kind: 'box', cx: fx, cy: fy, rx: Math.max(6, bw * 0.45), ry: Math.max(3, bw * 0.45 * 0.3)};
}

// 프레임 f의 h(5프레임 표본 중 가장 가까운 것)
export function hAt(ix, f) { const k = Math.round(f / ix.step) * ix.step; return ix.h[String(k)] || null; }
export function susAt(ix, f) { const k = Math.round(f / ix.step) * ix.step; return ix.sus.has(k); }

// 최근 sec초 궤적(같은 추적만, 판 좌표 없음·보정 의심이면 끊김): [[지면X, 지면Y, 프레임, 끊김?], ...]
export function trail(t, f, sec = 3, step = 5) {
  return t.s.filter(r => r[0] <= f && r[0] >= f - sec * FPS && r[8] != null).map(r => [r[8], r[9], r[0]]);
}

// 이동 방향(0.5초, 지면 m/s): 1 m/s 미만이면 null
export function velocity(t, f) {
  const a = sampleAt(t, f - 12), b = sampleAt(t, f);
  if (!a || !b || a[8] == null || b[8] == null) return null;
  const dt = (b[0] - a[0]) / FPS; if (dt <= 0) return null;
  const vx = (b[8] - a[8]) / dt, vy = (b[9] - a[9]) / dt, sp = Math.hypot(vx, vy);
  return sp < 1 ? null : {vx, vy, speed: sp};
}

// 보정 적용 범위: '이후 일괄'이면 지금부터 그 추적 끝까지, 아니면 지금 프레임만
export function fixRange(t, f, forward) { return {fromFrame: f, toFrame: forward ? Math.max(f, t.end) : f}; }

export function fmt(frame) { const s = frame / FPS; const m = Math.floor(s / 60); return `${String(m).padStart(2, '0')}:${(s - m * 60).toFixed(2).padStart(5, '0')}`; }

// #34 누른 점에서 가장 가까운 링 중심(발 접점). 반경 안 후보가 둘 이상이고 거리 차가 작으면 애매(선택지)
// cands: [{key, x, y}] 화면 px. 반환 {pick: key|null, ambiguous: [key...]}
export function pickRing(cands, px, py, radius = 40, margin = 10) {
  const near = cands.map(c => ({key: c.key, d: Math.hypot(c.x - px, c.y - py)})).filter(c => c.d <= radius).sort((a, b) => a.d - b.d);
  if (!near.length) return {pick: null, ambiguous: []};
  const close = near.filter(c => c.d - near[0].d < margin);
  return close.length > 1 ? {pick: null, ambiguous: close.map(c => c.key)} : {pick: near[0].key, ambiguous: []};
}

// #34 보정은 창을 연 쿼터에만 저장한다. 지금 쿼터와 다르면 저장하지 않는다(키는 쿼터마다 다시 매겨진다).
export function buildFix({openQuarter, currentQuarter, trackKey, trackEnd, frame, forward, number = null, position = null, team = null, at}) {
  if (openQuarter !== currentQuarter) return {error: 'quarter_changed'};
  if (number != null && !(Number.isInteger(number) && number >= 0 && number <= 99)) return {error: 'bad_number'};
  if (number == null && !position && !team) return {error: 'empty'};
  const r = fixRange({end: trackEnd}, frame, forward);
  return {quarter: openQuarter, fix: {key: KEY_PREFIX + trackKey, ...r, number, position, team, at}};
}

// #44 영상 위 표시 크기는 화면에 보이는 영상 너비에 비례한다(기준: 전체 화면 1920 너비 = 지금 크기, 최대 1.25배).
// 번호 배지는 영상 너비 LABEL_BADGE_MIN_W 이상에서만 보인다(노트북 전체 화면은 보이고 휴대폰은 숨김).
// 글자는 LABEL_MIN_PX 아래로 줄이지 않는다(읽을 수 있는 최소).
export const LABEL_REF_W = 1920, LABEL_MIN_PX = 9, LABEL_BADGE_MIN_W = 900;
export function labelScale(videoW) {
  const s = Math.max(0, Math.min(1.25, (videoW || 0) / LABEL_REF_W));
  const badgeFont = Math.max(LABEL_MIN_PX, 12 * s), capFont = Math.max(LABEL_MIN_PX, 16 * s);
  return {s, badgeOn: (videoW || 0) >= LABEL_BADGE_MIN_W, badgeFont, capFont, ring: Math.max(1, 2 * s), halo: Math.max(1.8, 3.5 * s)};
}
// 표시 대상(이 브라우저에 기억): 선수(기본 켬)·공(기본 끔). 심판·기타는 main(작전판과 함께)에서 정한다
export function parseTargets(raw) {
  let o = null; try { o = JSON.parse(raw || 'null'); } catch { /* 망가진 값은 기본 */ }
  return {players: o?.players !== false, ball: o?.ball === true};
}
// #22 공 추적 한 점(field_view.trackBallAt 결과, 판 좌표) → 영상 px. 위치 불명·보정 없음이면 null.
// 공 중심을 지면으로 되돌린 자리라 같은 지면→영상 h로 다시 올리면 검출 중심과 맞는다(공중 공도 검출 자리는 맞음)
export function ballPixel(b, h, ym, shift = 0) {
  if (!b || b.k !== 'b' || !h) return null;
  const p = applyH(h, b.X, groundY(b.Y, ym, shift));
  return Number.isFinite(p[0]) && Number.isFinite(p[1]) ? p : null;
}
// #39 기준 '튐': 이 프레임에 가장 가까운 공 추적 행이 앞뒤 실측·추정 행(10프레임 안)과 모두 vmax(40 m/s)를 넘게 떨어져 있으면 튄 점으로 본다(흐리게 그림)
export function ballJump(ix, f, vmax = 40) {
  if (!ix?.keys?.length) return false;
  let lo = 0, hi = ix.keys.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (ix.keys[m] < f) lo = m + 1; else hi = m; }
  const j = lo < ix.keys.length && (lo === 0 || ix.keys[lo] - f <= f - ix.keys[lo - 1]) ? lo : lo - 1;
  const r = ix.rows.get(ix.keys[j]);
  if (!r || r[1] === 2) return false;
  const sp = [];
  for (const k of [j - 1, j + 1]) {
    const o = ix.rows.get(ix.keys[k]);
    if (!o || o[1] === 2 || Math.abs(ix.keys[k] - ix.keys[j]) > 10) continue;
    sp.push(Math.hypot(o[2] - r[2], o[3] - r[3]) / (Math.abs(ix.keys[k] - ix.keys[j]) / FPS));
  }
  return sp.length > 0 && sp.every(v => v > vmax);
}
