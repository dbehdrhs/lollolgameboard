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
  assert.match(V.fieldStatus({enabled: true, quarter: 1, frame: 101, doc, f: {...doc.frames[1], gh: 2}}), /골 근처 위치 불확실 2명/);   // v5.5c 숨긴 골 뒤 점
  assert.doesNotMatch(V.fieldStatus({enabled: true, quarter: 1, frame: 101, doc, f: doc.frames[1]}), /골 근처/);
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

test('heldObjects: 짧은 끊김만 이어 보여 주고 위치는 그대로(깜빡임, 2026-11-20)', () => {
  const P = (key, X) => ({k: 'p', key, id: 1, X, Y: 0, s: .5});
  const F = {};
  F[10] = {i: 10, o: [P('0:1', 5), {k: 'b', X: 1, Y: 2, conf: 'obs'}]};
  F[11] = {i: 11, o: []}; F[12] = {i: 12, o: []};
  F[13] = {i: 13, o: [P('0:1', 7)]};
  F[20] = {i: 20, o: [P('0:2', 9)]};               // 끝난 추적: 뒤에 안 나옴
  for (let i = 21; i <= 26; i++) F[i] = {i, o: []};
  F[30] = {i: 30, o: [{k: 'b', X: 3, Y: 3, conf: 'obs'}]};
  for (let i = 31; i <= 37; i++) F[i] = {i, o: []};
  F[38] = {i: 38, o: [{k: 'b', X: 4, Y: 4, conf: 'low'}]};
  const at = i => F[i] || null;
  const h11 = V.heldObjects(at, 11, F[11]);
  assert.deepEqual(h11.find(o => o.k === 'p'), {...P('0:1', 5), held: 'est'});      // 직전 위치 그대로, 추정 표시
  assert.equal(h11.find(o => o.k === 'b').held, 'sample');                          // 5fps 샘플 사이는 같은 관측
  assert.equal(V.heldObjects(at, 22, F[22]).filter(o => o.k === 'p').length, 0);    // 다시 안 나오는 추적은 잇지 않음
  assert.equal(V.heldObjects(at, 35, F[35]).find(o => o.k === 'b').held, 'interp');  // 샘플 하나 빠진 공백은 추정
  assert.equal(V.heldObjects(at, 35, F[35]).find(o => o.k === 'b').X, 3);
  assert.equal(V.heldObjects(at, 25, F[25]).filter(o => o.k === 'b').length, 0);     // 뒤에 공이 없으면 잇지 않음(9프레임 안)
  assert.equal(V.heldObjects(at, 13, F[13]).filter(o => o.k === 'p').length, 0);    // 있는 선수 점은 그대로(덧붙이지 않음)
});

// ---- 작전판 움직임 P1: motionObjects(표시만) ----
const mkFrames = (n, fn, {sus = () => 0, missing = () => false} = {}) => {
  const F = new Map();
  for (let i = 0; i < n; i++) if (!missing(i)) F.set(i, {i, sus: sus(i), o: fn(i).filter(Boolean)});
  return [F, j => F.get(j) || null];
};
const P = (key, X, Y) => ({k: 'p', key, id: +key.split(':')[1], X, Y, s: 0.8});
const Bl = (X, Y, conf = 'obs') => ({k: 'b', X, Y, conf});
const near = (a, b, e = 1e-6) => Math.abs(a - b) <= e;

test('motionObjects: constant-velocity player is shown exactly where observed (no lag)', () => {
  const [F, at] = mkFrames(40, i => [P('0:1', 10 + 0.2 * i, 5 - 0.1 * i)]);
  for (const i of [3, 20, 36]) {
    const o = V.motionObjects(at, i, F.get(i)).find(x => x.key === '0:1');
    assert.ok(near(o.X, 10 + 0.2 * i, 1e-9) && near(o.Y, 5 - 0.1 * i, 1e-9));
    assert.equal(o.obsX, F.get(i).o[0].X);
  }
});

