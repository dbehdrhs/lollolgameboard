// #26 코치 지시 계산(coach_core.mjs)과 저장 형식(model.mjs notes) 시험. 화면·영상 없이 돈다.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as C from '../app/coach_core.mjs';
import {indexPlayers, applyH} from '../app/player_core.mjs';
import {freshProject, validateProject} from '../app/model.mjs';

// 표본 열: [프레임, x0, y0, x1, y1, 겹침, 판X, 판Y, 지면X, 지면Y]
const row = (f, X, Y) => [f, 100 + X, 200, 120 + X, 260, 0, X, Y, X, Y];
const doc = {sample_every_frames: 5, sus_frames: [250], h: {}, tracks: [
  {key: '0:1', team: 'team1', start: 0, end: 100, s: Array.from({length: 21}, (_, i) => row(i * 5, 10 + i * 5 / 25, 20))},   // 0–4초 5프레임마다, X 10→14
  {key: '0:2', team: 'team1', start: 120, end: 300, s: [120, 125, 130, 200, 205, 250, 300].map((f, i) => row(f, 15 + i, 20))},   // 4.8초부터(130→200 사이 2.8초 빔)
  {key: '0:3', team: 'team2', start: 110, end: 200, s: [110, 150, 200].map(f => row(f, 14.5, 21))},                 // 상대 팀(후보 아님)
  {key: '0:4', team: 'team1', start: 400, end: 450, s: [400, 450].map(f => row(f, 14, 20))},                       // 너무 늦게 시작(후보 아님)
]};
for (let f = 0; f <= 400; f += 5) doc.h[String(f)] = [10, 0, 100, 0, 10, 50, 0, 0, 1];   // 지면 m ×10 + 이동
const ix = C.withKeys(indexPlayers(doc));
const note = (o = {}) => ({id: 'n1', name: '오버래핑', t0: 0, t1: 8, follow: [{key: '0:1', from: 0}], items: [{kind: 'ring'}, {kind: 'move', pts: [[10, 20], [16, 20]], link: true}], color: '#FFD166', at: 1, ...o});

test('invH undoes applyH (arrow ground point survives projection)', () => {
  const h = [1.2, 0.1, 300, -0.05, 0.9, 120, 0.0002, 0.0001, 1];
  const [x, y] = applyH(h, 37.2, 20.1), g = C.toGround(h, x, y);
  assert.ok(Math.abs(g[0] - 37.2) < 1e-6 && Math.abs(g[1] - 20.1) < 1e-6);
  assert.equal(C.invH([0, 0, 0, 0, 0, 0, 0, 0, 0]), null);
});

test('activeAt: drawing is visible only inside its display span', () => {
  const n = note();
  assert.equal(C.activeAt(n, -0.5), false); assert.equal(C.activeAt(n, 0), true); assert.equal(C.activeAt(n, 8), true); assert.equal(C.activeAt(n, 9), false);
  assert.deepEqual(C.notesAt([n, note({id: 'n2', t0: 20, t1: 25})], 3).map(x => x.id), ['n1']);
});

test('followState: follows, then shows lost at the last observation and never jumps to another player', () => {
  const n = note();
  assert.equal(C.followState(n, ix, 50).state, 'follow');
  const lost = C.followState(n, ix, 150);
  assert.equal(lost.state, 'lost'); assert.equal(lost.key, '0:1'); assert.equal(lost.s[0], 100);   // 마지막 관측 그대로(0:2·0:3으로 옮기지 않음)
  const joined = note({follow: [{key: '0:1', from: 0}, {key: '0:2', from: 5}]});
  assert.equal(C.followState(joined, ix, 150).key, '0:2');            // 이어 붙인 뒤에는 새 추적
  assert.equal(C.followState(joined, ix, 110).state, 'lost');         // 이음 시각 전은 앞 추적의 끊김
  assert.equal(C.followState(note({follow: []}), ix, 50).state, 'none');
});

test('actualPoints/pathPieces: observed points per joined track, long gaps and joins drawn as estimated', () => {
  const joined = note({t1: 10, follow: [{key: '0:1', from: 0}, {key: '0:2', from: 5}]});
  const pts = C.actualPoints(joined, ix, 250);
  assert.deepEqual(pts.map(p => p[2]), [...Array.from({length: 21}, (_, i) => i * 5), 125, 130, 200, 205, 250]);   // 0:2는 5초(125)부터
  const pieces = C.pathPieces(pts);
  assert.deepEqual(pieces.map(p => p.est), [false, true, false, true, false, true]);      // 이음(100→125)·0.6초 넘는 빈 곳은 추정
  assert.equal(C.actualPoints(joined, ix, 60).at(-1)[2], 60);                             // 지금까지만
  assert.deepEqual(C.actualPoints(note({follow: []}), ix, 250), []);
});

