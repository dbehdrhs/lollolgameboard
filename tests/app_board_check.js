// 앱 점검(임시 브라우저 프로필): 재생 제어 위치, 자동 레이어 동기·미처리 표시·배너·수동/자동 구분.
(async () => {
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 300) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }   // 이전 폭 점검이 남긴 3D 저장값 되돌림
  const r = el => { const b = el.getBoundingClientRect(); return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height), bottom: Math.round(b.bottom)}; };
  const panel = document.querySelector('.video-panel'), tr = document.querySelector('.transport'), vw = document.querySelector('.video-wrap');
  out.layout = {transportInsideVideoPanel: tr.closest('.video-panel') === panel, videoWrap: r(vw), transport: r(tr), panel: r(panel), board: r(document.querySelector('.board-panel')),
    gapVideoToTransport: Math.round(tr.getBoundingClientRect().top - vw.getBoundingClientRect().bottom), sameWidth: Math.abs(tr.getBoundingClientRect().width - vw.getBoundingClientRect().width) <= 2,
    horizontalOverflow: document.documentElement.scrollWidth > innerWidth + 1};
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(150); };
  const markers = () => [...document.querySelectorAll('#auto-layer .auto-marker')];
  const snapshot = () => markers().map(m => [m.className, m.style.left, m.style.top, m.dataset.id || '']);
  await seek(44);
  out.at44 = {markers: markers().length, persons: markers().filter(m => m.classList.contains('person')).length, balls: markers().filter(m => m.classList.contains('ball')).length,
    est: markers().filter(m => m.classList.contains('est')).length, status: $('auto-status').textContent, banner: $('auto-banner').textContent, bannerVisible: !$('auto-banner').hidden,
    manualTokens: document.querySelectorAll('#tokens .token').length};
  if (innerWidth >= 1200) {
    const before = JSON.stringify(snapshot()), t0 = v.currentTime;
    v.muted = true; await v.play(); await sleep(1200); v.pause(); await sleep(200);
    out.play = {advancedSeconds: +(v.currentTime - t0).toFixed(2), markersChanged: JSON.stringify(snapshot()) !== before, frameStatus: $('auto-status').textContent};
    $('auto-estimates').click(); await sleep(100); out.withEstimates = markers().length; out.estAfterToggle = markers().filter(m => m.classList.contains('est')).length;
    $('auto-estimates').click(); await sleep(100);
    await seek(20); out.at20 = {markers: markers().length, status: $('auto-status').textContent};
    await seek(44);
    // 수동 토큰 하나 놓고 자동 마커와 구분되는지(모양·레이어)
    $('number').value = 7; $('add-home').click();
    const b = $('pitch').getBoundingClientRect();
    $('pitch').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, pointerId: 1, pointerType: 'mouse', clientX: b.left + .2 * b.width, clientY: b.top + .2 * b.height}));
    await sleep(150);
    const tok = document.querySelector('#tokens .token'), mk = markers().find(m => m.classList.contains('person'));
    out.distinct = {manualClass: tok?.className, manualSize: tok && Math.round(tok.getBoundingClientRect().width), autoClass: mk?.className, autoSize: mk && Math.round(mk.getBoundingClientRect().width),
      autoPointerEvents: getComputedStyle($('auto-layer')).pointerEvents,
      savedProjectHasAuto: JSON.stringify(JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || '{}')).includes('auto-marker')};
    $('create-tactic').click(); await sleep(200);
    out.tactics = {modePressed: $('tactics-mode').getAttribute('aria-pressed'), status: $('auto-status').textContent, layerHidden: $('auto-layer').hidden, bannerHidden: $('auto-banner').hidden};
    $('analysis-mode').click(); await sleep(150);
    out.afterTactics = {layerHidden: $('auto-layer').hidden, markers: markers().length};
    $('undo').click(); await sleep(100); $('undo').click(); await sleep(100);
    out.manualTokensAfterUndo = document.querySelectorAll('#tokens .token').length;
    await seek(49.0); out.at49 = {balls: markers().filter(m => m.classList.contains('ball')).length, status: $('auto-status').textContent};
    // 카메라 시야: 1Q 40–50초 여러 시각에서 시야 사각형 위치, 음영, 수동 범위 숨김, 보간 마커
    out.view = [];
    for (const t of [40.5, 42, 44, 46, 47.5, 49]) {
      await seek(t);
      const fr = document.querySelector('#auto-view .av-frame');
      out.view.push({t, viewHidden: $('auto-view').hidden, left: fr.style.left, width: fr.style.width, manualMaskShown: getComputedStyle($('camera-mask')).display !== 'none',
        interp: markers().filter(m => m.classList.contains('interp')).length, pending: markers().filter(m => m.classList.contains('pending')).length,
        status: $('auto-status').textContent.split(' · ').filter(x => x.startsWith('시야')).join('')});
    }
    $('auto-view-toggle').click(); await sleep(100); out.viewToggleOff = $('auto-view').hidden && getComputedStyle($('camera-mask')).display !== 'none'; $('auto-view-toggle').click(); await sleep(100);
    $('auto-interp').click(); await sleep(100); out.interpToggleOffCount = markers().filter(m => m.classList.contains('interp')).length; $('auto-interp').click(); await sleep(100);
    // 선택 옵션: 기본값 확인 → 확장 공/확장 추적/평활 끄기 → 기본 복귀
    await seek(44);
    const balls = () => markers().filter(m => m.classList.contains('ball'));
    out.options = {defaultBall: $('auto-ball-mode').value, defaultTrack: $('auto-track-mode').value, defaultSmooth: $('auto-smooth').checked,
      badgeHiddenDefault: $('auto-badge').hidden, baseBalls: balls().length, baseAlt: balls().filter(m => m.classList.contains('alt')).length,
      smoothedMarkers: markers().filter(m => m.classList.contains('smoothed')).length};
    const pick = async (id, v) => { const el = $(id); el.value = v; el.dispatchEvent(new Event('change')); await sleep(120); };
    await pick('auto-ball-mode', 'b2t');
    out.options.b2tBalls = balls().length; out.options.b2tAlt = balls().filter(m => m.classList.contains('alt')).length; out.options.badgeB2t = $('auto-badge').textContent;
    await pick('auto-track-mode', 'ext');
    out.options.extLabels = markers().map(m => m.dataset.label).filter(Boolean).slice(0, 3); out.options.badgeBoth = $('auto-badge').textContent;
    const p0 = markers().find(m => m.classList.contains('person'))?.style.left;
    $('auto-smooth').click(); await sleep(120); out.options.smoothOffMarkers = markers().filter(m => m.classList.contains('smoothed')).length;
    out.options.leftChangedBySmooth = p0 !== markers().find(m => m.classList.contains('person'))?.style.left;
    $('auto-smooth').click(); await pick('auto-ball-mode', 'b2'); await pick('auto-track-mode', 'base');
    out.options.badgeHiddenAfter = $('auto-badge').hidden;
    // 재생 중 시야 사각형이 따라 움직이는지
    await seek(46.0); v.muted = true; const lefts = new Set();
    await new Promise(res => { let n = 0; const cb = () => { lefts.add(document.querySelector('#auto-view .av-frame').style.left); if (++n >= 60) { res(); return; } v.requestVideoFrameCallback(cb); }; v.requestVideoFrameCallback(cb); v.play(); });
    v.pause(); out.viewMovesDuringPlayback = lefts.size;
    // 재생 중 표시 프레임 일치(rVFC mediaTime 기준, 100프레임)
    await seek(40.2); v.muted = true;
    const matches = []; let n = 0;
    await new Promise(res => { const cb = (now, meta) => { matches.push(window.__autoOverlay.lastFrame() === Math.floor(meta.mediaTime * 25 + 1e-6)); if (++n >= 100) { res(); return; } v.requestVideoFrameCallback(cb); }; v.requestVideoFrameCallback(cb); v.play(); });
    v.pause(); await sleep(200);
    out.playbackFrameMatch = {frames: matches.length, matched: matches.filter(Boolean).length};
    out.pitchDimmed = $('pitch').classList.contains('auto-on') && getComputedStyle(document.querySelector('.pitch-lines')).opacity;
    out.labelSample = markers().find(m => m.dataset.label)?.dataset.label ?? null;
    // 전체 쿼터: 여러 시각, 평가 보호 구간, 지연 로드 상한
    out.full = {};
    for (const t of [5, 120, 302, 450, 605, 800, 1100, 1400]) {
      await seek(t); await sleep(400);
      out.full[t] = {markers: markers().length, balls: markers().filter(m => m.classList.contains('ball')).length, status: $('auto-status').textContent};
    }
    out.loadedFilesAfterSeeks = window.__autoOverlay?.loadedFiles?.() ?? null;
    await seek(44); $('view-3d').click(); await sleep(300);
    out.view3d = {layerHidden: $('auto-layer').hidden, bannerHidden: $('auto-banner').hidden, status: $('auto-status').textContent};
    // 스크린샷은 이 상태(3D)로 찍힌다. 900/480은 2D 상태로 찍힌다.
    // 단축키 회귀: → 10초
    const t1 = v.currentTime; document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}));
    await wait(() => !v.seeking && Math.abs(v.currentTime - Math.min(v.duration, t1 + 10)) < .06, 'arrow');
    out.arrowRight = +(v.currentTime - t1).toFixed(2);
    await seek(44);
  }
  return out;
})()
