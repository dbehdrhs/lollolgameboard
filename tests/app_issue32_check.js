// #32 수락 기준 확인(docs/design/review-32.md '수락 기준 제안' 1–6 + 사용자 답 '8 유지').
// appcheck의 새 임시 프로필(브라우저 저장소)에서만 기록·장면을 만든다. 서버 쪽 사용자 자료(정답·명단 등)에는 쓰지 않는다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue32_check.js --check-arg '{"t":30}' --widths 1440 --app-port 8791 --cdp-port 9241 --out <dir>
//       390: --mobile --widths 390 --height 844
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const txt = el => (el ? el.textContent : '').replace(/\s+/g, ' ').trim();
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(1000);
  const out = {width: innerWidth, coarse: matchMedia('(pointer: coarse)').matches};

  // 4. 첫 알림(새 프로필): 자동 작전판 기준
  out.firstNotice = txt($('notice'));
  ok(/자동/.test(out.firstNotice) && !/선수 위치는 수동으로 기록하세요/.test(out.firstNotice), '4 첫 알림 문구');

  $('time-input').value = ARG.t; $('seek').click(); await sleep(1200);

  // 3. 건너뛰기 링크: DOM(=Tab) 첫 정지, 누르면 작전판에 초점. 기본 Tab 정지 수(접힌 묶음 닫힘, 숨은 건너뛰기 링크 포함)
  const FOC = 'a[href], button:not([disabled]), select:not([disabled]), input:not([disabled]):not([type=hidden]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"]), video[controls]';
  const stops = [...document.querySelectorAll(FOC)].filter(e => e.tabIndex >= 0 && (e.id === 'skip-board' || vis(e)));
  const skip = $('skip-board');
  out.tab = {first: stops[0]?.id || stops[0]?.tagName, defaultStops: stops.length, list: stops.map(e => e.id || txt(e).slice(0, 8) || e.tagName)};
  skip.focus(); const sr = skip.getBoundingClientRect(); out.tab.skipFocus = {matchesFocus: skip.matches(':focus'), top: Math.round(sr.top), bottom: Math.round(sr.bottom), docHasFocus: document.hasFocus()};
  if (out.tab.skipFocus.matchesFocus) out.tab.skipVisibleOnFocus = sr.top >= 0 && sr.bottom <= innerHeight;
  else {   // 헤드리스는 문서에 초점이 없어 :focus가 안 맞는다(document.hasFocus() false) → 규칙을 직접 확인
    const rule = [...document.styleSheets].flatMap(sh => { try { return [...sh.cssRules]; } catch { return []; } }).find(r => r.selectorText === '.skip-link:focus');
    out.tab.skipFocus.rule = rule ? rule.style.cssText : null;
    out.tab.skipVisibleOnFocus = !!rule && parseFloat(rule.style.top) >= 0 && getComputedStyle(skip).position === 'fixed';
  }
  out.tab.skipText = txt(skip);
  skip.click(); await sleep(400);
  out.tab.focusAfterSkip = document.activeElement?.id || null;
  const pr = $('pitch').getBoundingClientRect(); out.tab.pitchInView = pr.top < innerHeight && pr.bottom > 0;
  out.tab.hash = location.hash;
  ok(out.tab.first === 'skip-board', '3 첫 Tab이 건너뛰기');
  ok(out.tab.focusAfterSkip === 'pitch' && out.tab.pitchInView, '3 건너뛰기 → 작전판 초점');
  const tabMax = 21 + ($('fullscreen') && !$('fullscreen').hidden ? 1 : 0);   // #38 AC: 전체 화면 단추가 늘면 조정(+1)
  ok(out.tab.defaultStops <= tabMax, `3 기본 Tab 정지 ${out.tab.defaultStops} > ${tabMax}`);
  ok(out.tab.skipVisibleOnFocus, '3 초점 받은 건너뛰기 링크가 보임');
  $('view-2d').focus(); $('view-2d').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true})); await sleep(300);
  out.tab.viewArrow = {focus: document.activeElement?.id, pressed3d: $('view-3d').getAttribute('aria-pressed'), t: +v.currentTime.toFixed(2)};
  $('view-3d').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true})); await sleep(300);
  out.tab.viewArrow.back2d = $('view-2d').getAttribute('aria-pressed') === 'true' && document.activeElement?.id === 'view-2d';
  ok(out.tab.viewArrow.focus === 'view-3d' && out.tab.viewArrow.pressed3d === 'true' && out.tab.viewArrow.back2d && Math.abs(out.tab.viewArrow.t - ARG.t) < .5, '3 2D/3D 방향키 전환(10초 이동 없음)');
  document.activeElement.blur(); scrollTo(0, 0); await sleep(200);

  // 1. 골키퍼 후보 모양(원 안 G), 낭독 요약 한 줄
  const gkLegend = document.querySelector('#team-legend .team-gk');
  const gkLive = document.querySelector('.field-layer .auto-marker.team-gk, #auto-layer .auto-marker.team-gk');
  const before = el => el ? getComputedStyle(el, '::before').content : null;
  out.gk = {legendBefore: before(gkLegend), liveFound: !!gkLive, liveBefore: before(gkLive), team1Before: before(document.querySelector('.field-layer .auto-marker.team-team1, #team-legend .team-team1'))};
  ok(out.gk.legendBefore === '"G"' && (!gkLive || out.gk.liveBefore === '"G"'), '1 골키퍼 G 표시');
  ok(out.gk.team1Before === 'none' || out.gk.team1Before === 'normal', '1 롤롤FC 원에는 G 없음');
  out.summary = {text: txt($('board-summary')), describedby: $('pitch').getAttribute('aria-describedby'), srOnly: $('board-summary').getBoundingClientRect().width <= 1};
  ok(/명/.test(out.summary.text) && out.summary.describedby === 'board-summary', '1 낭독 요약');

  // 5. 기록이 없을 때 작전 구상 안내
  $('tactics-mode').click(); await sleep(400);
  out.tactics = {notice: txt($('notice')), anchor: txt($('tactic-anchor')), createDisabled: $('create-tactic').disabled};
  ok(out.tactics.createDisabled && /수동 위치 기록/.test(out.tactics.notice) && !/만들기'를 누르/.test(out.tactics.notice) && /먼저 기록/.test(out.tactics.anchor), '5 작전 구상 안내');
  $('analysis-mode').click(); await sleep(300);

  // 2. 재생 상태 표시
  const ps = $('play-state'), vr = () => v.getBoundingClientRect();
  const psInfo = () => { const r = ps.getBoundingClientRect(), V = vr(); return {shown: vis(ps), text: txt(ps), font: parseFloat(getComputedStyle(ps).fontSize), onVideo: r.left >= V.left - 1 && r.top >= V.top - 1 && r.bottom <= V.bottom + 1, topAbs: Math.round(r.top + scrollY)}; };
  v.pause(); await sleep(200); out.playState = {paused1x: psInfo()};
  $('speed').value = '2'; $('speed').dispatchEvent(new Event('change')); await sleep(200); out.playState.paused2x = psInfo();
  await v.play().catch(() => {}); await sleep(400); out.playState.playing2x = psInfo();
  v.pause(); $('speed').value = '1'; $('speed').dispatchEvent(new Event('change')); await sleep(200);
  await v.play().catch(() => {}); await sleep(300); out.playState.playing1x = psInfo(); v.pause(); await sleep(200);
  out.playState.playBtnTopAbs = Math.round($('play').getBoundingClientRect().top + scrollY);
  const P = out.playState;
  ok(!P.paused1x.shown, '2 정지·1×에서는 숨김');
  ok(P.paused2x.shown && /2×/.test(P.paused2x.text) && P.playing2x.shown && /▶/.test(P.playing2x.text) && /2×/.test(P.playing2x.text) && P.playing1x.shown, '2 상태 글');
  ok(P.playing2x.font >= 14 && P.playing2x.onVideo, '2 14px 이상·영상 위');
  if (innerWidth < 600) ok(P.playing2x.topAbs < 844 || P.playBtnTopAbs < 844, '2 390 첫 화면 안 상태');

  // 6. '8 유지': 장면 열기·기록 시각 버튼·이전/다음 기록·타임라인 핀이 재생 상태를 바꾸지 않음
  $('manual-panel').open = true; await sleep(150);
  const place = async t => { $('time-input').value = t; $('seek').click(); await sleep(400); $('add-home').click(); const r = $('pitch').getBoundingClientRect(); $('pitch').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, clientX: r.left + r.width * .4, clientY: r.top + r.height * .5, pointerId: 1})); await sleep(300); };
  await place(ARG.t); await place(ARG.t + 10);
  $('time-input').value = ARG.t + 5; $('seek').click(); await sleep(300);
  $('scene-panel').open = true; $('scene-title').value = '점검 장면'; $('save-scene').click(); await sleep(400);
  // 기록이 생긴 뒤: 기록 없는 시각이면 '기록 있는 시각으로', 기록 시각이면 원래 문구(만들기 활성)
  await v.play().catch(() => {}); await sleep(200);
  $('tactics-mode').click(); await sleep(300); out.tacticsOtherTime = {notice: txt($('notice')), anchor: txt($('tactic-anchor')), createDisabled: $('create-tactic').disabled, pausedInTactics: v.paused}; $('analysis-mode').click(); await sleep(300);
  document.querySelector('#frame-list button')?.click(); await sleep(400);
  $('tactics-mode').click(); await sleep(300); out.tacticsWithRecord = {notice: txt($('notice')), createDisabled: $('create-tactic').disabled}; $('analysis-mode').click(); await sleep(300);
  ok(out.tacticsOtherTime.createDisabled && /기록이 있는 시각/.test(out.tacticsOtherTime.notice) && /기록이 있는 시각/.test(out.tacticsOtherTime.anchor), '5 다른 시각 기록 안내');
  ok(!out.tacticsWithRecord.createDisabled && /만들기/.test(out.tacticsWithRecord.notice), '5 기록 시각 원래 안내');
  const nav = {};
  const tryNav = async (name, act) => {
    $('time-input').value = ARG.t + 20; $('seek').click(); await sleep(300);
    await v.play().catch(() => {}); await sleep(300); const w = !v.paused; await act(); await sleep(500);
    const playing = { wasPlaying: w, playingAfter: !v.paused, t: +v.currentTime.toFixed(2) };
    v.pause(); await sleep(150); await act(); await sleep(400);
    nav[name] = {...playing, pausedStaysPaused: v.paused};
  };
  await tryNav('previousFrame', async () => $('previous-frame').click());
  await tryNav('frameList', async () => document.querySelector('#frame-list button')?.click());
  await tryNav('sceneOpen', async () => document.querySelector('#scene-list [data-scene]')?.click());
  await tryNav('timelinePin', async () => document.querySelector('.mtl-events button')?.click());
  out.nav = nav;
  for (const [k, r] of Object.entries(nav)) ok(r.wasPlaying && r.playingAfter && r.pausedStaysPaused, `6 ${k} 재생 유지`);
  ok(out.tacticsOtherTime.pausedInTactics, '6 작전 구상 진입은 멈춤');
  v.pause(); $('manual-panel').open = false; $('scene-panel').open = false; await sleep(200);

  // 지킬 것: 390 가로 넘침
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  ok(out.overflowX <= 0, '가로 넘침');
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
