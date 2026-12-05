import test from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../app/player_core.mjs';
import {freshProject, validateProject} from '../app/model.mjs';

const doc = {sample_every_frames: 5, sus_frames: [110], h: {'100': [10, 0, 100, 0, 10, 200, 0, 0, 1]}, tracks: [
  {key: '0:7', team: 'team1', start: 100, end: 120, number: null, position: null, status: 'unconfirmed',
    s: [[100, 10, 20, 30, 120, 0.0, 1, 2, 3, 4], [105, 20, 20, 40, 120, 0.4, 2, 2, 4, 4], [120, 40, 20, 60, 120, 0, 5, 2, 7, 4]]},
  {key: '0:8', team: 'team2', start: 90, end: 104, number: 24, position: null, status: 'estimated', number_source: 'ocr', number_conf: 0.8,
    s: [[90, 0, 0, 10, 50, 0, null, null, null, null], [95, 0, 0, 10, 50, 0, null, null, null, null], [100, 0, 0, 10, 50, 0, null, null, null, null]]},
]};

test('sampleAt interpolates boxes between 0.2 s samples and stops at large gaps', () => {
  const ix = P.indexPlayers(doc), t = ix.tracks.find(x => x.key === '0:7');
  assert.deepEqual(P.sampleAt(t, 100, 5).slice(0, 5), [100, 10, 20, 30, 120]);
  const m = P.sampleAt(t, 102, 5);
  assert.equal(m[1], 14); assert.equal(m[5], 0.4);   // 겹침은 큰 쪽
  assert.equal(P.sampleAt(t, 112, 5), null);          // 15프레임 간격(>10)은 잇지 않음
  assert.equal(P.sampleAt(t, 130, 5), null);
});

test('playersAt lists tracks visible at a frame', () => {
  const ix = P.indexPlayers(doc);
  assert.deepEqual(P.playersAt(ix, 100).map(p => p.t.key).sort(), ['0:7', '0:8']);
  assert.deepEqual(P.playersAt(ix, 106).map(p => p.t.key), ['0:7']);
});

test('identityAt: data identity, then human fixes on the same track inside their range only (later fix wins)', () => {
  const ix = P.indexPlayers(doc), t = ix.tracks.find(x => x.key === '0:7');
  assert.equal(P.identityAt(t, 105, []).status, 'unconfirmed');
  const fixes = [{key: 'auto-board-v4|0:7', fromFrame: 105, toFrame: 120, number: 7, position: 'LW', team: null, at: 1},
    {key: 'auto-board-v4|0:7', fromFrame: 110, toFrame: 120, number: 9, position: null, team: null, at: 2},
    {key: 'auto-board-v4|0:8', fromFrame: 90, toFrame: 120, number: 5, position: null, team: null, at: 3}];
  assert.equal(P.identityAt(t, 104, fixes).number, null);        // 이전 시각은 그대로
  const a = P.identityAt(t, 105, fixes); assert.equal(a.number, 7); assert.equal(a.position, 'LW'); assert.equal(a.status, 'corrected');
  const b = P.identityAt(t, 112, fixes); assert.equal(b.number, 9); assert.equal(b.position, 'LW');
  assert.equal(P.identityAt(ix.tracks.find(x => x.key === '0:8'), 100, []).number, 24);
});

test('capsule text: estimated ≈, corrected ✎, unconfirmed ?', () => {
  assert.equal(P.capsuleText({number: 7, position: 'LW', status: 'estimated'}), '7≈ LW≈');
  assert.equal(P.capsuleText({number: 7, position: 'LW', status: 'corrected'}), '✎7 LW');
  assert.equal(P.capsuleText({number: null, position: 'MF', status: 'unconfirmed'}), '? MF');
  assert.equal(P.capsuleText({number: null, position: null, status: 'unconfirmed'}), '?');
});

