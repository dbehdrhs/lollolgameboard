// #66 경기 서랍의 계산 부분(화면 없음). 자료는 app/auto/dashboard.json(analysis/dashboard_export.py) 하나다.
// 자료가 없는 지표는 null이고 '안 잼'으로 적는다. 0이나 빈칸으로 두지 않는다. 경기마다 잰 방법이 다른 지표는 섞지 않는다.
import {DEFAULT_MATCH} from './model.mjs';

export const NONE = '안 잼';
export const STATE = {done: ['ok', '● 완료'], merged: ['ok', '● 완료(통합)'], a_only: ['ok', '● 완료(A만)'], wait: ['wait', '◐ 통합 대기'], none: ['wait', '○ 자료 없음']};
const n = (v, d = 0) => v.toLocaleString('ko-KR', {minimumFractionDigits: d, maximumFractionDigits: d});
const pct = (v, d = 0) => n(v * 100, d) + '%';
const range = (r, f) => r[0] === r[1] ? f(r[0]) : `${f(r[0])}–${f(r[1])}`;
const rangePct = r => r[0] === r[1] ? pct(r[0]) : `${n(r[0] * 100)}–${pct(r[1])}`;

/** 표의 '공 위치' 칸: 카메라 1대 = 위치 있는 시간, 2대 = 정답 순간 중 5 m 안. 둘 다 없으면 '안 잼'. */
export function ballCell(m) {
  const x = m.metrics ?? {};
  if (x.ball_pos) return rangePct(x.ball_pos);
  if (x.ball_truth) return `${x.ball_truth.map}/${x.ball_truth.den}`;
  return NONE;
}

/** '지표 자세히' 줄: [이름, 값]. 값이 없으면 '안 잼'. */
export function detailRows(m) {
  const x = m.metrics ?? {}, ab = (v, f) => `${f(v.a)} → ${f(v.map)}`;
  return [
    ['경기장 안 선수(프레임당)', x.players_on_pitch ? range(x.players_on_pitch, v => n(v, 1)) + '명' : NONE],
    ['공 위치 있는 시간(실측+추정)', x.ball_pos ? rangePct(x.ball_pos) : NONE],
    ['공 튐(40 m/s 초과, 쿼터당)', x.ball_jumps ? range(x.ball_jumps, v => n(v)) + '회' : NONE],
    ['경기장 보정 있는 프레임', x.field_calibrated ? rangePct(x.field_calibrated) : NONE],
    ['선수 튐(A → 통합)', x.player_jump ? ab(x.player_jump, v => pct(v, 1)) : NONE],
    ['공 보이는 프레임(A → 통합)', x.ball_shown ? `${ab(x.ball_shown, v => n(v))} (${x.ball_shown.map >= x.ball_shown.a ? '+' : '−'}${pct(Math.abs(x.ball_shown.map / x.ball_shown.a - 1))})` : NONE],
    [`공 위치 5 m 안(정답 ${x.ball_truth?.den ?? '—'}순간, A → 통합)`, x.ball_truth ? ab(x.ball_truth, v => String(v)) : NONE],
  ];
}

/** 서랍 표의 줄. dash = dashboard.json(없으면 null), list = 경기 목록(match_core.parseMatches), multiView = 다른 경기를 열 수 있는가.
 *  dashboard.json이 없어도 경기는 모두 보이고 지표만 '안 잼'이다. */
export function drawerRows(dash, list, {multiView = false} = {}) {
  const byId = new Map((dash?.matches ?? []).map(m => [m.id, m]));
  const base = [{id: DEFAULT_MATCH.id, title: '원스FC 경기 · 2026.11.01', quarters: DEFAULT_MATCH.quarters.length, views: 1}, ...(multiView ? list.map(m => ({id: m.id, title: m.title, quarters: m.quarters.length, views: null})) : [])];
  return base.map(b => {
    const d = byId.get(b.id) ?? {}, m = {...b, ...d, title: b.title, metrics: d.metrics ?? {}};
    const [cls, text] = STATE[d.state] ?? ['wait', NONE];
    return {id: b.id, isDefault: b.id === DEFAULT_MATCH.id, title: b.title, sub: `${m.quarters}Q · ${m.views ? m.views + '대' : '시점 ' + NONE}`, stateClass: cls, stateText: text,
      ball: ballCell(m), details: detailRows(m), preJudgment: !!d.pre_judgment, twoView: (m.views ?? 1) > 1,
      updated: d.updated ? `자료 ${d.updated.data ?? NONE} · 지표 ${d.updated.metrics ?? NONE}` : `갱신 ${NONE}`};
  });
}
