import test from 'node:test';
import assert from 'node:assert/strict';
import * as C from '../../analysis/judge/judge_core.mjs';

const items = {bundle: 'A', bundle_name: 'A-ball-selection', choices: ['ball', 'not_ball', 'cannot_tell'], ball_state: ['ground', 'air', 'unknown'],
  items: [{id: 'a1', bundle: 'A', frame_index: 750, target: {bbox_px: [10, 10, 16, 16], center_px: [13, 13]}}, {id: 'a2', bundle: 'A', frame_index: 800, target: {bbox_px: [1, 1, 5, 5], center_px: [3, 3]}}]};

test('empty doc marks human verification and annotator', () => {
  const d = C.emptyDoc(items, 'abc', '2026-11-16');
  assert.equal(d.annotator_kind, 'human'); assert.equal(d.human_verified, true); assert.equal(d.annotator, 'user');
  assert.equal(d.items_file_sha256, 'abc'); assert.deepEqual(d.judgments, {});
});
test('apply judgment keeps ball_state only for ball and preserves note', () => {
  let d = C.emptyDoc(items, 'abc');
  d = C.applyJudgment(d, 'a1', {choice: 'ball', ball_state: 'air', note: 'x'}, 't1');
  assert.deepEqual(d.judgments.a1, {choice: 'ball', ball_state: 'air', note: 'x', judged_at: 't1'});
  d = C.applyJudgment(d, 'a1', {choice: 'not_ball'}, 't2');
  assert.equal(d.judgments.a1.ball_state, null); assert.equal(d.judgments.a1.note, 'x');
  const same = C.applyJudgment(d, 'a2', {note: 'only note'});
  assert.equal(same, d, 'note without a choice does not create a judgment');
});
test('progress and next unjudged wrap around', () => {
  let d = C.emptyDoc(items, 'abc');
  assert.deepEqual(C.progress(d, items), {done: 0, total: 2});
  d = C.applyJudgment(d, 'a2', {choice: 'cannot_tell'});
  assert.equal(C.nextUnjudged(items, d, 1), 0);
  d = C.applyJudgment(d, 'a1', {choice: 'ball'});
  assert.equal(C.nextUnjudged(items, d, 0), -1);
});
test('merge keeps the newest judgment per item and ignores other item-list versions', () => {
  const a = {...C.emptyDoc(items, 's1', '2026-11-16'), judgments: {a1: {choice: 'ball', judged_at: '2026-11-16T10:00:00Z'}}};
  const b = {...C.emptyDoc(items, 's1', '2026-11-17'), judgments: {a1: {choice: 'not_ball', judged_at: '2026-11-16T09:00:00Z'}, a2: {choice: 'ball', judged_at: 'x'}}};
  const m = C.mergeDocs(a, b);
  assert.equal(m.judgments.a1.choice, 'ball'); assert.equal(m.judgments.a2.choice, 'ball'); assert.equal(m.session_date, '2026-11-16');
  const other = {...b, items_file_sha256: 's2'};
  assert.equal(C.mergeDocs(a, other), other, 'different item-list version: server copy wins as-is');
});
test('frame navigation is clamped to +-25 frames of the item', () => {
  assert.equal(C.clampFrame(750, 700), 725); assert.equal(C.clampFrame(750, 800), 775); assert.equal(C.clampFrame(750, 751), 751);
  assert.equal(C.frameTime(750), (750 * 512 + 256) / 12800);
});
test('boxes: target only on the base frame; reassociation shows before/after colors', () => {
  assert.equal(C.boxesFor(items.items[0], 750).length, 1); assert.equal(C.boxesFor(items.items[0], 751).length, 0);
  const b = {bundle: 'B', frame_index: 20, before: {frame_index: 10, bbox_px: [0, 0, 10, 30]}, after: {frame_index: 20, bbox_px: [5, 0, 15, 30]},
    context_boxes: {before: {'8': [0, 0, 10, 30], '10': [0, 0, 10, 30]}, after: {'20': [5, 0, 15, 30], '22': [6, 0, 16, 30]}}};
  assert.equal(C.boxesFor(b, 10)[0].color, '#ff4040'); assert.equal(C.boxesFor(b, 10)[0].dashed, false);
  assert.equal(C.boxesFor(b, 22)[0].color, '#00e5ff'); assert.equal(C.boxesFor(b, 22)[0].dashed, true);
  assert.deepEqual(C.focusCenter(b, 9), [5, 15]); assert.deepEqual(C.focusCenter(b, 21), [10, 15]);
});
