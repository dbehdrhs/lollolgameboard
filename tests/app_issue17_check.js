// #17 카메라 각도(시야 부채꼴) 확인: 실제 앱에서 경기장 좌표를 켜고 시야 다각형이 꼬이지 않는지, 부채꼴 두 선이 카메라에서 먼 쪽으로 곧게 뻗는지 본다.
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth, cases: []};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const pts = s => (s || '').trim().split(/\s+/).filter(Boolean).map(p => p.split(',').map(Number));
  const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const selfX = P => { const n = P.length; for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) { if (i === 0 && j === n - 1) continue; const a = P[i], b = P[(i + 1) % n], c = P[j], d = P[(j + 1) % n]; if (cr(c, d, a) * cr(c, d, b) < -1e-6 && cr(a, b, c) * cr(a, b, d) < -1e-6) return true; } return false; };
  for (const c of ARG.cases) {
    const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(c.q + 'Q'));
    if (sel.value !== opt.value) { const src0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 2, 'quarter video', 600); }
    await seek(c.t); await sleep(300);
    if (!($('field-enabled')?.checked ?? true)) $('field-enabled').click();
    await wait(() => $('pitch').classList.contains('field-on'), 'field on', 400).catch(() => {});
    await seek(c.t); await sleep(600);
    const view = pts(document.querySelector('.field-svg .field-view')?.getAttribute('points'));
    const fan = pts(document.querySelector('.field-svg .field-fan')?.getAttribute('points'));
    out.cases.push({q: c.q, t: c.t, fieldOn: $('pitch').classList.contains('field-on'), viewPts: view.length, viewSelfCross: selfX(view),
      fan, fanEndsY: fan.length === 3 ? [fan[0][1], fan[2][1]] : null, camY: fan[1]?.[1] ?? null, status: $('field-status').textContent.slice(0, 60)});
  }
  document.querySelector('.board-panel').scrollIntoView();
  return out;
})()