test('filters: position group, home/away, unknown position only in all, selected always passes', () => {
  const f = {pos: 'FW', home: true, away: false};
  assert.equal(P.passFilter({team: 'team1', position: 'LW'}, f, null), true);
  assert.equal(P.passFilter({team: 'team2', position: 'LW'}, f, null), false);
  assert.equal(P.passFilter({team: 'team1', position: null}, f, null), false);
  assert.equal(P.passFilter({team: 'team1', position: null}, {pos: 'all', home: true, away: true}, null), true);
  assert.equal(P.passFilter({team: 'team2', position: null}, f, null, true), true);
  assert.equal(P.homeAway('team2', 'team2'), 'home');
});

test('ring: perspective polygon centred on the box bottom when calibrated, box ellipse otherwise', () => {
  const s = [100, 10, 20, 30, 120, 0, 1, 2, 3, 4];
  const r = P.ringShape(s, [10, 0, 100, 0, 10, 200, 0, 0, 1], false);
  assert.equal(r.kind, 'persp'); assert.equal(r.pts.length, 16);
  const cx = r.pts.reduce((a, p) => a + p[0], 0) / 16, cy = r.pts.reduce((a, p) => a + p[1], 0) / 16;
  assert.ok(Math.abs(cx - 20) < 1e-6 && Math.abs(cy - 120) < 1e-6);
  const e = P.ringShape(s, null, false); assert.equal(e.kind, 'box'); assert.equal(e.rx, 9);
  assert.equal(P.ringShape(s, [10, 0, 100, 0, 10, 200, 0, 0, 1], true).kind, 'box');   // 보정 의심이면 박스 타원
});

test('fix range: forward to the track end, or this frame only', () => {
  const t = {end: 120};
  assert.deepEqual(P.fixRange(t, 105, true), {fromFrame: 105, toFrame: 120});
  assert.deepEqual(P.fixRange(t, 105, false), {fromFrame: 105, toFrame: 105});
});

test('project JSON: identityFixes is optional, validated, and old projects stay unchanged', () => {
  const p = freshProject();
  const v = validateProject(JSON.parse(JSON.stringify(p)), []);
  assert.equal('identityFixes' in v.quarters[1], false);
  p.quarters[1].identityFixes = [{key: 'auto-board-v4|0:7', fromFrame: 105, toFrame: 120, number: 7, position: 'LW', team: 'team1', at: 1, ms: 1500}];
  const w = validateProject(JSON.parse(JSON.stringify(p)), []);
  assert.deepEqual(w.quarters[1].identityFixes, p.quarters[1].identityFixes);
  p.quarters[1].identityFixes[0].number = 120;
  assert.throws(() => validateProject(JSON.parse(JSON.stringify(p)), []));
  p.quarters[1].identityFixes[0].number = 7; p.quarters[1].identityFixes[0].toFrame = 100;
  assert.throws(() => validateProject(JSON.parse(JSON.stringify(p)), []));
});

test('pickRing: nearest ring centre wins; near-equal candidates are ambiguous; far press picks nothing', () => {
  const c = [{key: 'a', x: 100, y: 100}, {key: 'b', x: 130, y: 100}, {key: 'c', x: 300, y: 300}];
  assert.deepEqual(P.pickRing(c, 102, 101), {pick: 'a', ambiguous: []});
  assert.deepEqual(P.pickRing(c, 128, 100), {pick: 'b', ambiguous: []});
  assert.deepEqual(P.pickRing(c, 115, 100).ambiguous.sort(), ['a', 'b']);
  assert.deepEqual(P.pickRing(c, 500, 500), {pick: null, ambiguous: []});
});

