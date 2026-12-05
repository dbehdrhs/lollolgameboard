// #39 경기 이벤트 화면 글(events_core.mjs 순수 함수). 화면 없이 돈다.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as E from '../app/events_core.mjs';

const doc = {
  params: {r: 2.5, v: 16.7},
  attack: {board_direction: {team1: 'left', team2: 'right'}},
  possession: [[10, 11, 'team1', '0:1'], [12, 13.4, 'team1', '0:2'], [20, 21, null, '0:9'], [30, 31, 'team2', '0:5']],
  events: [{type: 'pass', t: 11, team: 'team1', conf: 0.7, ball: 'obs'}, {type: 'turnover', t: 30, team: 'team2', lost: 'team1', conf: 0.5, ball: 'est'}],
};

test('possessionAt finds the segment containing t (end exclusive) and null between segments', () => {
  assert.equal(E.possessionAt(doc, 10.5).team, 'team1');
  assert.equal(E.possessionAt(doc, 11), null);
  assert.equal(E.possessionAt(doc, 12.2).key, '0:2');
  assert.equal(E.possessionAt(doc, 20.5).team, null);
  assert.equal(E.possessionAt(doc, 99), null);
  assert.equal(E.possessionAt({}, 1), null);
});

test('lastEvent is limited to 8 s and nextEvent walks both ways', () => {
  assert.equal(E.lastEvent(doc, 15).type, 'pass');
  assert.equal(E.lastEvent(doc, 19.5), null);
  assert.equal(E.lastEvent(doc, 5), null);
  assert.equal(E.nextEvent(doc, 0, 1).t, 11);
  assert.equal(E.nextEvent(doc, 11, 1).t, 30);
  assert.equal(E.nextEvent(doc, 30, 1), null);
  assert.equal(E.nextEvent(doc, 30, -1).t, 11);
});

test('service status shows only match facts; dev adds confidence and parameters', () => {
  const s = E.statusText(doc, 12.5);
  assert.match(s, /공 소유 롤롤FC/);
  assert.match(s, /최근 ● 패스 롤롤FC/);
  assert.match(s, /공격 방향 롤롤FC ← · 상대 →/);
  assert.doesNotMatch(s, /신뢰도|r 2.5/);
  const d = E.statusText(doc, 31, {team1: '빨강'}, {dev: true});
  assert.match(d, /✕ 공 뺏김 빨강 → 상대/);
  assert.match(d, /신뢰도 0.5 · 공 추정 포함/);
  assert.match(d, /r 2.5 m · v 16.7 m\/s/);
  assert.match(E.statusText(doc, 20.5), /공 소유 팀 모름/);
  assert.match(E.statusText(doc, 50), /공 소유 —/);
  assert.equal(E.directionText({attack: {board_direction: {team1: null, team2: null}}}), '공격 방향 모름');
});

test('check page claims, result string and precision per type', () => {
  assert.equal(E.claimText({type: 'direction', quarter: 2, team: 'team1', dir: 'left'}), '2Q 동안 빨강 팀(롤롤FC, 분홍 조끼 포함)은 화면 왼쪽 골문 쪽으로 공격한다');
  assert.match(E.claimText({type: 'turnover', team: 'team2', lost: 'team1'}), /빨강 팀.*공을 잃고 흰 팀\(상대\)이 공을 가진다/);
  assert.equal(E.secText(150), '150초(2분 30초)');
  assert.equal(E.secText(46.2), '46.2초(46.2초)');
  assert.equal(E.resultString(['o', '', 'x', '?']), 'E1:o_x?');
  assert.equal(E.resultString(['o', 'x'], 'R42'), 'R42:ox');   // #42 확인 페이지
  assert.equal(E.precision([{type: 'shot'}, {type: 'shot'}], 'R42:ox').shot.precision, 0.5);
  const items = [{type: 'pass'}, {type: 'pass'}, {type: 'shot'}, {type: 'pass'}];
  const p = E.precision(items, 'E1:oxo?');
  assert.deepEqual(p.pass, {o: 1, x: 1, q: 1, n: 3, precision: 0.5});
  assert.equal(p.shot.precision, 1);
});

test('#39 사용자 답 나: 공 뺏김은 개발 모드에서만, 원 자료는 그대로', () => {
  const svc = E.viewDoc(doc), dev = E.viewDoc(doc, {dev: true});
  assert.deepEqual(svc.events.map(e => e.type), ['pass']);
  assert.equal(doc.events.length, 2);
  assert.equal(dev, doc);
  assert.deepEqual(svc.possession, doc.possession);
  assert.equal(E.viewDoc(null), null);
  assert.doesNotMatch(E.statusText(svc, 31), /뺏김/);
  assert.match(E.statusText(dev, 31, {}, {dev: true}), /뺏김.*정확도 50%.*2판 개선 대상/);
  assert.doesNotMatch(E.devDetail(doc.events[0]), /정확도/);
});

test('mmss: 0.1초로 반올림한 뒤 분·초로 나눈다(60.0초가 나오지 않음)', () => {
  assert.equal(E.mmss(59.97), '01:00.0');
  assert.equal(E.mmss(119.96), '02:00.0');
  assert.equal(E.mmss(12.34), '00:12.3');
  assert.equal(E.mmss(-1), '00:00.0');
});
