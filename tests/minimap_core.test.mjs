// #38 미니맵 자리 계산(minimap.mjs의 순수 함수). 화면 없이 돈다.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../app/minimap.mjs';

test('default place: bottom centre, above the video control strip, about 28% of the width', () => {
  const W = 1440, H = 900, {w, h} = M.sizeFor('normal', W, H);
  assert.equal(w, Math.round(1440 * 0.28));
  const r = M.defaultRect(w, h, W, H);
  assert.ok(Math.abs(r.x + r.w / 2 - W / 2) <= 1);
  assert.equal(r.y + r.h, H - M.SAFE_BOTTOM);
  assert.deepEqual(M.placeFor(null, w, h, W, H), r);
});

test('clamp keeps the minimap on screen and out of the control strip', () => {
  const W = 1440, H = 900, w = 400, h = 290;
  for (const [x, y] of [[-500, -500], [5000, 5000], [5000, -10], [-10, 5000]]) {
    const r = M.clampRect({x, y, w, h}, W, H);
    assert.ok(r.x >= M.EDGE && r.x + r.w <= W - M.EDGE && r.y >= M.EDGE && r.y + r.h <= H - M.SAFE_BOTTOM, JSON.stringify(r));
  }
});

test('saved position is a screen fraction and survives a different screen size', () => {
  const r = {x: 100, y: 80, w: 400, h: 290}, s = M.toSaved(r, 1440, 900);
  const back = M.placeFor(s, 400, 290, 1440, 900);
  assert.ok(Math.abs(back.x - r.x) < 0.5 && Math.abs(back.y - r.y) < 0.5, JSON.stringify(back));
  const small = M.placeFor(s, 200, 145, 720, 450);
  assert.ok(Math.abs(small.x - 50) < 1 && Math.abs(small.y - 40) < 1);
  assert.deepEqual(M.placeFor({fx: NaN, fy: 0}, 400, 290, 1440, 900), M.defaultRect(400, 290, 1440, 900));
});

test('sizes step up and shrink to fit a short (landscape phone) screen', () => {
  const W = 1440, H = 900;
  assert.ok(M.sizeFor('small', W, H).w < M.sizeFor('normal', W, H).w && M.sizeFor('normal', W, H).w < M.sizeFor('large', W, H).w);
  const phone = M.sizeFor('large', 844, 390);
  assert.ok(phone.h <= 390 - M.SAFE_BOTTOM - 2 * M.EDGE, JSON.stringify(phone));
  assert.equal(M.sizeFor('normal', 390, 844).w, Math.round(390 * 0.6));   // 세로 휴대폰은 아래가 비어 크게
  assert.ok(M.sizeFor('small', 390, 844).w < M.sizeFor('large', 390, 844).w);
});

test('readStore tolerates missing or broken storage', () => {
  assert.deepEqual(M.readStore(null), {});
  assert.deepEqual(M.readStore({getItem: () => '{bad'}), {});
  assert.deepEqual(M.readStore({getItem: () => '{"size":"large"}'}), {size: 'large'});
});

test('top reserve keeps the minimap below the fullscreen tool bar (exit button is not covered)', () => {
  const r = M.clampRect({x: 50, y: 0, w: 234, h: 196}, 390, 844, 60);
  assert.equal(r.y, 60);
  assert.ok(M.sizeFor('large', 844, 390, 44, 60).h <= 390 - M.SAFE_BOTTOM - 60 - M.EDGE);
});
