// 판정 도구의 순수 함수(브라우저·node 테스트 공용).
export const SCHEMA = 'lollolfc-human-judgment/1';
export const TOOL_VERSION = 'judge-1.0';
export const MAX_OFFSET = 25;              // 기준 프레임에서 앞뒤 25프레임(1초)까지만 이동
export const FRAME_TICKS = 512, TIMESCALE = 12800;
export const CHOICE_LABELS = {
  ball: '공 맞음', not_ball: '공 아님', cannot_tell: '판단 불가',
  same_person: '같은 사람', different_person: '다른 사람',
};
export const STATE_LABELS = {ground: '지면', air: '공중', unknown: '불명'};
export const STATE_KEYS = {q: 'ground', w: 'air', e: 'unknown'};

export function localDate(d = new Date()) {
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function emptyDoc(items, sha, date = localDate()) {
  return {schema: SCHEMA, bundle: items.bundle, bundle_name: items.bundle_name, tool_version: TOOL_VERSION,
          annotator: 'user', annotator_kind: 'human', human_verified: true, session_date: date,
          items_file_sha256: sha, created_at: new Date().toISOString(), updated_at: null, judgments: {}};
}

// 판정 반영(불변). choice가 ball이 아니면 ball_state는 지운다.
export function applyJudgment(doc, itemId, {choice, ball_state = null, note}, now = new Date().toISOString()) {
  const prev = doc.judgments[itemId] || {};
  const c = choice ?? prev.choice ?? null;
  const j = {choice: c, ball_state: c === 'ball' ? (ball_state ?? prev.ball_state ?? null) : null,
             note: note ?? prev.note ?? '', judged_at: now};
  if (!j.choice) return doc;
  return {...doc, updated_at: now, judgments: {...doc.judgments, [itemId]: j}};
}

export function progress(doc, items) {
  const ids = new Set(items.items.map(i => i.id));
  const done = Object.keys(doc.judgments).filter(k => ids.has(k)).length;
  return {done, total: ids.size};
}

export function nextUnjudged(items, doc, from) {
  const n = items.items.length;
  for (let k = 1; k <= n; k++) {
    const i = (from + k) % n;
    if (!doc.judgments[items.items[i].id]) return i;
  }
  return -1;
}

// 브라우저 저장본과 서버 저장본을 항목별 최신 judged_at으로 합친다(같은 항목 목록 버전일 때만).
export function mergeDocs(a, b) {
  if (!a) return b; if (!b) return a;
  if (a.items_file_sha256 !== b.items_file_sha256 || a.bundle !== b.bundle) return b;
  const out = {...b, judgments: {...b.judgments}};
  for (const [k, v] of Object.entries(a.judgments)) {
    const w = out.judgments[k];
    if (!w || (v.judged_at || '') > (w.judged_at || '')) out.judgments[k] = v;
  }
  out.session_date = [a.session_date, b.session_date].sort()[0];
  out.updated_at = [a.updated_at || '', b.updated_at || ''].sort().at(-1) || null;
  return out;
}

export function clampFrame(base, wanted, maxOffset = MAX_OFFSET) {
  return Math.max(base - maxOffset, Math.min(base + maxOffset, wanted));
}

export function frameTime(index) { return (index * FRAME_TICKS + FRAME_TICKS / 2) / TIMESCALE; }

// 현재 프레임에 그릴 박스 목록. A/C는 기준 프레임에만 후보, B는 끊기기 전/이어진 후와 그 주변 트랙 박스.
export function boxesFor(item, frame) {
  if (item.bundle !== 'B') {
    return frame === item.frame_index ? [{bbox: item.target.bbox_px, color: '#ffe600', label: '후보', circle: true}] : [];
  }
  const out = [];
  const b = item.context_boxes.before[String(frame)], a = item.context_boxes.after[String(frame)];
  if (b) out.push({bbox: b, color: '#ff4040', label: frame === item.before.frame_index ? '끊기기 전(마지막)' : '끊기기 전', dashed: frame !== item.before.frame_index});
  if (a) out.push({bbox: a, color: '#00e5ff', label: frame === item.after.frame_index ? '이어진 후(처음)' : '이어진 후', dashed: frame !== item.after.frame_index});
  return out;
}

export function focusCenter(item, frame) {
  if (item.bundle !== 'B') return item.target.center_px;
  const pick = frame <= item.before.frame_index ? item.before.bbox_px : item.after.bbox_px;
  return [(pick[0] + pick[2]) / 2, (pick[1] + pick[3]) / 2];
}