test('motionObjects: standing player jitter is reduced, offset capped, data untouched', () => {
  const noise = i => [0.3, -0.25, 0.1, -0.35, 0.2, -0.05, 0.28, -0.3][i % 8];
  const [F, at] = mkFrames(60, i => [P('0:1', 20 + noise(i), -3 + noise(i + 3))]);
  const before = JSON.stringify([...F.values()]);
  const xs = [], raw = [];
  for (let i = 10; i < 50; i++) { const o = V.motionObjects(at, i, F.get(i))[0]; xs.push(o.X); raw.push(o.obsX); }
  const sd = a => { const m = a.reduce((s, v) => s + v, 0) / a.length; return Math.sqrt(a.reduce((s, v) => s + (v - m) ** 2, 0) / a.length); };
  assert.ok(sd(xs) < sd(raw) / 3, `${sd(xs)} vs ${sd(raw)}`);
  assert.equal(JSON.stringify([...F.values()]), before);
  // 한 프레임 큰 튐: 표시가 원관측에서 maxOffset 넘게 벗어나지 않는다
  const [G, gat] = mkFrames(30, i => [P('0:1', i === 15 ? 40 : 20, 0)]);
  const o = V.motionObjects(gat, 15, G.get(15))[0];
  assert.ok(Math.hypot(o.X - 40, o.Y) <= V.MOTION.maxOffset + 1e-9 && o.X < 40);
});

test('motionObjects: short gaps are bridged linearly as est, but not across sus change, missing frames or another id', () => {
  const [F, at] = mkFrames(40, i => [i >= 10 && i <= 14 ? null : P('0:1', i * 0.2, 0), P('0:2', 30, 0)]);
  const o = V.motionObjects(at, 12, F.get(12)).find(x => x.key === '0:1');
  assert.equal(o.held, 'est'); assert.ok(near(o.X, 2.4, 1e-9));
  const [G, gat] = mkFrames(40, i => [i >= 10 && i <= 14 ? null : P('0:1', 5, 0)], {sus: i => +(i >= 13)});
  assert.ok(!V.motionObjects(gat, 12, G.get(12)).some(x => x.key === '0:1'));   // 뒤쪽이 sus라 잇지 않음
  const [H, hat] = mkFrames(40, i => [i >= 10 && i <= 14 ? null : P('0:1', 5, 0)], {missing: i => i === 13});
  assert.ok(!V.motionObjects(hat, 12, H.get(12)).some(x => x.key === '0:1'));   // 사이 프레임 자료 없음(위치 없음)
  const [K, kat] = mkFrames(40, i => [i < 10 ? P('0:1', 5, 0) : i > 14 ? P('0:3', 5.5, 0) : null]);
  assert.ok(!V.motionObjects(kat, 12, K.get(12)).some(x => x.k === 'p'));      // 다른 ID는 잇지 않음
  const [L, lat] = mkFrames(60, i => [i >= 10 && i <= 25 ? null : P('0:1', 5, 0)]);
  assert.ok(!V.motionObjects(lat, 18, L.get(18)).some(x => x.key === '0:1'));   // personGap(10) 넘는 공백
});

