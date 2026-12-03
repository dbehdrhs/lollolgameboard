// #40 YouTube 링크 해석·대응표·검사(yt_core.mjs). 화면·네트워크 없이 돈다.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as Y from '../app/yt_core.mjs';
import {validateProject, freshProject} from '../app/model.mjs';

test('parseYouTubeId accepts common link shapes and bare ids, rejects others', () => {
  for (const s of ['laD1_TPChw8', 'https://youtu.be/laD1_TPChw8', 'https://www.youtube.com/watch?v=laD1_TPChw8&t=30', 'https://m.youtube.com/watch?v=laD1_TPChw8',
    'https://www.youtube.com/embed/laD1_TPChw8', 'https://www.youtube-nocookie.com/embed/laD1_TPChw8', 'https://youtube.com/shorts/laD1_TPChw8', 'https://youtube.com/live/laD1_TPChw8?si=x'])
    assert.equal(Y.parseYouTubeId(s), 'laD1_TPChw8', s);
  for (const s of ['', 'abc', 'https://example.com/watch?v=laD1_TPChw8', 'https://youtube.com/watch?v=short', 'https://youtu.be/', 'javascript:alert(1)'])
    assert.equal(Y.parseYouTubeId(s), null, s);
});

test('parseStart reads t/start in seconds or h/m/s', () => {
  assert.equal(Y.parseStart('https://youtu.be/laD1_TPChw8?t=90'), 90);
  assert.equal(Y.parseStart('https://youtu.be/laD1_TPChw8?t=1m30s'), 90);
  assert.equal(Y.parseStart('https://www.youtube.com/watch?v=laD1_TPChw8&start=5'), 5);
  assert.equal(Y.parseStart('laD1_TPChw8'), 0);
});

test('links: project entries win over known ones; time conversion with offset; nearest rate', () => {
  assert.equal(Y.linkForQuarter({}, 1).id, 'laD1_TPChw8');
  const p = {youtube: {links: [{id: 'AAAAAAAAAAA', quarter: 1, offset: 0}, {id: 'laD1_TPChw8', quarter: 2, offset: 0.2}]}};
  assert.equal(Y.linkForQuarter(p, 1).id, 'AAAAAAAAAAA');
  assert.equal(Y.linkFor(p, 'laD1_TPChw8').quarter, 2);
  assert.equal(Y.linkForQuarter(p, 3), null);
  assert.equal(Y.toMedia(10, 0.015), 10.015);
  assert.equal(Y.toYouTube(10.015, 0.015), 10);
  assert.equal(Y.toYouTube(0.01, 0.015), 0);
  assert.equal(Y.nearestRate(1.4), 1.5);
  assert.equal(Y.nearestRate(3), 2);
});

test('project JSON: youtube is optional and validated (backward compatible)', () => {
  const videos = [1, 2, 3, 4].map(q => ({quarter: q, duration: 1400}));
  const base = freshProject();
  assert.equal(validateProject(base, videos).youtube, undefined);
  const ok = validateProject({...base, youtube: {links: [{id: 'laD1_TPChw8', quarter: 1, offset: 0.0154}]}}, videos);
  assert.deepEqual(ok.youtube, {links: [{id: 'laD1_TPChw8', quarter: 1, offset: 0.015}]});
  for (const bad of [{links: 'x'}, {links: [{id: 'bad'}]}, {links: [{id: 'laD1_TPChw8', quarter: 5}]}, {links: [{id: 'laD1_TPChw8', offset: 99}]},
    {links: [{id: 'laD1_TPChw8'}, {id: 'laD1_TPChw8'}]}])
    assert.throws(() => validateProject({...base, youtube: bad}, videos));
});
