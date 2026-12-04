// #46 탑뷰 영상 계산(app/topview_core.mjs) 단위 시험
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync, existsSync} from 'node:fs';
import * as T from '../app/topview_core.mjs';

const YM = {box_half: 20.16, touch_obs: 25.2, touch_board: 28};
const inv = H => { const [a, b, c, d, e, f, g, h, i] = H; const m = [e * i - f * h, -(b * i - c * h), b * f - c * e, -(d * i - f * g), a * i - c * g, -(a * f - c * d), d * h - e * g, -(a * h - b * g), a * e - b * d]; return m.map(x => x / m[8]); };

test('y_map 역변환: 판 Y ↔ 지면 Y 왕복(박스 안 그대로, 터치라인 25.2 → 28)', () => {
  for (const y of [-40, -27.5, -25.2, -22, -20.16, -5, 0, 7, 20.16, 23.3, 25.2, 30]) assert.ok(Math.abs(T.groundY(T.boardY(y, YM), YM) - y) < 1e-9, String(y));
  assert.equal(T.boardY(25.2, YM), 28); assert.equal(T.boardY(10, YM), 10); assert.equal(T.groundY(5, null), 5);
});

test('테두리 16점 순서 = field_export view_of(n=4)', () => {
  const B = T.borderPoints(4);
  assert.equal(B.length, 16); assert.deepEqual(B[0], [0, 720]); assert.deepEqual(B[4], [1280, 720]); assert.deepEqual(B[8], [1280, 0]); assert.deepEqual(B[12], [0, 0]); assert.deepEqual(B[15], [0, 540]);
});

test('알려진 호모그래피를 v에서 되찾는다(지평선 너머 점은 뺀다)', () => {
  const H = [-15.76, -9.84, 1031.5, -2.208, -4.378, 269.3, -0.00899, -0.02034, 1];   // 1Q 프레임 0의 players h(지면→영상)
  const Hi = inv(H), cam = {X: 47.91, Y: T.boardY(27.5, YM), Z: 3.91};
  const s0 = Math.sign(T.applyH(Hi, 640, 720)[2]);   // 지평선 안쪽(아래 변 가운데)과 부호가 다르면 카메라 뒤
  const v = T.borderPoints(4).map(([u, w]) => { const [X, Y, s] = T.applyH(Hi, u, w); const far = s * s0 <= 0 || Math.hypot(X - 47.91, Y - 27.5) >= 90; return far ? [47.91, T.boardY(-62.5, YM)] : [X, T.boardY(Y, YM)]; });
  const m = T.frameMapping({v, sus: 0}, {y_map: YM, y_shift: 0, camera: cam});
  assert.ok(m && m.n >= 6 && m.resid < 1e-6, JSON.stringify(m && {n: m.n, resid: m.resid}));
  for (const [X, Y] of [[0, 0], [47.5, -28], [95, 20], [30, 10]]) { const a = T.applyH(H, X, Y), b = T.applyH(m.H, X, Y); assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-3); }
});

test('판 비율 ↔ 경기장 좌표(field_view.toBoard의 역)', () => {
  const d = {length: 95, width: 56}, k = T.boardScale(d);
  const toBoard = (X, Y) => [0.5 + (d.length / 2 - X) * k / 105, 0.5 + Y * k / 68];
  for (const [X, Y] of [[0, 0], [95, 28], [47.5, -28], [12, 5]]) { const [u, v] = toBoard(X, Y), [X2, Y2] = T.fromBoard(u, v, d); assert.ok(Math.abs(X2 - X) < 1e-9 && Math.abs(Y2 - Y) < 1e-9); }
});

const AUTO = new URL('../app/auto-v5/', import.meta.url);
test('실제 자료: 1Q 첫 파일의 모든 프레임에서 맞춤 가능, 잔차 중앙값 ≤ 8 px', {skip: !existsSync(AUTO) && '생성 자료(app/auto-v5) 없음'}, () => {
  const f = readdirSync(new URL('../app/auto-v5/', import.meta.url)).filter(n => /^field-q1-\d+\.json$/.test(n)).sort()[0];
  const doc = JSON.parse(readFileSync(new URL('../app/auto-v5/' + f, import.meta.url), 'utf8'));
  const rs = doc.frames.map(fr => T.frameMapping(fr, doc));
  assert.ok(rs.every(Boolean), 'fit 실패 프레임 ' + rs.filter(r => !r).length);
  const res = rs.map(r => r.resid).sort((a, b) => a - b);
  assert.ok(res[res.length >> 1] <= 8, 'median resid ' + res[res.length >> 1]);   // v는 0.1 m 반올림·렌즈 왜곡 → 수 px(실측 중앙값 약 5.5 px)
});
