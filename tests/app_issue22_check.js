// #22 공 추적 표시 확인: 지정한 쿼터·시각마다 작전판의 공 표시(실측/추정+범위/위치 불명 문구)와 범례를 기록한다.
// __CHECK_ARG__ = {cases: [{name, q, t, expect: 'obs'|'est'|'unknown'}]}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth, cases: []};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const look = () => { const layer = document.querySelector('.field-layer'); const ball = layer?.querySelector('.auto-marker.ball'), note = layer?.querySelector('.ball-unknown-note');
    return {ball, range: layer?.querySelector('.ball-range'), note, state: ball ? (ball.classList.contains('ball-est') ? 'est' : 'obs') : (note ? 'unknown' : 'none')}; };
  // 기본(옵션 꺼짐): 기존 공 표시 그대로인지 첫 장면에서 본다
  out.defaultOff = {checked: $('field-balltrack').checked, legendHidden: [...document.querySelectorAll('.ball-track-legend')].every(e => e.hidden)};
  {
    const c = ARG.cases[0]; await seek(c.t); await sleep(900); await seek(c.t); await sleep(300);
    const l = look(); out.defaultOff.first = {t: c.t, state: l.state, ballClass: l.ball?.className || null, range: !!l.range, note: !!l.note};
  }
  $('field-balltrack').click(); await sleep(300);
  out.toggledOn = {checked: $('field-balltrack').checked};
  for (const c of ARG.cases) {
    const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(c.q + 'Q'));
    if (sel.value !== opt.value) { const src0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 2, 'quarter', 600); }
    await seek(c.t); await sleep(900);   // 공 추적 자료·경기장 조각 불러오기
    await seek(c.t); await sleep(400);
    const layer = document.querySelector('.field-layer');
    const ball = layer?.querySelector('.auto-marker.ball');
    const range = layer?.querySelector('.ball-range');
    const note = layer?.querySelector('.ball-unknown-note');
    const state = ball ? (ball.classList.contains('ball-est') ? 'est' : 'obs') : (note ? 'unknown' : 'none');
    out.cases.push({name: c.name, q: c.q, t: c.t, expect: c.expect, state, ok: state === c.expect, ballClass: ball?.className || null, ballTitle: ball?.title?.slice(0, 90) || null,
      range: range ? {w: range.style.width, h: range.style.height} : null, note: note?.textContent || null, fieldOn: $('pitch').classList.contains('field-on'), status: $('field-status').textContent.slice(0, 60)});
  }
  out.legend = [...document.querySelectorAll('#team-legend .legend-ball')].map(e => e.parentElement.textContent.trim());
  // 배치 측정(마지막 장면 상태): 위치 불명 문구가 실제로 맨 위에 보이는지, 범례·옵션 칸이 화면 안에 있는지, 가로 넘침
  const rect = e => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); };
  const n = document.querySelector('.ball-unknown-note');
  if (n) { n.scrollIntoView({block: 'center'}); await sleep(150);
    // 판 레이어는 pointer-events:none이라 elementFromPoint가 건너뛴다. 측정할 때만 잠깐 켜서 그 위를 덮는 요소가 있는지 본다
    const ly = n.parentElement, pe = [ly.style.pointerEvents, n.style.pointerEvents]; ly.style.pointerEvents = 'auto'; n.style.pointerEvents = 'auto';
    const r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    ly.style.pointerEvents = pe[0]; n.style.pointerEvents = pe[1];
    out.layout = {note: rect(n), noteOnTop: hit === n || n.contains(hit), hitAt: hit ? (hit.id || hit.className || hit.tagName) : null, pitch: rect($('pitch'))}; }
  out.layout = {...(out.layout || {}), legend: [...document.querySelectorAll('.ball-track-legend')].map(e => ({text: e.textContent.trim(), rect: rect(e), hidden: e.hidden})),
    toggle: rect($('field-balltrack').closest('label')), scrollW: document.documentElement.scrollWidth, innerW: innerWidth};
  document.querySelector('.board-panel').scrollIntoView();
  return out;
})()
