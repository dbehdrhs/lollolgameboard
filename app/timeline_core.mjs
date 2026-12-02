// #33 경기 타임라인 판단 로직(설계 docs/design/timeline.md 3절). DOM 없이 테스트할 수 있도록 순수 함수로 둔다.
// 시각은 모두 초. 보기 창 win = {start, end}. 막대 폭 width는 CSS px.

// 보기 단추: 전체 / 2분 / 30초(3.6). 값 = 창 길이(초), null = 쿼터 전체
export const ZOOMS = [{id: 'all', len: null, label: '전체'}, {id: '2m', len: 120, label: '2분'}, {id: '30s', len: 30, label: '30초'}];
export const MIN_RANGE = 0.2;          // 구간 최소 길이(3.4)
export const DRAG_PX = 4;              // 이보다 적게 움직이면 클릭(탐색)으로 본다
export const KEY_STEP = 0.5, KEY_FINE = 0.04;   // 손잡이·막대 ←/→, Shift+←/→(#28)
export const UNKNOWN_MIN = 10;         // 자료 품질 줄: 이 길이(초) 이상인 공 위치 불명 구간만

// 저장 구간 색 6가지(3.5). 저장 자료에는 번호(0–5)만 둔다.
export const RANGE_COLORS = [
  {name: '파랑', hex: '#5B8CFF'}, {name: '보라', hex: '#B084FF'}, {name: '초록', hex: '#5CC46A'},
  {name: '주황', hex: '#FF8C42'}, {name: '빨강', hex: '#E5484D'}, {name: '갈색', hex: '#C08457'},
];
const CIRCLED = ['①', '②', '③', '④', '⑤', '⑥'];
export const rangeGlyph = i => CIRCLED[i] ?? String(i + 1);   // 띠 번호 글자(색만으로 구분하지 않음)

// 장면 태그 첫 글자(핀 안 글자, 3.3)
const TAG_LETTER = {'수비 전환': '전', '공격': '공', '수비': '수', '세트피스': '세', '슈팅': '슛', '기타': '기'};
export const tagLetter = tag => TAG_LETTER[tag] ?? (String(tag || '').trim()[0] || '•');

const clampN = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// 보기 창: 확대하면 center가 가운데 오게, 쿼터 끝을 넘지 않게
export function viewWindow(duration, zoomLen, center = 0) {
  const d = duration > 0 ? duration : 0;
  if (!zoomLen || zoomLen >= d) return {start: 0, end: d};
  const start = clampN(center - zoomLen / 2, 0, d - zoomLen);
  return {start, end: start + zoomLen};
}

// 재생 위치가 창 오른쪽 90%를 넘거나 창 밖이면 다음 쪽으로 넘긴 창을, 아니면 같은 창을 돌려준다(3.6)
export function followWindow(win, t, duration, zoomLen) {
  if (!zoomLen || zoomLen >= duration) return {start: 0, end: duration};
  const len = win.end - win.start;
  if (t >= win.start && t <= win.start + len * 0.9) return win;
  if (t > win.start + len * 0.9 && t <= win.end + len) {   // 오른쪽으로 넘김: 재생 위치가 왼쪽 10%에 오게
    const start = clampN(t - len * 0.1, 0, duration - len);
    return {start, end: start + len};
  }
  return viewWindow(duration, zoomLen, t);   // 멀리 뛰었거나 왼쪽 밖: 가운데로
}

export const timeToX = (t, win, width) => (win.end > win.start ? (t - win.start) / (win.end - win.start) * width : 0);
export function xToTime(x, win, width) {
  if (!(width > 0)) return win.start;
  return clampN(win.start + x / width * (win.end - win.start), win.start, win.end);
}

// 끌어서 만든 구간: 순서를 맞추고 최소 길이를 지킨다
export function dragRange(t0, t1, duration, min = MIN_RANGE) {
  let a = Math.min(t0, t1), b = Math.max(t0, t1);
  a = clampN(a, 0, duration); b = clampN(b, 0, duration);
  if (b - a < min) { if (a + min <= duration) b = a + min; else a = Math.max(0, b - min); }
  return {a: round2(a), b: round2(b)};
}

// 손잡이 하나를 t로: 서로를 넘으면 A와 B를 바꾼다(3.4). edge 'a'|'b'. 결과 edge = 지금 잡고 있는 끝.
export function moveEdge(range, edge, t, duration, min = MIN_RANGE) {
  const other = edge === 'a' ? range.b : range.a;
  const x = clampN(t, 0, duration);
  const swapped = edge === 'a' ? x > other : x < other;
  const nowEdge = swapped ? (edge === 'a' ? 'b' : 'a') : edge;
  let a = Math.min(x, other), b = Math.max(x, other);
  if (b - a < min) {
    if (nowEdge === 'b') { b = a + min; if (b > duration) { b = duration; a = b - min; } }
    else { a = b - min; if (a < 0) { a = 0; b = min; } }
  }
  return {a: round2(a), b: round2(b), edge: nowEdge};
}

