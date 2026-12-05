import test from 'node:test';
import assert from 'node:assert/strict';
import {invertH, footGround, torsoHist, teamOf, statusLine} from '../app/realtime_core.mjs';
import {applyH, boardY} from '../app/topview_core.mjs';

test('invertH: 역행렬로 되돌리면 같은 점', () => {
  const h = [12, 1, 300, -0.5, 4, 200, 0.001, 0.002, 1];
  const p = applyH(h, 10, -5), back = applyH(invertH(h), ...p);
  assert.ok(Math.abs(back[0] - 10) < 1e-9 && Math.abs(back[1] + 5) < 1e-9);
  assert.equal(invertH([1, 2, 3, 2, 4, 6, 0, 0, 0]), null);
});

test('footGround: 상자 아래 가운데, 먼 값은 버림', () => {
  assert.deepEqual(footGround([10, 0, 30, 40], [1, 0, 0, 0, 1, 0, 0, 0, 1]), [20, 40]);
  assert.equal(footGround([1000, 0, 1200, 400], [1, 0, 0, 0, 1, 0, 0, 0, 1]), null);
});

test('boardY: field_export.by와 같은 구간별 식', () => {
  const ym = {box_half: 20.16, touch_obs: 25.2, touch_board: 28};
  assert.equal(boardY(10, ym), 10);
  assert.ok(Math.abs(boardY(25.2, ym) - 28) < 1e-9);
  assert.ok(Math.abs(boardY(-30, ym) + 32.8) < 1e-9);
  assert.equal(boardY(5, null, 1.5), 6.5);
});

test('torsoHist: 잔디색 빼고 색상·무채색 칸 비율', () => {
  const px = (r, g, b) => [r, g, b, 255];
  const rgba = Uint8ClampedArray.from([...px(255, 0, 0), ...px(255, 255, 255), ...px(20, 160, 20), ...px(255, 255, 255)]);
  const h = torsoHist(rgba);
  assert.equal(h.length, 15);
  assert.ok(Math.abs(h[0] - 1 / 3) < 1e-9 && Math.abs(h[14] - 2 / 3) < 1e-9);
  assert.equal(torsoHist(Uint8ClampedArray.from(px(20, 160, 20))), null);
});

test('teamOf: 가까운 군집, 여유가 작으면 unknown, other는 기타', () => {
  const c = (i) => ({center_hist: Array.from({length: 15}, (_, j) => (j === i ? 1 : 0))});
  const centers = {team1: c(0), team2: c(14), other2: c(5)};
  assert.equal(teamOf(c(0).center_hist, centers), 'team1');
  assert.equal(teamOf(c(5).center_hist, centers), 'other');
  const half = Array.from({length: 15}, (_, j) => (j === 0 || j === 14 ? 0.5 : 0));
  assert.equal(teamOf(half, centers), 'unknown');
  assert.equal(teamOf(null, centers), 'unknown');
});

test('statusLine: 보정 출처와 dev 상세', () => {
  assert.equal(statusLine({latencyS: 0.42, personFps: 4.9, ballFps: 2, cal: 'offline'}), '지연 0.4초 · 사람 4.9·공 2.0 fps · 위치 보정: 분석 자료');
  assert.equal(statusLine({cal: 'none'}), '위치 보정 없음: 화면 좌표만');
  assert.ok(statusLine({cal: 'offline', dev: true, detail: 'p95 0.6초'}).endsWith('p95 0.6초'));
});

test('nextTurn·advance: 이른 마감, 밀림은 한 주기까지', async () => {
  const {nextTurn, advance} = await import('../app/realtime_core.mjs');
  assert.equal(nextTurn(100, 100), 'b');
  assert.equal(nextTurn(100, 120), 'p');
  assert.equal(nextTurn(300, 250), 'b');
  assert.equal(advance(1000, 200, 1050), 1200);
  assert.equal(advance(1000, 200, 2000), 1800);
});