test('buildFix: saved only in the quarter where the popover opened', () => {
  const base = {openQuarter: 3, trackKey: '0:301', trackEnd: 4905, frame: 4575, forward: true, number: 5, at: 1};
  assert.deepEqual(P.buildFix({...base, currentQuarter: 1}), {error: 'quarter_changed'});
  const ok = P.buildFix({...base, currentQuarter: 3});
  assert.equal(ok.quarter, 3);
  assert.deepEqual(ok.fix, {key: 'auto-board-v4|0:301', fromFrame: 4575, toFrame: 4905, number: 5, position: null, team: null, at: 1});
  assert.equal(P.buildFix({...base, currentQuarter: 3, number: 120}).error, 'bad_number');
  assert.equal(P.buildFix({...base, currentQuarter: 3, number: null}).error, 'empty');
});

test('capsule: observed position estimate carries its own ≈; a human number fix keeps the position marked as estimate', () => {
  assert.equal(P.capsuleText({number: null, position: 'DF', status: 'unconfirmed', positionSource: 'observed'}), '? DF≈');
  assert.equal(P.capsuleText({number: 7, position: 'DF', status: 'corrected', positionSource: 'observed'}), '✎7 DF≈');
  assert.equal(P.capsuleText({number: 7, position: 'DF', status: 'corrected', positionSource: 'user'}), '✎7 DF');
  assert.equal(P.capsuleText({number: 24, position: 'MF', status: 'estimated', positionSource: 'observed'}), '24≈ MF≈');
  const t = {key: '0:9', team: 'team1', number: null, position: 'DF', position_source: 'observed', position_conf: 0.8, status: 'unconfirmed'};
  assert.equal(P.identityAt(t, 10, []).positionSource, 'observed');
  assert.equal(P.identityAt(t, 10, [{key: 'auto-board-v4|0:9', fromFrame: 0, toFrame: 20, number: null, position: 'FW', team: null, at: 1}]).positionSource, 'user');
});

test('#34 2판 번호: 번호 ≈는 판독 번호에만, 사람 보정 번호는 ≈ 없음', () => {
  assert.equal(P.capsuleText({number: 24, position: null, status: 'estimated', numberSource: 'ocr'}), '24≈');
  assert.equal(P.capsuleText({number: 24, position: 'DF', status: 'estimated', numberSource: 'ocr', positionSource: 'observed'}), '24≈ DF≈');
  assert.equal(P.capsuleText({number: 24, position: 'DF', status: 'corrected', numberSource: 'ocr', positionSource: 'user'}), '✎24≈ DF');
  assert.equal(P.capsuleText({number: 7, position: 'DF', status: 'corrected', numberSource: 'user', positionSource: 'observed'}), '✎7 DF≈');
  const t = {key: '1:5', team: 'team1', start: 0, end: 100, number: 28, position: null, status: 'estimated', number_source: 'ocr', number_conf: 0.75, s: [[0, 0, 0, 10, 10, 0]]};
  assert.equal(P.capsuleText(P.identityAt(t, 50, [])), '28≈');
  assert.equal(P.capsuleText(P.identityAt(t, 50, [{key: P.KEY_PREFIX + '1:5', fromFrame: 0, toFrame: 100, number: 8, position: null, team: null, at: 1}])), '✎8');
});

test('#44 badgeText: 번호가 있을 때만 작은 배지(포지션 없음)', () => {
  assert.equal(P.badgeText({number: 28, numberSource: 'ocr', position: 'DF', positionSource: 'observed', status: 'estimated'}), '28≈');
  assert.equal(P.badgeText({number: 7, numberSource: 'user', position: 'LW', status: 'corrected'}), '✎7');
  assert.equal(P.badgeText({number: null, position: 'MF', positionSource: 'observed', status: 'estimated'}), null);
  assert.equal(P.badgeText({number: null, position: null, status: 'unconfirmed'}), null);
  assert.equal(P.badgeText({number: 0, numberSource: 'ocr', status: 'estimated'}), '0≈');
});

