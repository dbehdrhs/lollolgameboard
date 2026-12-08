// #23 여러 경기: 경기 목록 해석, 저장 키(기본 경기는 예전 키), 영상 목록 항목, 주소 바꾸기
import test from 'node:test';
import assert from 'node:assert/strict';
import {parseMatches, matchModel, storageKey, videoItem, matchSearch, matchBases} from '../app/match_core.mjs';
import {DEFAULT_MATCH} from '../app/model.mjs';

const DOC = {matches: [{id: '261206_01', title: '롤롤F.C VS 양천구 30대 상비군 (26.12.26)', quarters: [{q: 1, sync: 'sync23-261206_01.json', views: 2}]}]};

test('parses the match list and drops bad entries', () => {
  const {matches, problems} = parseMatches(DOC);
  assert.deepEqual(matches, [{id: '261206_01', title: '롤롤F.C VS 양천구 30대 상비군 (26.12.26)', quarters: [{q: 1, sync: 'sync23-261206_01.json'}]}]);
  assert.deepEqual(problems, []);
  const bad = parseMatches({matches: [{id: DEFAULT_MATCH.id, quarters: [{q: 1, sync: 'a.json'}]}, {id: 'x/y', quarters: [{q: 1, sync: 'a.json'}]},
    {id: 'ok', quarters: [{q: 1, sync: '../a.json'}]}, {id: 'dup', quarters: [{q: 1, sync: 'a.json'}, {q: 1, sync: 'b.json'}]}, {id: 'k', quarters: [{q: 2, sync: 'k.json'}]}]});
  assert.deepEqual(bad.matches.map(m => m.id), ['k']);
  assert.equal(bad.problems.length, 4);
  assert.equal(bad.matches[0].title, 'k');
  assert.deepEqual(parseMatches(null), {matches: [], problems: ['matches 없음']});
});

test('default match keeps the old storage key and model', () => {
  assert.equal(storageKey('lollolfc-local-mvp-v1', null), 'lollolfc-local-mvp-v1');
  assert.equal(storageKey('lollolfc-local-mvp-v1', DEFAULT_MATCH.id), 'lollolfc-local-mvp-v1');
  assert.equal(storageKey('lollolfc-local-mvp-v1', '261206_01'), 'lollolfc-local-mvp-v1:match:261206_01');
  assert.equal(matchModel(null), DEFAULT_MATCH);
  assert.deepEqual(matchModel(parseMatches(DOC).matches[0]), {id: '261206_01', quarters: [1]});
});

test('video item comes from the reference view', () => {
  const quarter = {q: 1, ref: 'A', videos: [{id: 'A', file: 'video/261206_01/WIZZ6811.MOV', fps: 29.974833494331182, duration: 1311.26675, segments: []},
    {id: 'B', file: 'video/261206_01/b.mp4', fps: 25, duration: 1225.8, segments: []}]};
  assert.deepEqual(videoItem(1, quarter), {quarter: 1, name: '261206_01/WIZZ6811.MOV', duration: 1311.26675, fps: 29.975, width: null, height: null, views: 2});
});

test('match search keeps other parameters', () => {
  assert.equal(matchSearch('?dev=1', '261206_01'), '?dev=1&match=261206_01');
  assert.equal(matchSearch('?dev=1&match=261206_01', DEFAULT_MATCH.id), '?dev=1');
  assert.equal(matchSearch('?match=261206_01', null), '');
});

test('#64 analysis data folder only when the list says data: true', () => {
  const [m] = parseMatches({matches: [{...DOC.matches[0], data: true}]}).matches;
  assert.equal(m.data, true);
  assert.deepEqual(matchBases(m), {auto: '/app/auto/261206_01/', v5: '/app/auto/261206_01/v5/'});
  assert.equal(parseMatches({matches: [{...DOC.matches[0], data: 'yes'}]}).matches[0].data, undefined);
  assert.equal(matchBases(parseMatches(DOC).matches[0]), null);
  assert.equal(matchBases(null), null);
});
