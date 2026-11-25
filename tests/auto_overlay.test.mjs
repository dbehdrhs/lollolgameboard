import test from 'node:test';
import assert from 'node:assert/strict';
import * as A from '../app/auto_overlay.mjs';

const seg = {start_frame: 1000, end_frame: 1002, reference_frame: 1000, frames: [
  {i: 1000, o: [{k: 'p', id: 1, src: 'det', x: .2, y: .5}, {k: 'p', id: 2, src: 'est', x: .3, y: .5}]},
  {i: 1001, o: [{k: 'b', id: null, src: 'det', x: .5, y: .5}]},
  {i: 1002, o: []}]};
const docs = [{quarter: 1, segments: [seg]}, {quarter: 2, segments: [{...seg, start_frame: 725, end_frame: 727}]}];

test('time to frame uses the shown frame (PTS 0, 25fps CFR verified)', () => {
  assert.equal(A.frameIndexAt(40), 1000); assert.equal(A.frameIndexAt(40.039), 1000); assert.equal(A.frameIndexAt(40.04), 1001); assert.equal(A.frameIndexAt(0), 0);
});
test('segment lookup respects quarter and range', () => {
  assert.equal(A.findSegment(docs, 1, 1001).seg, seg);
  assert.equal(A.findSegment(docs, 1, 1003), null);
  assert.equal(A.findSegment(docs, 3, 1001), null);
});
test('observed only by default; estimates only when asked', () => {
  assert.deepEqual(A.objectsFor(seg, 1000).map(o => o.src), ['det']);
  assert.deepEqual(A.objectsFor(seg, 1000, {showEstimates: true}).map(o => o.src), ['det', 'est']);
  assert.deepEqual(A.objectsFor(seg, 1005), []);
});
test('status: unprocessed time, tactics mode, disabled, and coverage text', () => {
  const index = {clips: [{quarter: 1, start_frame: 1000, end_frame: 1249}, {quarter: 1, start_frame: 725, end_frame: 974}]};
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: null, frame: 500, index, quarter: 1}), /자료 없음: 미처리 구간.*29–39초, 40–50초/);
  assert.match(A.statusText({mode: 'tactics', enabled: true, hit: null, frame: 1, index, quarter: 1}), /작전 구상 모드/);
  assert.match(A.statusText({mode: 'analysis', enabled: false, hit: null, frame: 1, index, quarter: 1}), /꺼짐/);
  assert.match(A.coverageText(index, 4), /처리한 구간이 없습니다/);
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: {seg, doc: {}}, frame: 1001, index, quarter: 1}), /좌표 기준 화면: 40.00초/);
});
test('banner states no pitch calibration and not pitch position', () => {
  assert.match(A.BANNER, /경기장 보정 없음/); assert.match(A.BANNER, /실제 경기장 위치 아님/); assert.match(A.BANNER, /근사/);
});

test('full-quarter files: lazy file choice, slices, protected intervals, reset reason, ball sampling note', () => {
  const index = {clips: [{quarter: 1, file: 'a', start_frame: 0, end_frame: 1499}, {quarter: 1, file: 'b', start_frame: 1500, end_frame: 2999},
    {quarter: 1, file: 'c', start_frame: 3000, end_frame: 4499}, {quarter: 2, file: 'w', start_frame: 725, end_frame: 974}],
    protected: {'1': [[7500, 7749], [15000, 15249]]}};
  assert.deepEqual(A.filesFor(index, 1, 1600), ['b', 'c']);
  assert.deepEqual(A.filesFor(index, 1, 5000), []);
  assert.deepEqual(A.filesFor(index, 2, 100), ['w']);
  assert.equal(A.isProtected(index, 1, 7600), true); assert.equal(A.isProtected(index, 1, 7750), false);
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: null, frame: 7600, index, quarter: 1}), /평가 보호 구간/);
  const slice = {start_frame: 1400, end_frame: 1700, slice_start: 1500, slice_end: 1501, reference_frame: 1400, started_by: 'reset',
    frames: [{i: 1500, o: [{k: 'p', src: 'det', x: .1, y: .1}]}, {i: 1501, o: []}]};
  const docs = [{quarter: 1, ball_step: 5, clip: 'q1_full', segments: [slice]}];
  const hit = A.findSegment(docs, 1, 1500);
  assert.equal(hit.seg, slice); assert.equal(A.findSegment(docs, 1, 1499), null);
  assert.equal(A.objectsFor(slice, 1500).length, 1);
  const st = A.statusText({mode: 'analysis', enabled: true, hit, frame: 1500, index, quarter: 1});
  assert.match(st, /컷\/큰 화면 전환 감지로 새 기준/); assert.match(st, /공은 5프레임\(0.2초\) 간격 표본/);
  assert.match(A.coverageText(index, 1), /0–180초/);
});

