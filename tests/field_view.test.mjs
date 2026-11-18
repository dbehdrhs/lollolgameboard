import test from 'node:test';
import assert from 'node:assert/strict';
import * as V from '../app/field_view.mjs';
import {freshProject, validateProject, clone} from '../app/model.mjs';
const d = {length: 83.4, width: 44.6, box_depth: 16.56, box_width: 39.49, goal_area_depth: 5.52, goal_area_width: 17.94, spot: 11.04, arc_r: 9.18, circle_r: 9.58, goal_width: 7.32};

test('field: right goal on the right, halfway in the middle, camera side down, aspect kept', () => {
  const [u0, v0] = V.toBoard(0, 0, d), [um, vm] = V.toBoard(41.7, 0, d), [, vn] = V.toBoard(10, 20, d);
  assert.ok(u0 > 0.9 && Math.abs(v0 - 0.5) < 1e-9);
  assert.ok(Math.abs(um - 0.5) < 1e-9 && Math.abs(vm - 0.5) < 1e-9);
  assert.ok(vn > 0.5);
  const k = V.boardScale(d);
  assert.ok(d.length * k <= 0.94 * 105 + 1e-9 && d.width * k <= 0.9 * 68 + 1e-9);
});

test('field: lines include touchlines, halfway, circle and both halves', () => {
  const lines = V.pitchLines(d);
  assert.equal(lines.length, 3 + 2 * 4);
  for (const l of lines) for (const [x, y] of l) assert.ok(x >= -5 && x <= 105 && y >= -5 && y <= 105);
});

test('field: frame lookup and status outside the processed range', () => {
  const doc = {quarter: 1, start_frame: 100, end_frame: 102, dims_assumed: d, frames: [{i: 100, o: []}, {i: 101, sus: 1, o: []}, {i: 102, o: []}]};
  assert.equal(V.frameOfField(doc, 101).i, 101);
  assert.equal(V.frameOfField(doc, 99), null);
  assert.match(V.fieldStatus({enabled: true, quarter: 1, frame: 500, doc, f: null}), /위치 없음/);
  assert.doesNotMatch(V.fieldStatus({enabled: true, quarter: 1, frame: 500, doc, f: null}), /화면 기준/);
  assert.match(V.fieldStatus({enabled: true, quarter: 1, frame: 7600, doc, f: null, index: {ranges: {1: {start_frame: 0, end_frame: 35612}}, protected: [[7500, 7749]], clips: []}}), /평가 보호 구간/);
  assert.match(V.fieldStatus({enabled: true, quarter: 3, frame: 100, doc, f: null, index: {ranges: {1: {start_frame: 0, end_frame: 35612}}, protected: [], clips: []}}), /있는 쿼터: 1Q/);
  assert.match(V.fieldStatus({enabled: true, quarter: 1, frame: 101, doc, f: doc.frames[1]}), /보정 의심/);
  assert.equal(V.fieldStatus({enabled: false}), '');
  assert.match(V.FIELD_WARNING, /자동 추정/); assert.match(V.FIELD_WARNING, /사용자 치수/);   // v5.4(1·2Q)
  assert.match(V.FIELD_WARNING, /발 접점 아님/); assert.match(V.FIELD_WARNING, /위치 없음/); assert.match(V.FIELD_WARNING, /먼 쪽 위치 보정/);
  assert.equal(V.dimsLabel({dims_label_ko: '사용자 제공 치수(대략 95×56m)'}), '사용자 제공 치수(대략 95×56m)');
  assert.equal(V.dimsLabel({}), '가정 치수');   // v5.1 이전 자료는 이전 표기
});

test('model: user field dimensions are optional, validated and kept', () => {
  const videos = [1, 2, 3, 4].map(quarter => ({quarter, duration: 1500}));
  const p = freshProject(); p.field.length = 90; p.field.box_depth = 16.5;
  const v = validateProject(clone(p), videos);
  assert.equal(v.field.length, 90); assert.equal(v.field.width, null);
  const old = clone(p); delete old.field; assert.equal(validateProject(old, videos).field.length, null);
  const bad = clone(p); bad.field.width = 0; assert.throws(() => validateProject(bad, videos));
});

test('calibration: landmarks mirror for the far goal and DLT recovers a known homography', () => {
  const lm = V.landmarks(d);
  assert.ok(lm.length >= 20);
  const r = lm.find(x => x.name.startsWith('오른쪽 골 페널티')), l = lm.find(x => x.name.startsWith('왼쪽 골 페널티'));
  assert.ok(Math.abs(r.X + l.X - d.length) < 1e-6);
  const Htrue = [0.05, 0.01, -20, -0.004, 0.09, -30, 0.00002, 0.0009, 1];
  const img = [[100, 400], [900, 380], [1200, 600], [300, 700], [640, 500]];
  const field = img.map(p => V.applyH(Htrue, p));
  const H = V.homography(img, field);
  for (const p of img) { const a = V.applyH(H, p), b = V.applyH(Htrue, p); assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6); }
  assert.equal(V.homography(img.slice(0, 3), field.slice(0, 3)), null);
});

