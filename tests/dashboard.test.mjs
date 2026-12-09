// #66 경기 서랍 계산: node --test tests/dashboard.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {drawerRows, ballCell, detailRows, NONE} from '../app/dashboard_core.mjs';

const dash = {matches: [
  {id: 'lollolfc-wons-2026-11-01', quarters: 4, views: 1, state: 'done', metrics: {players_on_pitch: [13.7696, 14.1919], ball_pos: [0.5683, 0.6568], ball_jumps: [85, 159], field_calibrated: [0.833, 0.9712], player_jump: null, ball_shown: null, ball_truth: null}, updated: {data: '2026-11-19', metrics: '2026-12-05'}},
  {id: '261206_01', quarters: 1, views: 2, state: 'wait', pre_judgment: true, metrics: {players_on_pitch: null, ball_pos: null, ball_jumps: null, field_calibrated: null, player_jump: {a: 0.015142, map: 0.016}, ball_shown: {a: 8285, map: 11809}, ball_truth: {a: 1, map: 5, den: 26}}, updated: {data: '2026-12-09', metrics: '2026-12-09'}}]};
const list = [{id: '261206_01', title: '롤롤F.C VS 양천구 30대 상비군 (26.12.26)', quarters: [{q: 1}]}];

test('두 경기의 줄: 상태, 공 위치 칸, 잰 방법이 다른 지표는 안 잼', () => {
  const [a, b] = drawerRows(dash, list, {multiView: true});
  assert.equal(a.ball, '57–66%'); assert.equal(a.stateText, '● 완료'); assert.equal(a.sub, '4Q · 1대'); assert.ok(a.isDefault);
  assert.equal(b.ball, '5/26'); assert.equal(b.stateText, '◐ 통합 대기'); assert.equal(b.sub, '1Q · 2대'); assert.ok(b.preJudgment && b.twoView);
  const da = Object.fromEntries(a.details), db = Object.fromEntries(b.details);
  assert.equal(da['경기장 안 선수(프레임당)'], '13.8–14.2명'); assert.equal(da['공 튐(40 m/s 초과, 쿼터당)'], '85–159회'); assert.equal(da['경기장 보정 있는 프레임'], '83–97%');
  assert.equal(da['선수 튐(A → 통합)'], NONE); assert.equal(db['경기장 안 선수(프레임당)'], NONE);
  assert.equal(db['선수 튐(A → 통합)'], '1.5% → 1.6%'); assert.equal(db['공 보이는 프레임(A → 통합)'], '8,285 → 11,809 (+43%)'); assert.equal(db['공 위치 5 m 안(정답 26순간, A → 통합)'], '1 → 5');
  assert.equal(a.updated, '자료 2026-11-19 · 지표 2026-12-05');
});

test('자료 파일이 없으면 경기는 보이고 값은 모두 안 잼(0이나 빈칸 없음)', () => {
  const rows = drawerRows(null, list, {multiView: true});
  assert.equal(rows.length, 2);
  for (const r of rows) { assert.equal(r.ball, NONE); assert.equal(r.stateText, NONE); assert.ok(r.details.every(([, v]) => v === NONE)); }
  assert.equal(ballCell({}), NONE); assert.equal(detailRows({}).length, 7);
});

test('여러 경기 기능이 꺼져 있으면 기본 경기만', () => {
  assert.deepEqual(drawerRows(dash, list).map(r => r.id), ['lollolfc-wons-2026-11-01']);
});