// 길이를 두고 위치만 옮긴다(띠 끌기, 띠 ←/→)
export function shiftRange(range, delta, duration) {
  const len = range.b - range.a;
  const a = clampN(range.a + delta, 0, Math.max(0, duration - len));
  return {a: round2(a), b: round2(a + len)};
}
function round2(v) { return Math.round(v * 100) / 100; }

// 장면 핀 묶기(3.3): 창 안의 장면을 시간 순으로, 앞 묶음과 minGap px 미만이면 합친다.
// 결과 [{x, items:[...]}], x = 묶음 첫 항목 위치(묶음이 넓어지지 않게 첫 항목 기준)
export function clusterPins(items, win, width, minGap) {
  const out = [];
  for (const it of [...items].filter(s => s.time >= win.start && s.time <= win.end).sort((p, q) => p.time - q.time)) {
    const x = timeToX(it.time, win, width), last = out[out.length - 1];
    if (last && x - last.x < minGap) last.items.push(it);
    else out.push({x, items: [it]});
  }
  return out;
}

// 저장 구간 줄 나누기(3.5): 겹치면 아래 줄로, 최대 maxLanes줄. 더 겹치면 overflow에 넣는다(+N 표시).
// 입력 순서는 저장 순서. 결과 placed = [{r, lane, index}] (index = 저장 순서 번호), overflow = [{r, index}]
export function layoutLanes(ranges, maxLanes = 3) {
  const ends = [], placed = [], overflow = [];
  const order = ranges.map((r, index) => ({r, index})).sort((p, q) => p.r.a - q.r.a || p.index - q.index);
  for (const it of order) {
    let lane = ends.findIndex(e => e <= it.r.a);
    if (lane < 0 && ends.length < maxLanes) { lane = ends.length; ends.push(0); }
    if (lane < 0) { overflow.push(it); continue; }
    ends[lane] = it.r.b; placed.push({...it, lane});
  }
  return {placed, overflow, lanes: Math.max(1, ends.length)};
}

// 눈금 간격: 창 길이에 맞춰(전체 5분, 2분 보기 10초, 30초 보기 2초)
export function tickStep(len) {
  if (len > 600) return 300;
  if (len > 240) return 60;
  if (len > 60) return 10;
  return 2;
}
export function ticks(win) {
  const step = tickStep(win.end - win.start), out = [];
  for (let t = Math.ceil(win.start / step) * step; t <= win.end + 1e-6; t += step) out.push(t);
  return out;
}

// 자료 품질 줄(사용자 답 3): balltrack 행 [frame, state(0 obs·1 est·2 unknown), ...]에서 minSec 이상 이어진 불명 구간.
// 구간 길이는 표본 행 사이 간격으로 잰 근사값이다(마지막 불명 행 다음 행의 프레임까지).
export function unknownSpans(doc, fps = 25, minSec = UNKNOWN_MIN) {
  const rows = doc?.rows; if (!Array.isArray(rows)) return [];
  const out = []; let start = null;
  for (let i = 0; i < rows.length; i++) {
    const unk = rows[i][1] === 2;
    if (unk && start === null) start = rows[i][0];
    if (!unk && start !== null) { push(start, rows[i][0]); start = null; }
  }
  if (start !== null) push(start, rows[rows.length - 1][0]);
  return out;
  function push(f0, f1) { const a = f0 / fps, b = f1 / fps; if (b - a >= minSec) out.push({a, b}); }
}

// 분·초 짧은 표기(기본 이름용): 61.5 → '01:01'
export const mmss = t => { const s = Math.floor(Math.max(0, t) + 1e-6); return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
export const defaultRangeName = (n, a, b) => `구간 ${n} (${mmss(a)}–${mmss(b)})`;
// 다음 색: 저장 순서대로 돌려 쓴다
export const nextColor = ranges => (ranges?.length || 0) % RANGE_COLORS.length;

// 정보 줄 문구(3.1): '구간 01:00.00–01:08.00 (8.00초) · 반복 켜짐'
export function rangeInfo(ab, format) {
  if (ab.a === null && ab.b === null) return '';
  if (ab.a !== null && ab.b === null) return `A ${format(ab.a)} · B를 정하면 반복합니다(] 키 또는 막대 끌기)`;
  if (ab.a === null) return `B ${format(ab.b)} · A를 정해 주세요([ 키)`;
  if (!(ab.b > ab.a)) return `A ${format(ab.a)} · B ${format(ab.b)} · 끝점 B는 A보다 뒤여야 합니다`;
  return `구간 ${format(ab.a)}–${format(ab.b)} (${(ab.b - ab.a).toFixed(2)}초) · ${ab.on ? '반복 켜짐' : '반복 꺼짐'}`;
}
