// 팀 색(자동 추정)·우리 팀 지정·추적 번호 단위 수동 지정·실행취소를 실제 앱에서 확인한다(임시 프로필, 사용자 저장자료와 무관).
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth, times: []};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const persons = () => [...document.querySelectorAll('#auto-layer .auto-marker.person')];
  const count = () => { const c = {}; for (const m of persons()) { const t = [...m.classList].find(x => x.startsWith('team-') && x !== 'team-manual') || 'none'; c[t] = (c[t] || 0) + 1; } return c; };
  out.before = {checked: $('auto-team').checked, panelHidden: $('auto-team-panel').hidden};
  await seek(ARG.times[0]); await sleep(300);
  out.offCounts = count();
  if (!$('auto-team').checked) { $('auto-team').click(); }
  await wait(() => persons().some(m => m.classList.contains('team')), 'team classes', 300).catch(() => {});
  for (const t of ARG.times) {
    await seek(t);
    await wait(() => !/불러오는 중/.test($('auto-status').textContent), 'load ' + t, 600).catch(() => {});
    await sleep(400);
    out.times.push({t, counts: count(), status: $('auto-status').textContent.slice(-120), title: persons()[0]?.title || null});
  }
  // 우리 팀 지정 → 이름 바뀜
  $('team-ours').value = 'team1'; $('team-ours').dispatchEvent(new Event('change')); await sleep(300);
  out.oursTitle = persons().find(m => m.classList.contains('team-team1'))?.title || null;
  // 수동 지정: 첫 번째 추적 번호를 '기타'로
  const sel = $('team-fix-id');
  await wait(() => sel.options.length > 1, 'fix options');
  out.fixOptions = sel.options.length - 1;
  sel.value = sel.options[1].value; const key = sel.value;
  $('auto-team-panel').querySelector('button[data-team="other"]').click(); await sleep(400);
  const store = JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || '{}');
  out.manual = {key, saved: Object.entries(store.project?.quarters?.[String(ARG.quarter || 1)]?.teamFix || {}), manualMarkers: persons().filter(m => m.classList.contains('team-manual')).length,
                optionText: [...sel.options].find(o => o.value === key)?.textContent, notice: $('notice').textContent};
  await sleep(200);
  out.final = {counts: count(), badge: $('auto-badge').textContent, panelHidden: $('auto-team-panel').hidden};
  document.querySelector('.board-panel').scrollIntoView();
  return out;
})()
