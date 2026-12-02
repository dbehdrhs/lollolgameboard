import test from 'node:test';
import assert from 'node:assert/strict';
import * as C from '../app/dev/label_core.mjs';

const det = {ball: {xy: [100, 100], bbox: [95, 95, 105, 105], score: 0.8}, persons: [{bbox: [0, 0, 20, 50], score: 0.9}, {bbox: [5, 5, 15, 30], score: 0.5}]};

test('initial state lists every detection unjudged and save is blocked until all judged', () => {
  const s = C.initialState(det);
  assert.equal(s.persons.length, 2);
  assert.deepEqual(s.persons.map(p => p.verdict), [null, null]);
  const probs = C.problems(s);
  assert.ok(probs.some(p => p.includes('공 상태')) && probs.some(p => p.includes('자동 검출 공')) && probs.some(p => p.includes('2개')));
  C.setBallDetVerdict(s, 'correct');
  assert.equal(s.ball.state, 'visible'); assert.deepEqual(s.ball.xy, [100, 100]);
  C.fillRemaining(s, 'correct');
  assert.deepEqual(C.problems(s), []);
});

test('clicking a new ball position marks the detected ball wrong; absent clears xy', () => {
  const s = C.initialState(det);
  C.setBallXY(s, 300.04, 200.06);
  assert.deepEqual(s.ball.xy, [300, 200.1]); assert.equal(s.ball.det_verdict, 'wrong');
  C.setBallState(s, 'absent'); assert.equal(s.ball.xy, null);
  const p = C.toPayload(s, {quarter: 1, frame: 5, rater: 'user', pass: 1});
  assert.equal(p.ball.xy, null); assert.equal(p.ball.state, 'absent');
});

test('hitBox picks the smallest containing box; added boxes can be removed but not re-judged', () => {
  const s = C.initialState(det);
  assert.equal(C.hitBox(s.persons, 10, 10), 1);
  assert.equal(C.hitBox(s.persons, 18, 45), 0);
  assert.equal(C.hitBox(s.persons, 500, 500), -1);
  assert.ok(C.addBox(s, C.normRect([400, 300], [380, 250])));
  assert.deepEqual(s.persons[2].bbox, [380, 250, 400, 300]);
  assert.equal(C.setPersonVerdict(s, 2, 'wrong'), false);
  assert.equal(C.addBox(s, [1, 1, 2, 2]), false);
  assert.ok(C.removeAdded(s, 2)); assert.equal(s.persons.length, 2);
  assert.ok(s.edits.some(e => e.startsWith('add=')) && s.edits.some(e => e.startsWith('remove-add=')));
});

test('skip needs a reason; payload keeps det index and score', () => {
  const s = C.initialState(det);
  s.status = 'skip';
  assert.equal(C.problems(s).length, 1);
  s.note = '흐림';
  assert.deepEqual(C.problems(s), []);
  C.setPersonVerdict(s, 0, 'uncertain');
  const p = C.toPayload(s, {quarter: 2, frame: 10, rater: 'reviewer', pass: 2});
  assert.deepEqual(p.persons[0], {det: 0, verdict: 'uncertain', bbox: [0, 0, 20, 50], score: 0.9});
  assert.equal(p.pass, 2); assert.equal(p.status, 'skip');
});

test('saved label reopens as-is, targets/nextUnsaved follow pass', () => {
  const saved = {ball: {state: 'absent', xy: null, det_verdict: 'wrong', det_xy: [100, 100]}, persons: [{det: 0, verdict: 'correct', bbox: [0, 0, 20, 50]}], note: 'n', status: 'done', edits: ['x'], revision: 2};
  const s = C.initialState(det, saved);
  assert.equal(s.ball.state, 'absent'); assert.equal(s.persons.length, 1); assert.equal(s.revision, 2);
  const h = {frames: [{quarter: 1, frame: 0}, {quarter: 1, frame: 500, second_rater: true}, {quarter: 2, frame: 0, second_rater: true}]};
  assert.equal(C.targets(h, 1).length, 3); assert.equal(C.targets(h, 2).length, 2);
  const list = C.targets(h, 1);
  assert.equal(C.nextUnsaved(list, [{quarter: 1, frame: 500, pass: 1}], 1, 0), 2);
  assert.equal(C.nextUnsaved(list, [{quarter: 1, frame: 500, pass: 2}], 1, 0), 1);
  assert.equal(C.nextUnsaved(list, list.map(f => ({...f, pass: 1})), 1, 0), -1);
  assert.equal(C.fmtTime(65.5), '01:05.50');
});
