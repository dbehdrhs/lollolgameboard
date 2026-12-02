// #25 3단계 앱 옵션 확인: '공 추적 + 학습 검출기' 기본 꺼짐, 켜면 balltrack-ft-qN.json으로 같은 표시 규칙(실측/추정/위치 불명)을 쓰는지,
// 사용자 확인 6장면(3Q)에서 1초 간격으로 공 표시를 #22 추적만(ft 꺼짐)과 비교한다. 끄기 연동(공 추적 끄면 ft도 꺼짐)도 본다.
// __CHECK_ARG__ = {q: 3, scenes: [50, 96, 168, 978, 1072, 1252], len: 8, step: 1}  (4단계: 영역 밖 새 관측 시각을 장면에 더해 굵은 테두리(ftnew)도 본다)
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  const fetched = () => performance.getEntriesByType('resource').map(e => e.name.split('/').pop()).filter(n => n.startsWith('balltrack'));
  out.defaultOff = {track: $('field-balltrack').checked, ft: $('field-balltrack-ft').checked, ftLegendHidden: [...document.querySelectorAll('.ball-track-ft-legend')].every(e => e.hidden), fetched: fetched()};
  if (!($('field-enabled')?.checked ?? true)) { $('field-enabled').click(); await sleep(300); }
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'quarter'); await sleep(500); }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const look = () => { const layer = document.querySelector('.field-layer'); const ball = layer?.querySelector('.auto-marker.ball'), note = layer?.querySelector('.ball-unknown-note');
    return {state: ball ? (ball.classList.contains('ball-est') ? 'est' : 'obs') : (note ? 'unknown' : 'none'), ft: !!ball?.title?.includes('학습 검출기'), ftnew: !!ball?.classList.contains('ftnew')}; };
  const pass = async () => {
    const r = [];
    for (const t0 of ARG.scenes) for (let t = t0; t <= t0 + ARG.len; t += ARG.step) { await seek(t); await sleep(250); r.push({t, ...look()}); }
    return r;
  };
  $('field-balltrack').click(); await sleep(300);
  await seek(ARG.scenes[0]); await sleep(1200);   // 자료 불러오기
  const off = await pass();
  $('field-balltrack-ft').click(); await sleep(300);
  await seek(ARG.scenes[0]); await sleep(1200);
  out.ftOn = {track: $('field-balltrack').checked, ft: $('field-balltrack-ft').checked, ftLegendVisible: [...document.querySelectorAll('.ball-track-ft-legend')].some(e => !e.hidden), fetched: fetched()};
  const on = await pass();
  const cnt = a => a.reduce((m, x) => (m[x.state] = (m[x.state] || 0) + 1, m), {});
  out.scenes = ARG.scenes.map(t0 => { const a = off.filter(x => x.t >= t0 && x.t <= t0 + ARG.len), b = on.filter(x => x.t >= t0 && x.t <= t0 + ARG.len);
    return {t0, off: cnt(a), on: cnt(b), onFtTitled: b.filter(x => x.ft).length, onFtNew: b.filter(x => x.ftnew).length, changed: a.filter((x, k) => x.state !== b[k].state).length}; });
  out.offFtTitled = off.filter(x => x.ft).length;
  // 공 추적을 끄면 ft도 꺼지고 기존 공 표시로 돌아감
  $('field-balltrack').click(); await sleep(300);
  out.afterTrackOff = {track: $('field-balltrack').checked, ft: $('field-balltrack-ft').checked, ftLegendHidden: [...document.querySelectorAll('.ball-track-ft-legend')].every(e => e.hidden), trackLegendHidden: [...document.querySelectorAll('.ball-track-legend')].every(e => e.hidden)};
  // ft만 켜면 공 추적도 함께 켜짐
  $('field-balltrack-ft').click(); await sleep(300);
  out.ftAlone = {track: $('field-balltrack').checked, ft: $('field-balltrack-ft').checked};
  $('field-balltrack').click(); await sleep(200);
  const lab = $('field-balltrack-ft').closest('label').getBoundingClientRect();
  out.layout = {ftLabel: [lab.left, lab.top, lab.width, lab.height].map(Math.round), scrollW: document.documentElement.scrollWidth, innerW: innerWidth};
  return out;
})()