test('field: excluded (calibration failed) frames fall back with a clear message', () => {
  const doc = {quarter: 2, start_frame: 0, end_frame: 100, dims_assumed: d, frames: [{i: 0, o: []}]};
  const index = {ranges: {2: {start_frame: 0, end_frame: 100}}, protected: [], clips: []};
  assert.match(V.fieldStatus({enabled: true, quarter: 2, frame: 50, doc, f: null, index, loaded: true}), /보정이 실패해 제외/);
  assert.match(V.fieldStatus({enabled: true, quarter: 2, frame: 50, doc: null, f: null, index, loaded: false}), /불러오는 중/);
});

test('speed: nearest step lookup and summary (track-ID unit, approximate)', () => {
  const sdoc = {speed: {'0:1': [[10, 5.0, 0], [15, 12.3, 1], [20, 7.1, 0]]},
    ids: {'0:1': {team: 'team1', clean: {distance_m: 30, time_s: 10, max_kmh_1s: 14.2}, all: {distance_m: 40}}, '0:2': {team: 'team2', clean: {distance_m: 50, time_s: 0, max_kmh_1s: 0}, all: {distance_m: 5}}},
    team_totals: {team1: {clean: {ids: 1, distance_m: 30, time_s: 10}, all: {distance_m: 40}}}, stats: {filtered_pct: 0.4}};
  assert.deepEqual(V.speedAt(sdoc, '0:1', 16), {kmh: 12.3, sus: true, far: false});
  assert.deepEqual(V.speedAt(sdoc, '0:1', 9), {kmh: 5.0, sus: false, far: false});
  assert.equal(V.speedAt(sdoc, '0:1', 40), null);
  assert.equal(V.speedAt({speed: {'0:1': [[10, 30.2, 0, 1]]}}, '0:1', 10).far, true);   // 먼 쪽 걸음 표시
  assert.match(V.speedTitle({kmh: 30.2, sus: false, far: true}), /먼 쪽: 속도 생략/);
  assert.doesNotMatch(V.speedTitle({kmh: 30.2, sus: false, far: true}), /30\.2/);
  assert.match(V.speedTitle({kmh: 6.1, sus: true, far: false}), /6\.1 km\/h.*보정 의심/);
  const s2 = V.speedSummary({ids: {'0:1': {team: 'team1', clean: {distance_m: 100, time_s: 60, max_kmh_1s: 20, far_distance_m: 40}, all: {distance_m: 120}}},
    team_totals: {team1: {clean: {ids: 1, distance_m: 100, time_s: 60, far_distance_m: 40}, all: {distance_m: 120}}}, stats: {filtered_pct: 3}});
  assert.equal(s2.farPct, 40); assert.equal(s2.ids[0].farPct, 40);
  assert.match(V.SPEED_NOTE, /참고값\(과대 가능\)/);
  assert.equal(V.speedAt(sdoc, '9:9', 10), null);
  const sm = V.speedSummary(sdoc);
  assert.equal(sm.ids.length, 1); assert.equal(sm.ids[0].key, '0:1');   // 보인 시간 0인 ID는 표에서 뺀다
  assert.equal(sm.teams[0].allM, 40); assert.equal(sm.filteredPct, 0.4);
  assert.match(V.SPEED_NOTE, /추적 ID 단위/); assert.match(V.SPEED_NOTE, /근사·자동 추정/);
});

test('field: view clipped to the pitch and fan ends from the camera', () => {
  const d = {length: 95, width: 56};
  const v = V.clipToPitch([[10, 25], [60, 25], [80, -90], [-20, -90]], d, 1);   // 지평선 너머로 길게 뻗은 시야
  assert.ok(v.length >= 4);
  assert.ok(v.every(([X, Y]) => X >= -1.001 && X <= 96.001 && Y >= -29.001 && Y <= 29.001));
  assert.ok(v.some(([, Y]) => Math.abs(Y + 29) < 1e-6));                          // 먼 터치라인(+1m)에서 끝남
  assert.deepEqual(V.clipToPitch([[200, 0], [210, 0], [210, 10]], d), []);
  const ends = V.fanEnds([47.5, 30], v);
  assert.equal(ends.length, 2); assert.notDeepEqual(ends[0], ends[1]);
});