// #44 2회차: 크기 비례·표시 대상·공 표시
test('labelScale: 1920 = 지금 크기, 영상 너비 900 미만이면 배지 숨김, 글자는 9px 아래로 안 줄임', () => {
  const a = P.labelScale(1920); assert.equal(a.badgeFont, 12); assert.equal(a.capFont, 16); assert.ok(a.badgeOn);
  const b = P.labelScale(1440); assert.equal(b.badgeFont, 9); assert.ok(b.badgeOn);
  const c = P.labelScale(900); assert.ok(c.badgeOn); assert.equal(c.badgeFont, 9); assert.equal(c.capFont, 9); assert.equal(c.ring, 1);
  const d = P.labelScale(899); assert.ok(!d.badgeOn);
  assert.equal(P.labelScale(4000).s, 1.25);
});
test('parseTargets: 기본은 선수만, 망가진 값은 기본', () => {
  assert.deepEqual(P.parseTargets(null), {players: true, ball: false});
  assert.deepEqual(P.parseTargets('{"players":false,"ball":true}'), {players: false, ball: true});
  assert.deepEqual(P.parseTargets('{oops'), {players: true, ball: false});
});
test('ballPixel: 위치 불명·h 없음은 null, 단위 h는 그대로', () => {
  const I = [1, 0, 0, 0, 1, 0, 0, 0, 1];
  assert.equal(P.ballPixel({k: 'bu'}, I, null), null); assert.equal(P.ballPixel({k: 'b', X: 1, Y: 2}, null, null), null);
  assert.deepEqual(P.ballPixel({k: 'b', X: 3, Y: 4}, I, null).slice(0, 2), [3, 4]);
});
test('ballJump: 앞뒤 모두 40 m/s 넘게 떨어진 점만 튐', () => {
  const ix = rows => ({keys: rows.map(r => r[0]), rows: new Map(rows.map(r => [r[0], r]))});
  const t = ix([[0, 0, 10, 0], [5, 0, 30, 0], [10, 0, 10.5, 0]]);   // 5프레임(0.2초)에 20 m = 100 m/s
  assert.equal(P.ballJump(t, 5), true); assert.equal(P.ballJump(t, 0), true);   // 0은 뒤 하나뿐이고 그게 튐 쪽
  const u = ix([[0, 0, 10, 0], [5, 0, 11, 0], [10, 0, 12, 0]]);
  assert.equal(P.ballJump(u, 5), false);
  assert.equal(P.ballJump(ix([[0, 2, null, null]]), 0), false);
});

test('#53 applyGroups: group number on every track of the group, original ix untouched', () => {
  const ix = P.indexPlayers(doc);
  const g = P.applyGroups(ix, {next: {'0:8': '0:7'}, groups: [{id: '0:8', keys: ['0:8', '0:7'], number: 24, number_conf: 0.9}]});
  const t7 = g.tracks.find(t => t.key === '0:7');
  assert.equal(t7.number, 24); assert.equal(t7.number_rule, 'v5-group'); assert.equal(P.identityAt(t7, 100).numberSource, 'ocr');
  assert.equal(ix.tracks.find(t => t.key === '0:7').number, null);
  assert.equal(g.next.get('0:8'), '0:7');
  const none = P.applyGroups(ix, {next: {}, groups: [{id: '0:8', keys: ['0:8', '0:7']}]});   // 투표가 안 된 묶음은 원래 번호
  assert.equal(none.tracks.find(t => t.key === '0:7').number, null);
  assert.equal(P.applyGroups(ix, null), ix);
});

test('#53 6판 applyGroups: number only on number_keys (track of another confident team left out)', () => {
  const ix = P.indexPlayers(doc);
  const g = P.applyGroups(ix, {next: {'0:8': '0:7'}, groups: [{id: '0:8', keys: ['0:8', '0:7'], number: 24, number_team: 'team1', number_keys: ['0:8']}]});
  assert.equal(g.tracks.find(t => t.key === '0:8').number, 24);
  assert.equal(g.tracks.find(t => t.key === '0:7').number, null);
  assert.equal(g.next.get('0:8'), '0:7');   // 이음은 그대로
});