test('motionObjects: ball is interpolated between 0.2 s samples, never smoothed, and not joined at impossible speed', () => {
  const [F, at] = mkFrames(30, i => [i % 5 === 0 ? Bl(i, 2 * (i % 10 === 0 ? 1 : -1)) : null]);
  const s = V.motionObjects(at, 10, F.get(10)).find(x => x.k === 'b');
  assert.equal(s, F.get(10).o[0]);                                                 // 샘플 프레임 = 원관측 그대로
  const m = V.motionObjects(at, 12, F.get(12)).find(x => x.k === 'b');
  assert.equal(m.held, 'sample'); assert.ok(near(m.X, 12) && near(m.Y, 2 - 4 * 2 / 5));
  const [G, gat] = mkFrames(30, i => [i === 10 ? Bl(10, 0) : i === 20 ? Bl(16, 0, 'low') : null]);   // 샘플 하나 빠짐
  const g = V.motionObjects(gat, 15, G.get(15)).find(x => x.k === 'b');
  assert.equal(g.held, 'interp'); assert.ok(near(g.X, 13)); assert.equal(g.conf, 'low');
  const [H, hat] = mkFrames(30, i => [i === 10 ? Bl(10, 0) : i === 15 ? Bl(60, 0) : null]);   // 50 m / 0.2 s: 다른 공
  const h = V.motionObjects(hat, 12, H.get(12)).find(x => x.k === 'b');
  assert.equal(h.held, 'stay'); assert.equal(h.X, 10);
  const [K, kat] = mkFrames(30, i => [i === 10 ? Bl(10, 0) : null, i === 15 ? null : null], {sus: i => +(i >= 15)});
  assert.equal(V.motionObjects(kat, 16, K.get(16)).find(x => x.k === 'b'), undefined);
});

test('motionObjects: gap bridge respects human speed limit (no joining across ID switch / coordinate step)', () => {
  const [F, at] = mkFrames(40, i => [i >= 10 && i <= 14 ? null : P('0:1', i < 10 ? 5 : 15, 0)]);   // 6프레임에 10 m = 41.7 m/s
  for (const i of [10, 12, 14]) {   // 미끄러지지 않고 직전 위치에 멈춤(사라지지도 않음)
    const o = V.motionObjects(at, i, F.get(i)).find(x => x.key === '0:1');
    assert.equal(o.held, 'est'); assert.ok(o.stay); assert.ok(near(o.X, 5, 1e-9));
  }
  assert.ok(near(V.motionObjects(at, 15, F.get(15)).find(x => x.key === '0:1').X, 15, 1e-9));   // 공백 끝: 새 위치
  const [G, gat] = mkFrames(40, i => [i >= 10 && i <= 14 ? null : P('0:1', i < 10 ? 5 : 7, 0)]);   // 2 m / 0.24 s = 8.3 m/s
  assert.equal(V.motionObjects(gat, 12, G.get(12)).find(x => x.key === '0:1').held, 'est');
});

test('fieldStatus: goal-check excluded seconds get their own reason; warning names v5.5d', () => {
  const index = {ranges: {3: {start_frame: 0, end_frame: 30000, goal_excluded_sec: [100]}}, protected: []};
  assert.equal(V.fieldStatus({enabled: true, quarter: 3, frame: 2510, doc: null, f: null, index, loaded: true}), V.GOAL_EXCLUDED);
  assert.match(V.fieldStatus({enabled: true, quarter: 3, frame: 2600, doc: null, f: null, index, loaded: true}), /보정이 실패/);
  assert.match(V.FIELD_WARNING, /v5\.5d\(3·4Q\)/);
});

