// #23 여러 시점 정렬(app/sync_core.mjs) 단위 시험
import test from 'node:test';
import assert from 'node:assert/strict';
import * as S from '../app/sync_core.mjs';

const ref = {id: 'A', fps: 29.975, duration: 1311.27, segments: [{src_start: 0, src_end: 1311.27, offset: 0, method: 'ref', status: 'ref'}]};
const edt = {id: 'B', fps: 25, duration: 1225.8, segments: [
  {src_start: 0, src_end: 639.16, offset: 14.6216, status: 'auto'},
  {src_start: 639.16, src_end: 725.04, offset: 27.7006, status: 'auto'},
  {src_start: 725.04, src_end: 758.48, offset: 42.7281, status: 'uncertain'},
]};
const quarter = {q: 1, ref: 'A', videos: [ref, edt]};

test('영상 1개 쿼터: 경기 시간 = 영상 시각, 시점 1/1', () => {
  const q = S.singleVideoQuarter(2, {file: 'video/x 2Q.mp4', fps: 25, duration: 1445.26});
  assert.deepEqual(S.validateQuarter(q), []);
  for (const s of [0, 0.04, 100, 1445.2]) {
    assert.equal(S.toMatch(q.videos[0], s).t, s);
    assert.equal(S.toVideo(q.videos[0], s).s, s);
    assert.deepEqual(S.coverage(q, s), {n: 1, N: 1, missing: []});
  }
  assert.equal(S.toVideo(q.videos[0], 1445.26), null);   // 끝난 뒤
});

test('구간별 offset: 영상 시각 ↔ 경기 시간 왕복', () => {
  for (const s of [0, 10, 639.15, 639.16, 700, 725.03]) {
    const m = S.toMatch(edt, s);
    const back = S.toVideo(edt, m.t);
    assert.ok(Math.abs(back.s - s) < 1e-9, `${s}`);
    assert.equal(back.seg, m.seg);
  }
  assert.equal(S.toMatch(edt, 639.16).seg.offset, 27.7006);   // 컷 시각은 뒤 구간
});

test('편집으로 잘린 경기 시간·시작 전은 시점 n/N과 이유', () => {
  assert.deepEqual(S.coverage(quarter, 5), {n: 1, N: 2, missing: [{id: 'B', why: 'gap'}]});        // B 시작 전(14.6초 전)
  const cutGap = 639.16 + 14.6216 + 5;                                                           // 첫 컷에서 잘린 13초 안
  assert.equal(S.toVideo(edt, cutGap), null);
  assert.equal(S.coverage(quarter, cutGap).n, 1);
  assert.deepEqual(S.coverage(quarter, 700 + 27.7006), {n: 2, N: 2, missing: []});
  assert.deepEqual(S.coverage(quarter, 740 + 42.7281).missing, [{id: 'B', why: 'uncertain'}]);  // 불확실 구간은 쓰지 않음
});

test('자료 점검: 겹침·기준 없음·offset 없음', () => {
  assert.deepEqual(S.validateQuarter(quarter), []);
  const bad = {q: 1, ref: 'Z', videos: [{...edt, segments: [{src_start: 0, src_end: 10, offset: 0, status: 'auto'}, {src_start: 9, src_end: 20, status: 'auto'}]}]};
  const p = S.validateQuarter(bad);
  assert.ok(p.some(x => x.includes('겹침')));
  assert.ok(p.some(x => x.includes('offset 없음')));
  assert.ok(p.some(x => x.includes('기준 영상')));
});

test('가장 가까운 프레임(고정 fps)', () => {
  assert.deepEqual(S.nearestFrame({fps: 25}, 1.019), {frame: 25, s: 1});
  assert.deepEqual(S.nearestFrame({fps: 25}, 1.021), {frame: 26, s: 1.04});
});

test('시각 표기: 초와 분·초', () => {
  assert.equal(S.fmtSec(152.4), '152.4초(2분 32.4초)');
  assert.equal(S.fmtSec(150), '150초(2분 30초)');
  assert.equal(S.fmtSec(120), '120초(2분)');
  assert.equal(S.fmtSec(14.62, 2), '14.62초');
});

test('분석 출력(segments.json) → 쿼터 자료, 불확실 구간 유지', () => {
  const res = {meta: {ref: 'video/261206_01/WIZZ6811.MOV', edt: 'video/261206_01/b.mp4', ref_len_s: 1311.27, edt_len_s: 1225.8},
    segments: [{src_start: 0, src_end: 639.16, offset: 14.62, status: 'auto', method: 'audio', score: 0.9},
               {src_start: 639.16, src_end: 700, offset: null, status: 'uncertain', method: 'audio'}]};
  const q = S.quarterFromSegments(res, {refFps: 29.975, edtFps: 25});
  assert.deepEqual(S.validateQuarter(q), []);
  assert.equal(q.videos[1].segments[1].status, 'uncertain');
  assert.equal(S.toVideo(q.videos[1], 650 + 14.62), null);                    // offset 없는 구간은 놓지 않는다
  assert.equal(S.coverage(q, 650 + 14.62).missing[0].why, 'uncertain');      // 그 구간이 덮는지 모름
  assert.ok(Math.abs(S.toVideo(q.videos[1], 650).s - 635.38) < 1e-9);       // 경기 650초는 첫 구간
});
