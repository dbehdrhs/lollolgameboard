// 1Q 전체 자동 데이터 점검: 여러 시각에서 마커·시야·상태, 마지막 시각에서 멈춘 화면을 캡처한다.
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth, times: []};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  if (ARG.quarter) {   // 쿼터 영상 전환(선택 상자 텍스트가 'NQ'로 시작)
    const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.quarter + 'Q'));
    if (!opt) throw Error('quarter option ' + ARG.quarter);
    if (sel.value !== opt.value) { const src0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 2, 'quarter video', 600); }
    out.quarterLabel = opt.textContent.trim();
  }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const markers = () => [...document.querySelectorAll('#auto-layer .auto-marker')];
  for (const t of ARG.times) {
    const t0 = performance.now();
    await seek(t);
    await wait(() => !/불러오는 중/.test($('auto-status').textContent), 'load ' + t, 600).catch(() => {});
    await sleep(200);
    const fr = document.querySelector('#auto-view .av-frame'), ms = markers();
    out.times.push({t, ms: Math.round(performance.now() - t0), persons: ms.filter(m => m.classList.contains('person')).length, balls: ms.filter(m => m.classList.contains('ball')).length,
      interp: ms.filter(m => m.classList.contains('interp')).length, viewHidden: $('auto-view')?.hidden ?? 'removed(#29)', viewLeft: fr?.style.left, viewWidth: fr?.style.width,
      status: $('auto-status').textContent});
  }
  if (ARG.play) {
    await seek(ARG.play); v.muted = true; let n = 0, ok = 0;
    await new Promise(res => { const cb = (now, meta) => { const s = $('auto-status').textContent.match(/프레임 (\d+)/); if (s && +s[1] === Math.round(meta.mediaTime * 25)) ok++; if (++n >= 100) { res(); return; } v.requestVideoFrameCallback(cb); }; v.requestVideoFrameCallback(cb); v.play(); });
    v.pause(); out.play = {frames: n, statusFrameMatches: ok};
  }
  await seek(ARG.final); await sleep(400);
  out.finalStatus = $('auto-status').textContent;
  document.querySelector('.board-panel').scrollIntoView();
  return out;
})()