// #17(2026-11-25): 지평선 위쪽 화면 테두리가 카메라 뒤로 뒤집혀 시야가 X자로 꼬이고 부채꼴이 카메라 옆에서 끝나던 문제.
const cross17 = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
function selfCross17(poly) {
  const n = poly.length, x = (p1, p2, p3, p4) => cross17(p3, p4, p1) * cross17(p3, p4, p2) < -1e-9 && cross17(p1, p2, p3) * cross17(p1, p2, p4) < -1e-9;
  for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) if (!(i === 0 && j === n - 1) && x(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n])) return true;
  return false;
}
test('field #17: points flipped behind the camera are dropped, view is not twisted, fan lines run straight to the far side', () => {
  const d = {length: 95, width: 56}, cam = [47.91, 30.3];
  // 3Q 7165프레임(4:46.6) 실제 자료: 16점 중 6점이 카메라 뒤(Y > 30.3)로 뒤집혀 있다.
  const raw = [[-39.9, 50.2], [52.1, 28.1], [49.8, 27.1], [47.5, 25.8], [45.1, 24.7], [44.5, 21.2], [43, 15.3], [32.5, -23.8], [28.6, -63.2], [69.5, -62.7], [107.8, -42.5], [13.8, 48.9], [-2.2, 45.3], [-38.7, 54.9], [-39, 53.5], [-39.4, 51.9]];
  assert.ok(selfCross17(V.clipToPitch(raw, d, 1)), '고치기 전: 꼬인 시야(재현)');
  const before = V.fanEnds(cam, V.clipToPitch(raw, d, 1));
  assert.ok(before.every(([, Y]) => Y > 28), '고치기 전: 부채꼴 두 끝이 모두 가까운 터치라인(재현)');
  const front = V.frontView(cam, raw);
  assert.ok(front.every(([, Y]) => Y < cam[1]), '카메라 뒤 점 없음');
  const vis = V.clipToPitch(front, d, 1);
  assert.ok(vis.length >= 4 && !selfCross17(vis), '꼬이지 않음');
  assert.ok(vis.some(([, Y]) => Math.abs(Y + 29) < 1e-6), '먼 터치라인까지 닿음');
  const ends = V.fanEnds(cam, vis, 0.5), rays = ends.map(e => V.rayExit(cam, e, d, 1));
  // 선은 시야의 먼 쪽 꼭짓점을 지나고, 끝점은 시야 가까이(3m 안)에 있다(가까운 아래 모서리 방향으로 늘려 시야 밖으로 벌어지지 않음).
  for (const [k, r] of rays.entries()) {
    const e = ends[k], c = (e[0] - cam[0]) * (r[1] - cam[1]) - (e[1] - cam[1]) * (r[0] - cam[0]);
    assert.ok(Math.abs(c) < 1e-6, '카메라·꼭짓점·끝점이 한 직선');
    assert.ok(Math.min(...vis.map(p => Math.hypot(p[0] - r[0], p[1] - r[1]))) < 3, `부채꼴 끝이 시야 가까이: ${r}`);
  }
  const wide = V.fanEnds(cam, vis).map(e => V.rayExit(cam, e, d, 1));   // 고치기 전 방식(모든 꼭짓점)은 시야 밖으로 벌어짐(재현)
  assert.ok(wide.some(r => Math.min(...vis.map(p => Math.hypot(p[0] - r[0], p[1] - r[1]))) > 3));
  for (const [X, Y] of rays) assert.ok(Math.abs(Y + 29) < 1e-6 || Math.abs(X + 1) < 1e-6 || Math.abs(X - 96) < 1e-6, `부채꼴 끝이 먼 쪽 경계: ${X},${Y}`);
  assert.ok(rays[0][0] !== rays[1][0], '두 선이 서로 다른 방향');
  // 정상 프레임은 그대로 둔다.
  const ok = [[10, 20], [60, 20], [80, -60], [-20, -60]];
  assert.deepEqual(V.frontView(cam, ok), ok);
  // 앞쪽 점이 3개 미만이면 시야 없음.
  assert.deepEqual(V.frontView(cam, [[0, 40], [10, 50], [20, 10], [30, 60]]), []);
});
test('field #17: rayExit extends the ray from the camera to the far pitch boundary', () => {
  const d = {length: 95, width: 56}, cam = [47.91, 30.3];
  const [X, Y] = V.rayExit(cam, [47.91, 20], d, 1);            // 정면: 먼 터치라인(+1m)
  assert.ok(Math.abs(X - 47.91) < 1e-9 && Math.abs(Y + 29) < 1e-9);
  const s = V.rayExit(cam, [57.6, 26.9], d, 1);                 // 1Q 7165 오른쪽 아래 모서리 → 왼쪽 골라인 쪽 경계
  assert.ok(Math.abs(s[0] - 96) < 1e-9 && s[1] < 26.9);
  assert.deepEqual(V.rayExit(cam, [47.91, 40], d, 1), [47.91, 40]);   // 경기장 반대쪽(카메라 뒤)은 늘리지 않음
});