test('compare: arrival gap, closest approach, reach time; lost / uncertain / no observation', () => {
  const ok = C.compare(note({t1: 4}), ix);
  assert.equal(ok.kind, 'ok'); assert.ok(Math.abs(ok.arrive - 2) < 1e-9);                 // 4초 X=14, 끝점 16
  assert.ok(Math.abs(ok.closest - 2) < 1e-9); assert.equal(ok.reachAt, 3);                  // 3 m 안: X=13(3초)
  assert.match(C.compareText(ok), /도착 차이 2\.0 m/);
  const lost = C.compare(note({t1: 6}), ix);
  assert.equal(lost.kind, 'lost'); assert.match(C.compareText(lost), /추적 끊김으로 계산 못 함/);
  const sus = C.compare(note({t1: 10, follow: [{key: '0:1', from: 0}, {key: '0:2', from: 5}]}), ix);   // 250프레임은 보정 의심
  assert.equal(sus.kind, 'uncertain'); assert.match(C.compareText(sus), /m 숨김/); assert.doesNotMatch(C.compareText(sus), /\d\.\d m/);
  assert.equal(C.compare(note({items: [{kind: 'move', pts: [[1, 1], [2, 2]], link: false}], follow: []}), ix).kind, 'no_link');
  assert.equal(C.compare(note({follow: [{key: '0:4', from: 0}]}), ix).kind, 'no_obs');
  assert.match(C.compareText({kind: 'no_obs'}), /관측 없음/);
});

test('attachCandidates: same or unknown team, starts within 4 s after the loss, within 5 m; same number first', () => {
  const t1 = ix.byKey.get('0:1');
  const idOf = t => ({team: t.team, number: t.key === '0:2' ? 7 : null});
  const c = C.attachCandidates(ix, t1, idOf);
  assert.deepEqual(c.map(x => x.key), ['0:2']);                         // 0:3 상대 팀, 0:4 너무 늦음
  const me7 = t => ({team: t.team, number: 7});
  assert.equal(C.attachCandidates(ix, t1, me7)[0].sameNumber, true);
});

test('layoutNotes stacks overlapping checkpoints up to 2 rows; notesInRange counts overlaps', () => {
  const lay = C.layoutNotes([{a: 0, b: 10}, {a: 5, b: 12}, {a: 6, b: 9}, {a: 11, b: 14}], 2);
  assert.deepEqual(lay.placed.map(p => p.lane), [0, 1, 0]); assert.equal(lay.overflow.length, 1); assert.equal(lay.lanes, 2);
  assert.equal(C.notesInRange([note(), note({id: 'n2', t0: 20, t1: 25})], 5, 21), 2);
  assert.equal(C.notesInRange([note()], 8, 20), 0);
});

test('project JSON: notes is an optional backward-compatible field; bad notes are rejected', () => {
  const p = freshProject(), videos = [{quarter: 1, duration: 1424}];
  assert.equal('notes' in validateProject(JSON.parse(JSON.stringify(p)), videos).quarters[1], false);   // 옛 파일 그대로
  p.quarters[1].notes = [note()];
  assert.deepEqual(validateProject(JSON.parse(JSON.stringify(p)), videos).quarters[1].notes, [note()]);
  for (const bad of [{t1: 0}, {t1: 200}, {items: []}, {follow: [{key: 'x', from: 0}]}, {items: [{kind: 'move', pts: [[1, 1]]}]}, {color: 'red'}, {items: [{kind: 'pass'}]}]) {
    const q = JSON.parse(JSON.stringify(p)); q.quarters[1].notes = [note(bad)];
    assert.throws(() => validateProject(q, videos), undefined, JSON.stringify(bad));
  }
});

test('onPitch: arrow points must be on/near the pitch (horizon clicks jump hundreds of metres)', () => {
  assert.equal(C.onPitch([50, 0]), true); assert.equal(C.onPitch([-5, 35]), true);
  assert.equal(C.onPitch([151, -48]), false); assert.equal(C.onPitch([50, -60]), false); assert.equal(C.onPitch(null), false); assert.equal(C.onPitch([NaN, 0]), false);
});

test('#53 effectiveFollow: next track of the same group takes over; manual links win; autoSkip stops it', () => {
  const g = C.withKeys({...indexPlayers(doc), next: new Map([['0:1', '0:2'], ['0:2', '0:4']])});
  const n = note();   // 0–8초, 0:1은 4초에 끝, 0:2는 4.8초 시작, 0:4는 16초 시작(구간 밖)
  assert.deepEqual(C.effectiveFollow(n, g), [{key: '0:1', from: 0}, {key: '0:2', from: 4.8, auto: true}]);
  assert.equal(C.followState(C.withAuto(n, g), g, 125).key, '0:2');
  assert.equal(C.followState(C.withAuto(n, g), g, 110).state, 'lost');            // 사이 공백은 지금처럼 끊김
  assert.deepEqual(C.effectiveFollow(note({autoSkip: ['0:2']}), g), [{key: '0:1', from: 0}]);
  const manual = note({follow: [{key: '0:1', from: 0}, {key: '0:3', from: 4.5}]});   // 손 이음이 자동보다 먼저
  assert.deepEqual(C.effectiveFollow(manual, g), manual.follow);
  assert.deepEqual(C.effectiveFollow(n, ix), n.follow);                             // 묶음 자료 없으면 그대로
  assert.equal(C.withAuto({...n, draft: true}, g).follow, n.follow);
});

test('#53 project JSON keeps autoSkip (optional) and rejects bad keys', () => {
  const p = freshProject(), videos = [{quarter: 1, duration: 1424}];
  p.quarters[1].notes = [note({autoSkip: ['0:2']})];
  assert.deepEqual(validateProject(JSON.parse(JSON.stringify(p)), videos).quarters[1].notes[0].autoSkip, ['0:2']);
  p.quarters[1].notes = [note({autoSkip: ['x']})];
  assert.throws(() => validateProject(JSON.parse(JSON.stringify(p)), videos));
});
