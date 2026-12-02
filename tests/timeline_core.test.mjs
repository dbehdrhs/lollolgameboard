import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../app/timeline_core.mjs';
import {freshProject, validateProject} from '../app/model.mjs';

test('view window: all shows the quarter, zoom centres on the playhead and stays inside the quarter', () => {
  assert.deepEqual(T.viewWindow(1445, null, 300), {start: 0, end: 1445});
  assert.deepEqual(T.viewWindow(1445, 30, 300), {start: 285, end: 315});
  assert.deepEqual(T.viewWindow(1445, 120, 10), {start: 0, end: 120});
  assert.deepEqual(T.viewWindow(1445, 120, 1440), {start: 1325, end: 1445});
  assert.deepEqual(T.viewWindow(20, 30, 10), {start: 0, end: 20});      // 쿼터보다 긴 창은 전체
});

test('follow: the window pages forward past 90 %, recentres when the playhead jumps outside', () => {
  const w = {start: 100, end: 130};
  assert.equal(T.followWindow(w, 120, 1445, 30), w);
  assert.deepEqual(T.followWindow(w, 128, 1445, 30), {start: 125, end: 155});
  assert.deepEqual(T.followWindow(w, 600, 1445, 30), {start: 585, end: 615});
  assert.deepEqual(T.followWindow(w, 50, 1445, 30), {start: 35, end: 65});
});

test('30 s view is 0.1 s per px or finer at 1440 and 390 track widths (AC8)', () => {
  for (const width of [641, 318]) { const w = T.viewWindow(1445, 30, 700); assert.ok((w.end - w.start) / width <= 0.1, String(width)); }
  const w = {start: 0, end: 30};
  assert.equal(T.timeToX(15, w, 300), 150); assert.equal(T.xToTime(150, w, 300), 15); assert.equal(T.xToTime(-5, w, 300), 0);
});

test('drag range: ordered, at least 0.2 s, clamped to the quarter', () => {
  assert.deepEqual(T.dragRange(68, 60, 1445), {a: 60, b: 68});
  assert.deepEqual(T.dragRange(60, 60.05, 1445), {a: 60, b: 60.2});
  assert.deepEqual(T.dragRange(1444.95, 1445, 1445), {a: 1444.8, b: 1445});
  assert.deepEqual(T.dragRange(-3, 5, 1445), {a: 0, b: 5});
});

test('handles: crossing swaps A and B, minimum length kept; band keeps its length', () => {
  assert.deepEqual(T.moveEdge({a: 60, b: 68}, 'a', 62, 1445), {a: 62, b: 68, edge: 'a'});
  assert.deepEqual(T.moveEdge({a: 60, b: 68}, 'a', 70, 1445), {a: 68, b: 70, edge: 'b'});
  assert.deepEqual(T.moveEdge({a: 60, b: 68}, 'b', 59, 1445), {a: 59, b: 60, edge: 'a'});
  assert.deepEqual(T.moveEdge({a: 60, b: 68}, 'b', 60.1, 1445), {a: 60, b: 60.2, edge: 'b'});
  assert.deepEqual(T.shiftRange({a: 60, b: 68}, 0.5, 1445), {a: 60.5, b: 68.5});
  assert.deepEqual(T.shiftRange({a: 2, b: 10}, -5, 1445), {a: 0, b: 8});
  assert.deepEqual(T.shiftRange({a: 1440, b: 1444}, 5, 1445), {a: 1441, b: 1445});
});

test('pins: tag letter, close pins merge into a cluster, pins outside the window are left out', () => {
  assert.equal(T.tagLetter('공격'), '공'); assert.equal(T.tagLetter('수비 전환'), '전'); assert.equal(T.tagLetter('슈팅'), '슛'); assert.equal(T.tagLetter('새 태그'), '새');
  const s = [{id: 'a', time: 60}, {id: 'b', time: 300}, {id: 'c', time: 305}, {id: 'd', time: 900}, {id: 'e', time: 2000}];
  const g = T.clusterPins(s, {start: 0, end: 1445}, 640, 16);
  assert.deepEqual(g.map(x => x.items.map(i => i.id)), [['a'], ['b', 'c'], ['d']]);
  assert.deepEqual(T.clusterPins(s, {start: 290, end: 320}, 640, 16).map(x => x.items.length), [1, 1]);
});

