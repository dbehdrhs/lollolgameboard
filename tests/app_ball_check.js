// 공 기본(B2)과 옵션(B2t, 등급 표시)을 실제 앱에서 확인한다(임시 프로필). ARG = {times: [초...], switchTo: 'b2t'}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  out.defaultMode = $('auto-ball-mode').value;
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const balls = () => [...document.querySelectorAll('#auto-layer .auto-marker.ball, .auto-marker.ball')].filter(e => !e.classList.contains('field-marker') && !e.classList.contains('legend'));
  const grade = e => e.classList.contains('low') ? 'low' : e.classList.contains('interp') ? 'interp' : 'obs';
  const count = async () => { const r = {}; for (const t of ARG.times) { await seek(t); await sleep(250); r[t] = balls().map(grade).join(',') || '-'; } return r; };
  out.defaultView = await count();
  out.lowTitle = (balls().find(e => e.classList.contains('low')) || {}).title || null;
  out.badge = $('auto-badge')?.textContent || '';
  $('auto-ball-mode').value = ARG.switchTo || 'b2t'; $('auto-ball-mode').dispatchEvent(new Event('change'));
  out.switched = await count();
  out.lowTitle = (balls().find(e => e.classList.contains('low')) || {}).title || null;
  out.badgeSwitched = document.querySelector('[id*=badge]')?.textContent || '';
  return out;
})()