// ---- #22 공 추적 자료(실측/추정/위치 불명) ----
test('ball track: exact rows, interpolation between samples, unknown and far jumps', () => {
  const ix = V.ballTrackIndex({params: {R0: 2.5}, rows: [
    [100, 0, 10, 0, 0, 'b2t_obs', 0.8], [105, 0, 11, 0, 0, 'b2t_obs', 0.8], [110, 1, 12, 0, 3.5, 'occluded', null],
    [115, 2, null, null, null, 'deflect', null], [120, 0, 50, 0, 0, 'E', 0.2], [125, 0, 90, 0, 0, 'b2t_obs', 0.9]]});
  assert.deepEqual(V.trackBallAt(ix, 100), {k: 'b', X: 10, Y: 0, conf: 'obs', src: 'b2t_obs'});
  const mid = V.trackBallAt(ix, 102);
  assert.equal(mid.conf, 'obs'); assert.ok(Math.abs(mid.X - 10.4) < 1e-9);
  const est = V.trackBallAt(ix, 108);                         // obs → est 사이: 추정, 반경 보간(최소 R0)
  assert.equal(est.conf, 'est'); assert.ok(est.r >= 2.5 && est.r <= 3.5);
  assert.deepEqual(V.trackBallAt(ix, 115), {k: 'bu', why: 'deflect'});
  assert.equal(V.trackBallAt(ix, 112).conf, 'est');           // est ↔ unknown: 가까운 행
  assert.equal(V.trackBallAt(ix, 114).k, 'bu');
  assert.equal(V.trackBallAt(ix, 120).conf, 'low');           // 점수 0.3 미만 = 낮은 신뢰
  assert.equal(V.trackBallAt(ix, 122).X, 50);                 // 40 m/0.2 s = 200 m/s: 잇지 않고 가까운 행
  assert.equal(V.trackBallAt(ix, 99), null);                  // 자료 범위 밖 = 기존 규칙
  assert.equal(V.trackBallAt(V.ballTrackIndex({rows: [[0, 0, 1, 1, 0, '', 1], [20, 0, 1, 1, 0, '', 1]]}), 10), null);   // 10프레임 넘게 떨어진 행은 잇지 않음
});
test('motionObjects uses the ball track when given and keeps players', () => {
  const F = new Map([[100, {i: 100, sus: 0, o: [{k: 'p', key: '0:1', id: 1, X: 5, Y: 5}, {k: 'b', X: 99, Y: 9, conf: 'obs'}]}]]);
  const ix = V.ballTrackIndex({rows: [[100, 2, null, null, null, 'sus', null]]});
  const objs = V.motionObjects(i => F.get(i) || null, 100, F.get(100), V.MOTION, ix);
  assert.ok(objs.some(o => o.k === 'p'));
  assert.deepEqual(objs.filter(o => o.k === 'b' || o.k === 'bu'), [{k: 'bu', why: 'sus'}]);
  const plain = V.motionObjects(i => F.get(i) || null, 100, F.get(100));
  assert.equal(plain.find(o => o.k === 'b').X, 99);
});

test('ball track (#25 ft data): same row format, ft source kept on observations and interpolation', () => {
  const ix = V.ballTrackIndex({params: {R0: 2.5}, rows: [[100, 0, 10, 20, 0, 'ft', 0.62], [105, 0, 11, 20, 0, 'b2t', 0.8], [110, 1, 12, 20, 3, 'gap', null], [115, 2, null, null, null, 'lost', null]]});
  assert.deepEqual(V.trackBallAt(ix, 100), {k: 'b', X: 10, Y: 20, conf: 'obs', src: 'ft'});
  const mid = V.trackBallAt(ix, 102);
  assert.equal(mid.conf, 'obs'); assert.equal(mid.src, 'ft'); assert.ok(Math.abs(mid.X - 10.4) < 1e-9);
  assert.equal(V.trackBallAt(ix, 110).conf, 'est');
  assert.equal(V.trackBallAt(ix, 115).k, 'bu');
});