test('playback uses the presented frame (mediaTime), not currentTime', () => {
  // 표시 프레임 1000(mediaTime 40.00) 콜백 시점에 currentTime이 이미 40.03으로 앞서 있어도 1000을 쓴다.
  assert.equal(A.presentedFrame({mediaTime: 40.0}), 1000);
  assert.equal(A.presentedFrame({mediaTime: 40.04}), 1001);
  assert.equal(A.presentedFrame({mediaTime: 1424.48}), 35612);
});
test('3D view hides the layer with a reason; labels say tracking number, not jersey', () => {
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: null, frame: 1, index: {clips: []}, quarter: 1, viewMode: '3d'}), /3D 보기에서는 자동 검출 레이어를 표시하지 않습니다/);
  assert.equal(A.markerLabel({k: 'p', id: 12}), '추적12'); assert.equal(A.markerLabel({k: 'b', id: null}), '');
  assert.match(A.BANNER, /깊이/); assert.match(A.BANNER, /등번호 아님/);
});

test('camera view rectangle, shading and pan text', () => {
  const vb = A.viewBoxes([0.2, 0.1, 0.7, 0.8]);
  assert.deepEqual(vb.frame, {left: 20, top: 10, width: 50, height: 70});
  assert.equal(vb.shade.top.height, 10); assert.equal(vb.shade.bottom.top, 80); assert.equal(vb.shade.left.width, 20); assert.equal(vb.shade.right.left, 70);
  assert.deepEqual(A.viewBoxes([-0.2, 0, 1.3, 1]).frame, {left: 0, top: 0, width: 100, height: 100});   // 판 밖은 잘라냄
  assert.equal(A.viewBoxes(null), null);
  assert.match(A.panText([0.1, 0.1, 0.6, 0.6], [0.3, 0.1, 0.8, 0.6]), /오른쪽으로 이동/);
  assert.match(A.panText([0.3, 0.1, 0.8, 0.6], [0.1, 0.1, 0.6, 0.6]), /왼쪽으로 이동/);
  assert.match(A.panText([0.1, 0.1, 0.6, 0.6], [0.2, 0.15, 0.45, 0.4]), /배율 2.00배/);
  assert.match(A.panText([0.1, 0.1, 0.6, 0.6], [0.1, 0.1, 0.6, 0.6]), /거의 같은 방향/);
});
test('interpolated and pending markers are filtered and labelled distinctly', () => {
  const seg = {start_frame: 0, frames: [{i: 0, o: [{k: 'p', id: 3, src: 'det'}, {k: 'p', id: 4, src: 'interp', gap: 5}, {k: 'b', src: 'interp'}, {k: 'p', id: 9, src: 'est'}]}]};
  assert.deepEqual(A.objectsFor(seg, 0).map(o => o.src), ['det', 'interp', 'interp']);
  assert.deepEqual(A.objectsFor(seg, 0, {showInterp: false}).map(o => o.src), ['det']);
  assert.deepEqual(A.objectsFor(seg, 0, {showInterp: false, showEstimates: true}).map(o => o.src), ['det', 'est']);
  assert.equal(A.markerLabel({k: 'p', id: 25, pend: 21}), '추적25 새 ID·연결 보류');
});

test('status distinguishes no-data reasons and shows data version', () => {
  const index = {clips: [{quarter: 1, start_frame: 0, end_frame: 10}]};
  const seg = {start_frame: 0, end_frame: 2, reference_frame: 0, ref_v: [0, 0, 1, 1], frames: [
    {i: 0, v: [0, 0, 1, 1], o: [{k: 'p', src: 'det'}]}, {i: 1, v: [0, 0, 1, 1], o: [{k: 'p', src: 'interp', vis: 'in'}]}, {i: 2, v: null, o: []}]};
  const doc = {data_label: 'auto-board-v3 · 시험', ball_step: 1};
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: null, frame: 50, index, quarter: 1}), /자료 없음: 미처리 구간/);
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: {seg, doc}, frame: 1, index, quarter: 1}), /처리했으나 이 프레임 검출 없음/);
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: {seg, doc}, frame: 2, index, quarter: 1}), /시야 없음\(측정 끊김\)/);
  assert.match(A.statusText({mode: 'analysis', enabled: true, hit: {seg, doc}, frame: 0, index, quarter: 1}), /자료 auto-board-v3/);
  assert.doesNotMatch(A.statusText({mode: 'analysis', enabled: true, hit: {seg, doc}, frame: 0, index, quarter: 1}), /처리했으나/);
});

