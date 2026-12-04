// #47 기능 스위치(app/release.mjs) 단위 시험
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import * as R from '../app/release.mjs';

const defaults = Object.fromEntries(R.FEATURES.map(f => [f.id, f.def]));
const fakeFetch = files => async url => { const v = files[url]; if (v === undefined) return {ok: false}; if (v instanceof Error) throw v; return {ok: true, json: async () => { if (v === 'broken') throw SyntaxError('bad'); return v; }}; };

test('release.json 처음 값 = 지금 화면(기본값과 같음)', () => {
  const json = JSON.parse(readFileSync(new URL('../app/release.json', import.meta.url), 'utf8'));
  const {states, problems} = R.parseRelease(json);
  assert.deepEqual(problems, []);
  assert.deepEqual(states, defaults);
  for (const f of R.FEATURES) assert.ok(json.features[f.id], `release.json에 ${f.id} 없음`);
});

test('틀린 상태·모르는 기능·고정 기능은 기본값으로', () => {
  const {states, problems} = R.parseRelease({features: {'game-events': 'live', 'coach-notes': {state: 'hidden'}, 'ab-repeat': 'on', nope: 'live', 'match-timeline': 'hidden', 'ball-track-ft': 'live'}});
  assert.equal(states['game-events'], 'live');
  assert.equal(states['coach-notes'], 'hidden');
  assert.equal(states['ab-repeat'], 'live');
  assert.equal(states['match-timeline'], 'live');
  assert.equal(states['ball-track-ft'], 'hidden');
  assert.equal(problems.length, 4);
});

test('파일 없음·깨짐·features 없음 → 모두 기본값', async () => {
  for (const main of [undefined, 'broken', new Error('net'), {}, []]) {
    const r = await R.loadRelease({search: '', fetchImpl: fakeFetch({'/app/release.json': main})});
    assert.deepEqual(r.states, defaults); assert.equal(r.devConfig, false); assert.ok(r.problems.length >= 1);
  }
});

test('개발 설정: release.local.json apply:false 또는 ?release=dev → hidden을 실험으로', async () => {
  const files = {'/app/release.json': {features: {'coach-notes': 'hidden', 'game-events': 'hidden'}}, '/app/release.local.json': {apply: false}};
  const a = await R.loadRelease({search: '', fetchImpl: fakeFetch(files)});
  assert.equal(a.devConfig, true);
  const g = R.createFeatureGate(a);
  assert.equal(g.state('coach-notes'), 'experimental'); assert.equal(g.on('coach-notes'), false); g.setOptIn('coach-notes', true); assert.equal(g.on('coach-notes'), true);
  assert.equal(g.state('game-events'), 'experimental'); assert.equal(g.on('game-events'), true);
  const live = await R.loadRelease({search: '?release=live', fetchImpl: fakeFetch(files)});
  assert.equal(live.devConfig, false); assert.equal(R.createFeatureGate(live).on('coach-notes'), false);
  const d = await R.loadRelease({search: '?release=dev', fetchImpl: fakeFetch({'/app/release.json': files['/app/release.json']})});
  assert.equal(d.devConfig, true);
});

test('?dev=1: 숨김 ui 기능은 보이고, 숨김 칸 기능은 실험 묶음', () => {
  const rel = {states: {...defaults, 'coach-notes': 'hidden', 'game-events': 'hidden'}, dev: true};
  const g = R.createFeatureGate(rel);
  assert.equal(g.state('coach-notes'), 'live'); assert.equal(g.on('coach-notes'), true);
  assert.equal(g.state('game-events'), 'experimental');
  assert.equal(g.state('ball-track-ft'), 'experimental');
  const s = R.createFeatureGate({states: defaults});
  assert.equal(s.on('ball-track-ft'), false); assert.equal(s.on('ab-repeat'), true); assert.equal(s.on('unknown-x'), true);
});

test('주소 덮어쓰기 ?rel_<id>=<state>(점검용), 틀린 값은 무시', () => {
  const o = R.applyOverrides(defaults, '?release=live&rel_youtube-link=hidden&rel_game-events=live&rel_ab-repeat=bogus&rel_match-timeline=hidden');
  assert.equal(o['youtube-link'], 'hidden'); assert.equal(o['game-events'], 'live'); assert.equal(o['ab-repeat'], 'live'); assert.equal(o['match-timeline'], 'live');
});