test('saved range lanes: overlapping ranges go to separate lanes, at most 3 lanes then overflow', () => {
  const r = [{a: 0, b: 10}, {a: 5, b: 15}, {a: 20, b: 30}, {a: 6, b: 8}, {a: 7, b: 9}];
  const L = T.layoutLanes(r, 3);
  const lane = i => L.placed.find(p => p.index === i)?.lane;
  assert.equal(lane(0), 0); assert.equal(lane(1), 1); assert.equal(lane(2), 0); assert.equal(lane(3), 2);
  assert.deepEqual(L.overflow.map(o => o.index), [4]); assert.equal(L.lanes, 3);
});

test('colours: six, rotate in save order, distinct from team/ball/accent colours; glyphs number past six', () => {
  assert.equal(T.RANGE_COLORS.length, 6);
  const avoid = ['#ff5fa2', '#ffffff', '#ffe14d', '#c9c9c9', '#00d4ff', '#81dacb', '#f1c784'];
  for (const c of T.RANGE_COLORS) assert.ok(!avoid.includes(c.hex.toLowerCase()));
  assert.equal(T.nextColor([]), 0); assert.equal(T.nextColor(new Array(7)), 1);
  assert.equal(T.rangeGlyph(0), '①'); assert.equal(T.rangeGlyph(6), '7');
  assert.equal(T.defaultRangeName(1, 60, 68), '구간 1 (01:00–01:08)');
});

test('ticks: 5 min across the quarter, 10 s in the 2 min view, 2 s in the 30 s view', () => {
  assert.deepEqual(T.ticks({start: 0, end: 1445}), [0, 300, 600, 900, 1200]);
  assert.equal(T.ticks({start: 100, end: 220})[0], 100); assert.equal(T.ticks({start: 100, end: 220})[1], 110);
  assert.deepEqual(T.ticks({start: 101, end: 107}), [102, 104, 106]);
});

test('data quality row: only ball-unknown runs of 10 s or more (sample-gap approximation)', () => {
  const rows = [[0, 0], [5, 2], [255, 2], [260, 0], [300, 2], [400, 0], [500, 2], [800, 2]];
  assert.deepEqual(T.unknownSpans({rows}, 25, 10), [{a: 0.2, b: 10.4}, {a: 20, b: 32}]);
  assert.deepEqual(T.unknownSpans(null), []);
});

test('info line text', () => {
  const f = t => t.toFixed(2);
  assert.equal(T.rangeInfo({a: 60, b: 68, on: true}, f), '구간 60.00–68.00 (8.00초) · 반복 켜짐');
  assert.match(T.rangeInfo({a: 60, b: null, on: false}, f), /^A 60.00 · B를 정하면/);
  assert.equal(T.rangeInfo({a: null, b: null, on: false}, f), '');
});

test('project JSON: ranges is optional and validated; old projects have no field (backward compatible)', () => {
  const p = freshProject(), videos = [{quarter: 2, duration: 1445}];
  assert.equal('ranges' in validateProject(JSON.parse(JSON.stringify(p)), videos).quarters[2], false);
  p.quarters[2].ranges = [{id: 'r_1', name: '구간 1 (01:00–01:08)', a: 60, b: 68, color: 0}];
  assert.deepEqual(validateProject(JSON.parse(JSON.stringify(p)), videos).quarters[2].ranges, p.quarters[2].ranges);
  for (const bad of [{b: 60}, {color: 6}, {color: 1.5}, {b: 1500}, {name: ''}, {name: 'x'.repeat(101)}]) {
    const q = JSON.parse(JSON.stringify(p)); Object.assign(q.quarters[2].ranges[0], bad);
    assert.throws(() => validateProject(q, videos), undefined, JSON.stringify(bad));
  }
});