test('ball modes (B2t 2nd version default, B2 comparison), extended tracking ids, smoothing', () => {
  const seg = {start_frame: 0, frames: [{i: 0, o: [
    {k: 'p', id: 3, id2: 2, src: 'det', x: .1, y: .1, sx: .12, sy: .11}, {k: 'p', id: 4, src: 'interp', x: .2, y: .2},
    {k: 'b', src: 'det', x: .5, y: .5}, {k: 'b', src: 'interp', x: .5, y: .5}, {k: 'b', src: 'det', alt: 'b2t', x: .6, y: .6}, {k: 'b', src: 'interp', alt: 'b2t', b2t_src: 'gap_interp', x: .6, y: .6}]}]};
  assert.deepEqual(A.objectsFor(seg, 0, {ballMode: 'b2'}).map(o => `${o.k}${o.src}${o.alt || ''}`), ['pdet', 'pinterp', 'bdet', 'binterp']);
  assert.deepEqual(A.objectsFor(seg, 0, {ballMode: 'b2t'}).map(o => `${o.k}${o.src}${o.alt || ''}`), ['pdet', 'pinterp', 'bdetb2t', 'binterpb2t']);
  assert.deepEqual(A.objectsFor(seg, 0, {ballMode: 'b2t', showInterp: false}).map(o => `${o.k}${o.src}${o.alt || ''}`), ['pdet', 'bdetb2t']);
  assert.deepEqual(A.objectsFor(seg, 0, {trackMode: 'ext', ballMode: 'b2'}).map(o => `${o.k}${o.src}`), ['pdet', 'bdet', 'binterp']);
  const p = seg.frames[0].o[0];
  assert.deepEqual(A.displayXY(p, true), [.12, .11]); assert.deepEqual(A.displayXY(p, false), [.1, .1]);
  assert.equal(A.markerLabel(p, 'ext'), '확장추적2'); assert.equal(A.markerLabel(p), '추적3');
  assert.equal(A.optionBadge({ballMode: 'b2t', trackMode: 'base'}), '');
  assert.match(A.optionBadge({ballMode: 'b2', trackMode: 'base'}), /공 비교 보기\(B2/);
  assert.match(A.optionBadge({ballMode: 'b2t', trackMode: 'ext'}), /판정 전 · 확장 옵션은 기본값 아님/);
  assert.match(A.ballTitle({k: 'b', b2t_src: 'track_lowscore_candidate', s: 0.12, alt: 'b2t'}), /낮은 신뢰/);
  assert.match(A.ballTitle({k: 'b', b2t_src: 'B2_score', s: 0.5, alt: 'b2t'}), /관측/);
  assert.equal(A.resolvePrefs({}).ballMode, 'b2t');
  assert.equal(A.resolvePrefs({ballMode: 'b2', smooth: false}).ballMode, 'b2t');       // 다른 설정과 함께 저장된 예전 기본값
  assert.equal(A.resolvePrefs({ballMode: 'b2', ballModeSet: true}).ballMode, 'b2');    // 사용자가 직접 비교 보기를 고름
  assert.doesNotMatch(A.optionBadge({teamColor: true}), /기본값 아님/);
});

test('team: manual fix overrides auto, key includes data version and coordinate segment', () => {
  const doc = {data_version: 'auto-board-v4'}, seg = {coord_seg: 3};
  const teamsDoc = {teams: {'3:17': {team: 'team2', conf: 0.9}, '3:18': {team: 'unknown', guess: 'team1', conf: 0.2}}};
  assert.equal(A.teamKey(doc, seg, 17), 'auto-board-v4|3:17');
  assert.deepEqual(A.teamOf({k: 'p', id: 17}, {doc, seg, teamsDoc}), {team: 'team2', src: 'auto', conf: 0.9, guess: null, why: null, split: false});
  assert.equal(A.teamOf({k: 'p', id: 17}, {doc, seg, teamsDoc, fixes: {'auto-board-v4|3:17': 'team1'}}).team, 'team1');
  assert.equal(A.teamOf({k: 'p', id: 17}, {doc, seg: {coord_seg: 4}, teamsDoc}).src, 'none');   // 다른 구간의 같은 번호는 다른 사람
  assert.equal(A.teamOf({k: 'b', id: null}, {doc, seg, teamsDoc}), null);
  assert.match(A.teamTitle(A.teamOf({k: 'p', id: 18}, {doc, seg, teamsDoc}), null), /불명.*가장 가까운 색 팀1/);
});

test('team: names follow the user choice of our team; badge marks automatic estimate', () => {
  assert.equal(A.teamName('team1', null), '팀1(색 군집)');
  assert.equal(A.teamName('team1', 'team1'), '우리 팀 · 팀1(색 군집)');
  assert.equal(A.teamName('team2', 'team1'), '상대 팀 · 팀2(색 군집)');
  // 사용자 지정 이름이 자료 이름보다 앞선다(없으면 자료 이름 그대로).
  const data = {team1: '롤롤FC(빨강)', team2: '상대(흰색)'};
  assert.deepEqual(A.mergeTeamNames(data, null), data);
  assert.deepEqual(A.mergeTeamNames(data, {team1: '우리FC'}), {team1: '우리FC', team2: '상대(흰색)'});
  assert.equal(A.teamName('team2', null, A.mergeTeamNames(null, {team2: '원스FC'})), '원스FC');
  assert.equal(A.teamName('team1', null, {team1: '롤롤FC(빨강)'}), '롤롤FC(빨강)');
  assert.equal(A.teamName('other', 'team1'), '기타(심판·코치 등)');
  assert.equal(A.teamName('gk', null), '골키퍼 후보(팀 모름)');
  assert.match(A.optionBadge({teamColor: true}), /팀 색 = 자동 추정/);
  assert.equal(A.optionBadge({}), '');
});

test('team: split ID picks the time segment; guess view only when asked', () => {
  const doc = {data_version: 'auto-board-v4'}, seg = {coord_seg: 1};
  const teamsDoc = {teams: {'1:5': {team: 'split', segments: [{from: 100, to: 199, team: 'team1'}, {from: 200, to: 300, team: 'team2'}]},
                            '1:6': {team: 'unknown', guess: 'team2', conf: 0.2, why: 'low_confidence'}}};
  assert.equal(A.teamOf({k: 'p', id: 5}, {doc, seg, teamsDoc, frame: 150}).team, 'team1');
  assert.equal(A.teamOf({k: 'p', id: 5}, {doc, seg, teamsDoc, frame: 250}).team, 'team2');
  assert.equal(A.teamOf({k: 'p', id: 5}, {doc, seg, teamsDoc, frame: 400}).team, 'unknown');
  assert.equal(A.teamOf({k: 'p', id: 5}, {doc, seg, teamsDoc, frame: 150}).split, true);
  assert.equal(A.teamOf({k: 'p', id: 6}, {doc, seg, teamsDoc}).team, 'unknown');
  const g = A.teamOf({k: 'p', id: 6}, {doc, seg, teamsDoc, useGuess: true});
  assert.equal(g.team, 'team2'); assert.equal(g.src, 'guess');
  assert.match(A.teamTitle(g, null), /추정 · 낮은 신뢰/);
  assert.match(A.teamTitle(A.teamOf({k: 'p', id: 5}, {doc, seg, teamsDoc, frame: 150}), null), /시간 구간별 팀/);
});

test('team colors default ON; an explicit user choice is respected', () => {
  assert.equal(A.resolvePrefs({}).teamColor, true);
  assert.equal(A.resolvePrefs({teamColor: false, smooth: false}).teamColor, true);          // 다른 설정과 함께 저장된 예전 기본값
  assert.equal(A.resolvePrefs({teamColor: false, teamColorSet: true}).teamColor, false);    // 사용자가 직접 끔
  assert.match(A.optionBadge(A.resolvePrefs({})), /기본 켬으로 바뀜/);
  assert.doesNotMatch(A.optionBadge({teamColor: true, teamColorSet: true}), /기본 켬으로 바뀜/);
});
