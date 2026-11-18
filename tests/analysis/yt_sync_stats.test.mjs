import test from 'node:test';
import assert from 'node:assert/strict';
import * as ST from '../../analysis/yt-sync/stats.mjs';
import {PLAN, PLAN_SEEKS} from '../../analysis/yt-sync/plan.mjs';

const row = (phase, ct, i, extra = {}) => ({phase, st: 1, ct, i, cost: .1, cost2: .5, t: ct * 1000, ...extra});

test('offset = median of base observations; frame error uses floor((ct+offset)*25)', () => {
  const rows = [];
  for (let k = 0; k < 50; k++) { const ct = 30 + k * .04; rows.push(row('base', ct, Math.floor((ct + .02) * 25))); }
  const s = ST.summarize(rows);
  assert.ok(Math.abs(s.offset - .02) <= .02);
  assert.equal(s.phases.base.good, 50);
  assert.ok(s.phases.base.within1Ratio === 1);
});

test('ambiguous or costly matches are not counted', () => {
  assert.equal(ST.goodMatch({i: 1, cost: .1, cost2: .11}), false);
  assert.equal(ST.goodMatch({i: 1, cost: .9, cost2: 3}), false);
  assert.equal(ST.goodMatch({i: 1, cost: .1, cost2: .2}), true);
  assert.equal(ST.goodMatch({i: null, cost: .1, cost2: .2}), false);
});

test('sub-frame refinement stays within half a frame', () => {
  assert.equal(ST.subframe({i: 10, cost: .1, cm: .3, cp: .3}), 10);
  assert.ok(ST.subframe({i: 10, cost: .1, cm: .2, cp: .4}) < 10);
  assert.ok(ST.subframe({i: 10, cost: .1, cm: .9, cp: .1001}) >= 10 && ST.subframe({i: 10, cost: .1, cm: .9, cp: .1001}) <= 10.5);
});

test('update stats: change gaps and playback slope', () => {
  const s = []; for (let k = 0; k < 100; k++) s.push({t: k * 10, ct: 30 + k * .01, st: 1, rate: 1});
  const u = ST.updateStats(s);
  assert.equal(u.gapMs.p50, 10); assert.equal(u.slope, 1); assert.equal(u.changeRatio, .99);
});

test('settle: board lag while buffering after a seek is measured', () => {
  const events = [{t: 0, type: 'phase', data: 'z'}, {t: 0, type: 'state', data: 3}, {t: 400, type: 'state', data: 1}];
  const rows = [];
  for (let k = 0; k < 30; k++) { const t = k * 20; rows.push({phase: 'z', t, st: t < 400 ? 3 : 1, ct: t < 400 ? 100 : 100 + (t - 400) / 1000, i: 2500 + Math.floor(t / 40), cost: .1, cost2: .5}); }
  const s = ST.settle(rows, events, 0, {z: 100});
  assert.equal(s.z.newContentMs, 0); assert.equal(s.z.playingMs, 400);
  assert.ok(s.z.bufferLagFrames >= 9);
});

test('plan never seeks into protected 1Q ranges (300-310, 600-610 s)', () => {
  for (const [, t] of Object.entries(PLAN_SEEKS)) assert.ok(!(t >= 297 && t < 313) && !(t >= 597 && t < 613), String(t));
  assert.ok(PLAN.some(s => s.rate === 2) && PLAN.some(s => s.pause));
});

test('capture correction only removes the variable read delay', () => {
  const rows = [{t: 0, ts: 5e6, ct: 10, st: 1, rate: 1}, {t: 50, ts: 5e6 + 20000, ct: 10.05, st: 1, rate: 1}];
  const c = ST.captureCorrect(rows);
  assert.equal(c.applied, true);
  assert.ok(rows[1].ctc < rows[1].ct && rows[0].ctc <= rows[0].ct);
});
