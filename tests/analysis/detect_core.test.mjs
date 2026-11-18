import test from 'node:test';
import assert from 'node:assert/strict';
import * as c from '../../analysis/browser/detect_core.mjs';

test('class ids follow the downloaded RF-DETR config (COCO 1..90): person=1, sports ball=37', () => {
  assert.equal(c.PERSON_ID, 1); assert.equal(c.BALL_ID, 37); assert.equal(c.MODEL_INPUT, 560);
});
test('input regions: full frame and non-overlapping 2x2 tiles cover the frame exactly', () => {
  assert.deepEqual(c.inputRegions('full'), [{id: 'full', x: 0, y: 0, w: 1280, h: 720}]);
  const t = c.inputRegions('tile2x2');
  assert.equal(t.length, 4);
  assert.equal(t.reduce((s, r) => s + r.w * r.h, 0), 1280 * 720);
  assert.deepEqual(t[3], {id: 't11', x: 640, y: 360, w: 640, h: 360});
  assert.throws(() => c.inputRegions('3x3'));
});
test('tensor layout is NCHW, rescale 1/255, ImageNet normalization only when asked', () => {
  const rgba = new Uint8ClampedArray([255, 0, 51, 255, 0, 255, 0, 255, 0, 0, 0, 255, 255, 255, 255, 255]);
  const d = c.toTensorData(rgba, 2, false);
  assert.deepEqual([...d.slice(0, 4)], [1, 0, 0, 1]);           // R plane
  assert.ok(Math.abs(d[8] - 0.2) < 1e-6);                         // B of pixel 0
  const n = c.toTensorData(rgba, 2, true);
  assert.ok(Math.abs(n[0] - (1 - 0.485) / 0.229) < 1e-5);
});
test('decode maps normalized cx,cy,w,h of a tile back to original pixels and keeps raw scores', () => {
  const numQueries = 2, numClasses = 91, logits = new Float32Array(numQueries * numClasses).fill(-10);
  logits[0 * numClasses + 1] = 0;      // person score 0.5
  logits[1 * numClasses + 37] = 2;     // ball score ~0.88
  const boxes = new Float32Array([0.5, 0.5, 0.25, 0.5, 0.1, 0.2, 0.02, 0.04]);
  const region = {id: 't01', x: 640, y: 0, w: 640, h: 360};
  const out = c.decodeCandidates({logits, boxes, numQueries, numClasses, region});
  assert.equal(out.length, 2);
  assert.deepEqual(out[0].bbox_px, [880, 90, 1040, 270]);
  assert.equal(out[0].raw_class, 'person'); assert.equal(out[0].score, 0.5);
  assert.deepEqual(out[1].bbox_px.map(Math.round), [698, 65, 710, 79]);
  assert.equal(out[1].raw_class, 'sports_ball');
  assert.throws(() => c.decodeCandidates({logits, boxes, numQueries, numClasses: 37, region}));
});
test('scores below the floor are not recorded', () => {
  const logits = new Float32Array(91).fill(-5), boxes = new Float32Array([.5, .5, .1, .1]);
  assert.equal(c.decodeCandidates({logits, boxes, numQueries: 1, numClasses: 91, region: c.inputRegions('full')[0]}).length, 0);
});
test('pickOutputs finds boxes by last dim 4 and refuses unknown layouts', () => {
  assert.deepEqual(c.pickOutputs({dets: {dims: [1, 300, 4]}, labels: {dims: [1, 300, 91]}}), {boxes: 'dets', logits: 'labels'});
  assert.throws(() => c.pickOutputs({a: {dims: [1, 300, 91]}}));
});
test('clip, iou, class-wise nms', () => {
  assert.deepEqual(c.clipBox([-5, 10, 1300, 800]), [0, 10, 1280, 720]);
  assert.equal(c.clipBox([1290, 0, 1300, 5]), null);
  assert.equal(c.iou([0, 0, 10, 10], [5, 0, 15, 10]), 50 / 150);
  const a = {raw_class: 'person', score: .9, bbox_px: [0, 0, 10, 10]}, b = {raw_class: 'person', score: .5, bbox_px: [1, 0, 11, 10]};
  const ball = {raw_class: 'sports_ball', score: .4, bbox_px: [1, 0, 11, 10]};
  assert.deepEqual(c.nms([b, a, ball]), [a, ball]);
});
test('ignore regions flag the camera clock and watermark only', () => {
  assert.equal(c.ignoreRegionOf([100, 680, 120, 700]), 'camera_clock');
  assert.equal(c.ignoreRegionOf([1150, 660, 1180, 690]), 'watermark');
  assert.equal(c.ignoreRegionOf([600, 300, 610, 310]), null);
});
test('ball selection: continuity first, else highest score; ignores low scores and ignore regions', () => {
  const mk = (x, s, ign = null) => ({raw_class: 'sports_ball', score: s, bbox_px: [x, 100, x + 6, 106], in_ignore_region: ign});
  const far = mk(900, .9), near = mk(510, .4), low = mk(505, .2), wm = mk(1150, .99, 'watermark');
  assert.equal(c.selectBall([far, near, low, wm], [500, 103]), near);
  assert.equal(c.selectBall([far, near, low, wm], null), far);
  assert.equal(c.selectBall([low], null), null);
});
test('height buckets match the experiment split', () => {
  assert.equal(c.heightBucket([0, 0, 5, 39]), '<40');
  assert.equal(c.heightBucket([0, 0, 5, 120]), '40-120');
  assert.equal(c.heightBucket([0, 0, 5, 121]), '>120');
});
test('experiment 2 grids: square tiles cover the frame, overlap >= 15%, scale >= 1, no distortion', () => {
  for (const [mode, n, scale] of [['sq560', 6, 1], ['sq420', 12, 560 / 420]]) {
    const r = c.inputRegions(mode), st = c.gridStats(r);
    assert.equal(st.tiles, n);
    assert.ok(st.overlapX >= 0.15 && st.overlapY >= 0.15, JSON.stringify(st));
    assert.ok(Math.abs(st.scaleX - scale) < 1e-9 && st.scaleX === st.scaleY);
    assert.equal(Math.min(...r.map(t => t.x)), 0); assert.equal(Math.max(...r.map(t => t.x + t.w)), 1280);
    assert.equal(Math.min(...r.map(t => t.y)), 0); assert.equal(Math.max(...r.map(t => t.y + t.h)), 720);
  }
});
test('truncated candidates at interior tile edges are dropped, frame edges kept', () => {
  const regions = c.inputRegions('sq560');            // g00: x0..560, g01: x360..920
  const inner = {region: 'g00', bbox_px: [500, 100, 560, 200]};   // touches g00 right edge (interior)
  const frameEdge = {region: 'g00', bbox_px: [0, 100, 40, 200]};  // touches frame left edge
  const whole = {region: 'g01', bbox_px: [500, 100, 560, 200]};   // same object fully inside g01
  assert.deepEqual(c.dropTruncated([inner, frameEdge, whole], regions), [frameEdge, whole]);
});
test('global NMS merges duplicate small balls by center distance and persons by IoU', () => {
  const b1 = {raw_class: 'sports_ball', score: .6, bbox_px: [100, 100, 108, 108]};
  const b2 = {raw_class: 'sports_ball', score: .4, bbox_px: [103, 103, 110, 111]};   // IoU 0.26 < 0.3, center 3.9px apart: merged by distance rule
  const b3 = {raw_class: 'sports_ball', score: .5, bbox_px: [300, 100, 308, 108]};
  const p1 = {raw_class: 'person', score: .9, bbox_px: [100, 100, 140, 200]}, p2 = {raw_class: 'person', score: .8, bbox_px: [102, 100, 142, 200]};
  assert.ok(c.iou(b1.bbox_px, b2.bbox_px) < 0.3);
  assert.deepEqual(c.globalNms([b2, b1, b3, p2, p1]), [p1, b1, b3]);
});
