// 채점 화면의 순수 로직(DOM 없음). 서버 검증은 analysis/labels.py validate_label과 같은 규칙.
export const VERDICTS = ['correct', 'wrong', 'uncertain'];
export const VERDICT_KO = {correct: '맞음', wrong: '틀림', uncertain: '불확실', added: '추가'};
export const BALL_KO = {visible: '공 보임', absent: '공 없음', uncertain: '공 불확실'};
export const SCENE_KO = {left_goal: '왼쪽 골', halfway: '하프라인', right_goal: '오른쪽 골', unknown: '판단 불가'};
export const W = 1280, H = 720;

const r1 = v => Math.round(v * 10) / 10;

// det: 서버 det/q*_*.json, saved: 이미 저장한 정답(없으면 null)
export function initialState(det, saved = null) {
  if (saved) {
    return {
      ball: {...saved.ball},
      persons: saved.persons.map(p => ({...p, bbox: [...p.bbox]})),
      note: saved.note || '', status: saved.status || 'done', edits: [...(saved.edits || [])],
      ballDet: det?.ball || null, revision: saved.revision || 1,
    };
  }
  return {
    ball: {state: null, xy: null, det_verdict: null, det_xy: det?.ball ? [...det.ball.xy] : null},
    persons: (det?.persons || []).map((p, k) => ({det: k, verdict: null, bbox: [...p.bbox], score: p.score})),
    note: '', status: 'done', edits: [], ballDet: det?.ball || null, revision: 0,
  };
}

export function setPersonVerdict(s, idx, v) {
  const p = s.persons[idx];
  if (!p || p.verdict === 'added' || !VERDICTS.includes(v)) return false;
  if (p.verdict === v) return false;
  p.verdict = v; s.edits.push(`person#${p.det}=${v}`); return true;
}

export function fillRemaining(s, v) {
  let n = 0;
  for (const p of s.persons) if (p.verdict === null) { p.verdict = v; n++; }
  if (n) s.edits.push(`remaining(${n})=${v}`);
  return n;
}

// 화면에 보인 B2 공 검출에 대한 판정. 맞음이면 정답 공 = 검출 위치.
export function setBallDetVerdict(s, v) {
  if (!s.ballDet || !VERDICTS.includes(v)) return false;
  s.ball.det_verdict = v; s.edits.push(`ball-det=${v}`);
  if (v === 'correct') { s.ball.state = 'visible'; s.ball.xy = [...s.ballDet.xy]; }
  else if (s.ball.state === 'visible' && s.ball.xy && same(s.ball.xy, s.ballDet.xy)) { s.ball.state = null; s.ball.xy = null; }
  return true;
}

const same = (a, b) => a && b && Math.abs(a[0] - b[0]) < 0.05 && Math.abs(a[1] - b[1]) < 0.05;

export function setBallState(s, st) {
  if (!['visible', 'absent', 'uncertain'].includes(st)) return false;
  s.ball.state = st; if (st !== 'visible') s.ball.xy = null;
  if (st === 'absent' && s.ballDet && s.ball.det_verdict === null) s.ball.det_verdict = 'wrong';
  s.edits.push(`ball=${st}`); return true;
}

export function setBallXY(s, x, y) {
  x = clamp(x, 0, W); y = clamp(y, 0, H);
  s.ball.state = 'visible'; s.ball.xy = [r1(x), r1(y)];
  if (s.ballDet && s.ball.det_verdict === null && !near(s.ball.xy, s.ballDet.xy, 6)) s.ball.det_verdict = 'wrong';
  s.edits.push(`ball-xy=${s.ball.xy.join(',')}`); return true;
}

const near = (a, b, r) => Math.hypot(a[0] - b[0], a[1] - b[1]) <= r;
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export function normRect(a, b) {
  const x0 = clamp(Math.min(a[0], b[0]), 0, W), x1 = clamp(Math.max(a[0], b[0]), 0, W);
  const y0 = clamp(Math.min(a[1], b[1]), 0, H), y1 = clamp(Math.max(a[1], b[1]), 0, H);
  return [r1(x0), r1(y0), r1(x1), r1(y1)];
}

export function addBox(s, bbox) {
  if (bbox[2] - bbox[0] < 3 || bbox[3] - bbox[1] < 3) return false;
  s.persons.push({det: null, verdict: 'added', bbox}); s.edits.push(`add=${bbox.join(',')}`); return true;
}

export function removeAdded(s, idx) {
  const p = s.persons[idx];
  if (!p || p.verdict !== 'added') return false;
  s.persons.splice(idx, 1); s.edits.push(`remove-add=${p.bbox.join(',')}`); return true;
}

// 점을 품은 박스 중 가장 작은 것(겹친 선수 중 앞쪽 작은 박스를 고르기 쉽게). pad: 작은 박스 클릭 여유(px)
export function hitBox(persons, x, y, pad = 2) {
  let best = -1, area = Infinity;
  persons.forEach((p, k) => {
    const [x0, y0, x1, y1] = p.bbox;
    if (x >= x0 - pad && x <= x1 + pad && y >= y0 - pad && y <= y1 + pad) {
      const a = (x1 - x0) * (y1 - y0);
      if (a < area) { area = a; best = k; }
    }
  });
  return best;
}

export function problems(s) {
  if (s.status === 'skip') return s.note.trim() ? [] : ['채울 수 없는 프레임은 이유(메모)를 적어 주세요.'];
  const out = [];
  if (!s.ball.state) out.push('공 상태(보임/없음/불확실)를 고르세요.');
  if (s.ball.state === 'visible' && !s.ball.xy) out.push('공 위치를 찍으세요.');
  if (s.ballDet && !s.ball.det_verdict) out.push('자동 검출 공(주황 원)을 판정하세요.');
  const left = s.persons.filter(p => p.verdict === null).length;
  if (left) out.push(`판정하지 않은 선수 박스 ${left}개`);
  return out;
}

export function counts(s) {
  const c = {correct: 0, wrong: 0, uncertain: 0, added: 0, none: 0};
  for (const p of s.persons) c[p.verdict ?? 'none']++;
  return c;
}

export function toPayload(s, {quarter, frame, rater, pass}) {
  return {
    quarter, frame, rater, pass, status: s.status, note: s.note,
    ball: {state: s.ball.state, xy: s.ball.state === 'visible' ? s.ball.xy : null, det_verdict: s.ball.det_verdict, det_xy: s.ball.det_xy},
    persons: s.persons.map(p => ({det: p.det, verdict: p.verdict, bbox: p.bbox, ...(p.score != null ? {score: p.score} : {})})),
    edits: s.edits.slice(-500),
  };
}

// holdout 목록에서 현재 pass의 대상만. pass 2는 second_rater 프레임만.
export function targets(holdout, pass) {
  return (holdout?.frames || []).filter(f => pass === 1 || f.second_rater);
}

export function nextUnsaved(list, saved, pass, fromIdx) {
  const done = new Set(saved.filter(r => r.pass === pass).map(r => `${r.quarter}:${r.frame}`));
  for (let k = 1; k <= list.length; k++) {
    const f = list[(fromIdx + k) % list.length];
    if (!done.has(`${f.quarter}:${f.frame}`)) return (fromIdx + k) % list.length;
  }
  return -1;
}

export const fmtTime = s => `${String(Math.floor(s / 60)).padStart(2, '0')}:${(s % 60).toFixed(2).padStart(5, '0')}`;
