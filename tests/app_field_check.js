// 경기장 좌표(실험) 옵션을 실제 앱에서 확인한다(임시 프로필).
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth, times: []};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  if (ARG.quarter) {   // 쿼터 영상 전환(선택 상자 텍스트가 'NQ'로 시작)
    const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.quarter + 'Q'));
    if (sel.value !== opt.value) { const src0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 2, 'quarter video', 600); }
  }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  out.before = {checked: ($('field-enabled')?.checked ?? true), fieldOn: $('pitch').classList.contains('field-on')};
  await seek(ARG.times[0]); await sleep(300);
  if (!$('auto-team').checked) $('auto-team').click();
  if (!($('field-enabled')?.checked ?? true)) $('field-enabled').click();
  await wait(() => $('pitch').classList.contains('field-on'), 'field on', 400).catch(() => {});
  for (const t of ARG.times) {
    await seek(t); await sleep(500);
    const ms = [...document.querySelectorAll('.field-layer .field-marker')];
    out.times.push({t, fieldOn: $('pitch').classList.contains('field-on'), markers: ms.length, sus: ms.filter(m => m.classList.contains('field-sus')).length,
      teams: ms.reduce((a, m) => { const c = [...m.classList].find(x => x.startsWith('team-') && x !== 'team-manual'); if (c) a[c] = (a[c] || 0) + 1; return a; }, {}),
      autoLayerVisible: getComputedStyle($('auto-layer')).display !== 'none', status: $('field-status').textContent, warn: $('field-warning').hidden ? null : $('field-warning').textContent.slice(0, 40)});
  }
  $('field-length').value = '90'; $('field-length').dispatchEvent(new Event('change')); await sleep(300);
  out.dims = {assumed: $('field-assumed').textContent, saved: JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || '{}').project?.field};
  if (ARG.calib) {   // 재보정: 4점 클릭 → 저장·변환 계산, 되돌리기
    await seek(ARG.calib.t); await sleep(400);
    $('calib-toggle').click(); await sleep(200);
    const ov = document.querySelector('.calib-overlay'), r = $('video').getBoundingClientRect(), s = Math.min(r.width / 1280, r.height / 720), ox = r.left + (r.width - 1280 * s) / 2, oy = r.top + (r.height - 720 * s) / 2;
    const sel = $('calib-landmark');
    for (const [name, x, y] of ARG.calib.points) {
      sel.value = name;
      ov.dispatchEvent(new PointerEvent('pointerdown', {clientX: ox + x * s, clientY: oy + y * s, bubbles: true}));
      await sleep(150);
    }
    const proj = JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || '{}').project;
    out.calib = {overlayVisible: !ov.hidden, dots: ov.querySelectorAll('.calib-pt').length, info: $('calib-info').textContent.slice(-90),
                 saved: proj?.quarters?.['1']?.fieldCalib?.map(c => ({time: c.time, n: c.points.length}))};
    $('calib-undo').click(); await sleep(200);
    out.calibAfterUndo = {dots: ov.querySelectorAll('.calib-pt').length};
    document.querySelector('.video-panel').scrollIntoView();
    await sleep(200);
    return out;
  }
  await seek(ARG.final); await sleep(500);
  document.querySelector('.board-panel').scrollIntoView();
  return out;
})()
