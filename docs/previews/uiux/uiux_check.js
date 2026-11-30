// #27 UI·UX 마찰 점검(측정 전용, 앱 코드 변경 없음).
// __CHECK_ARG__ = {scenario:'main'|'ball'|'select', q:1|3, t:초, cases?:[{name,t}]}
// main: 첫 실행 안내·쿼터 전환·재생/이동/배속/A–B·배치·겹침·터치 크기·이름·Tab 순서(신뢰 Tab 키)·단축키 노출
// ball: 공 추적(실험) 켜고 obs/est/unknown 구분, 팀 색 마커 모양
// select: 수동 선수 1명 배치(신뢰 클릭) 후 선택 강조가 영상·작전판 양쪽에 보이는지, '1Q 00:30 보기' 버튼 동작
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const R = el => { if (!el) return null; const r = el.getBoundingClientRect(); return {x: Math.round(r.left), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height), b: Math.round(r.bottom + scrollY), r: Math.round(r.right)}; };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const label = el => el.id ? '#' + el.id : (el.tagName.toLowerCase() + ':' + (el.getAttribute('aria-label') || el.textContent || el.title || '').trim().slice(0, 24));
  const out = {scenario: ARG.scenario, q: ARG.q, t: ARG.t, width: innerWidth, height: innerHeight};
  // 1) 첫 실행: 로드 직후 문구(새 프로필 = 저장 자료 없음)
  out.firstRun = {notice: $('notice').textContent, saveState: $('save-state').textContent, loading: !$('video-loading').hidden && $('video-loading').textContent,
    pitchEmpty: vis($('pitch-empty')) && $('pitch-empty').innerText, autoStatus: $('auto-status').textContent};
  const t0 = performance.now();
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  out.firstRun.readyMs = Math.round(performance.now() - t0);
  out.firstRun.afterReady = {notice: $('notice').textContent, saveState: $('save-state').textContent, quarter: $('quarter').value, t: +v.currentTime.toFixed(2), autoBanner: $('auto-banner').textContent, autoStatus: $('auto-status').textContent};
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  const seekApp = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(250); };
  const switchQ = async q => { const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(q + 'Q')); if (sel.value === opt.value) return 0; const src0 = v.currentSrc, s = performance.now(); sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 2, 'quarter ' + q); await sleep(300); return Math.round(performance.now() - s); };
  const state = () => ({t: +v.currentTime.toFixed(3), paused: v.paused, rate: v.playbackRate, playText: $('play').textContent, clock: $('clock').textContent, timeInput: $('time-input').value, speedSel: $('speed').value, ab: $('ab-status').textContent, abPressed: $('ab-toggle').getAttribute('aria-pressed'), notice: $('notice').textContent});
  const layout = () => {
    const vp = $('video'), pitch = $('pitch'), H = innerHeight;
    const L = {video: R(vp), videoPanel: R(document.querySelector('.video-panel')), transport: R(document.querySelector('.transport')), pitch: R(pitch), boardPanel: R(document.querySelector('.board-panel')),
      play: R($('play')), clock: R($('clock')), timeline: R($('timeline')), abStatus: R($('ab-status')), notice: R($('notice')), saveState: R($('save-state')), autoBanner: R($('auto-banner')),
      positionLegend: R(document.querySelector('.position-legend')), teamLegend: R($('team-legend')), autoTools: R(document.querySelector('.auto-tools')), shortcutHelp: R(document.querySelector('.shortcut-help')), header: R(document.querySelector('.app-header')), pageHeight: document.documentElement.scrollHeight};
    L.sideBySide = L.pitch.x >= L.video.r - 2 && Math.abs(L.pitch.y - L.video.y) < L.video.h;
    L.gapVideoBottomToPitchTop = L.pitch.y - L.video.b;
    L.videoCenterToPitchCenterY = Math.round((L.pitch.y + L.pitch.h / 2) - (L.video.y + L.video.h / 2));
    L.spanVideoTopToPitchBottom = L.pitch.b - L.video.y;
    for (const h of [H, 844]) L['bothVisibleAtTop_h' + h] = L.video.b <= h && L.pitch.b <= h;
    for (const h of [H, 844]) L['bothFitAnyScroll_h' + h] = Math.max(L.pitch.b, L.video.b) - Math.min(L.pitch.y, L.video.y) <= h;
    L.legendItems = document.querySelectorAll('.position-legend > span').length;
    L.teamLegendItemsVisible = [...document.querySelectorAll('#team-legend > span')].filter(vis).length;
    L.boardHelpChars = document.querySelector('.board-help').textContent.length;
    return L;
  };
  if (ARG.scenario === 'main') {
    // 쿼터 전환: 다른 배속을 걸고 바꾼 뒤 위치·배속·안내를 본다
    $('speed').value = '1.5'; $('speed').dispatchEvent(new Event('change'));
    const other = ARG.q === 1 ? 2 : 1;
    out.quarterSwitch = {first: {to: other, ms: await switchQ(other), state: state()}};
    out.quarterSwitch.second = {to: ARG.q, ms: await switchQ(ARG.q), state: state(), loadingVisible: !$('video-loading').hidden};
    $('speed').value = '1'; $('speed').dispatchEvent(new Event('change'));
    await seekApp(ARG.t);
    // 재생 → 단계 이동이 재생을 멈추는지
    const tr = {};
    await v.play().catch(e => tr.playErr = e.message); await sleep(800); tr.playing = state();
    $('forward').click(); await sleep(300); tr.afterForward05 = state();
    await v.play(); await sleep(400); $('forward-small').click(); await sleep(300); tr.afterForward004 = state();
    await v.play(); await sleep(400); $('timeline').value = ARG.t + 20; $('timeline').dispatchEvent(new Event('input')); await sleep(400); tr.afterTimelineDrag = state();
    await seekApp(ARG.t); tr.afterSeekInput = state();
    $('back-small').click(); await sleep(250); tr.afterBack004 = state();
    $('back').click(); await sleep(250); tr.afterBack05 = state();
    $('speed').value = '0.5'; $('speed').dispatchEvent(new Event('change')); await sleep(100);
    tr.speedVisibleOnlyInSelect = ![...document.querySelectorAll('body *:not(option):not(select)')].some(e => e.children.length === 0 && /0\.5×/.test(e.textContent) && vis(e));
    tr.speedRate = v.playbackRate;
    $('speed').value = '1'; $('speed').dispatchEvent(new Event('change'));
    // A–B
    await seekApp(ARG.t); $('ab-set-a').click(); await seekApp(ARG.t + 15); $('ab-set-b').click(); $('ab-toggle').click(); await sleep(150);
    tr.abOn = state(); tr.abMarksOnTimeline = document.querySelectorAll('.timeline-label *:not(input)').length;
    tr.abStatusFont = getComputedStyle($('ab-status')).fontSize;
    await seekApp(ARG.t + 5); tr.abAfterSeekInside = state();
    out.transport = tr;
    out.pausedIndicator = {playButtonText: $('play').textContent, nativeControls: v.controls, anyPausedBadge: !!document.querySelector('[class*=paused],[id*=paused]')};
    out.clockFormats = {clock: $('clock').textContent, timeInput: $('time-input').value, duration: $('duration').textContent, timeInputLabel: $('time-input').closest('label').textContent.trim()};
    // 배치
    scrollTo(0, 0); await sleep(100);
    out.layout = layout();
    // 가로 넘침
    const cw = document.documentElement.clientWidth;
    out.overflow = {scrollWidth: document.documentElement.scrollWidth, clientWidth: cw, bodyScrollWidth: document.body.scrollWidth,
      offenders: [...document.querySelectorAll('body *')].filter(e => vis(e) && e.getBoundingClientRect().right > cw + 1).slice(0, 12).map(e => ({el: label(e), right: Math.round(e.getBoundingClientRect().right)}))};
    // 터치 크기
    const ia = [...document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, video, [tabindex]:not([tabindex="-1"])')].filter(vis);
    const tg = ia.map(e => { const r = e.getBoundingClientRect(); const lab = e.closest('label'); const lr = lab ? lab.getBoundingClientRect() : r; return {el: label(e), type: e.type || e.tagName.toLowerCase(), w: Math.round(r.width), h: Math.round(r.height), lw: Math.round(lr.width), lh: Math.round(lr.height), disabled: !!e.disabled}; });
    const small = (x, n, eff) => (eff ? Math.min(x.lw, x.w) < n && x.lh < n || x.lw < n : x.w < n || x.h < n);
    out.targets = {total: tg.length, under44: tg.filter(x => x.w < 44 || x.h < 44).length, under24: tg.filter(x => x.w < 24 || x.h < 24).length,
      under44_withLabelArea: tg.filter(x => x.lw < 44 || x.lh < 44).length, under24_withLabelArea: tg.filter(x => x.lw < 24 || x.lh < 24).length,
      worst: tg.filter(x => x.w < 24 || x.h < 24).sort((a, b) => a.w * a.h - b.w * b.h).slice(0, 15),
      heightHist: Object.fromEntries([[0, 24], [24, 32], [32, 44], [44, 999]].map(([a, b]) => [a + '-' + b, tg.filter(x => x.h >= a && x.h < b).length])), coarseRuleNote: 'Emulation mobile:false → @media(pointer:coarse) 44px 규칙 미적용 상태 측정'};
    // 접근 이름
    const name = e => (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') && document.getElementById(e.getAttribute('aria-labelledby'))?.textContent) || [...(e.labels || [])].map(l => l.textContent).join(' ') || (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.tagName) ? '' : e.textContent) || e.title || '').trim();
    out.names = {noName: ia.filter(e => !name(e)).map(label), symbolOnly: ia.filter(e => /^[\s+\-−←→↑↓~0-9A-B.초]*$/.test(name(e)) && name(e).length <= 6).map(e => label(e) + '=' + name(e)).slice(0, 20),
      checkboxInputsUnder24: tg.filter(x => x.type === 'checkbox').map(x => x.el + ' ' + x.w + '×' + x.h + ' label ' + x.lw + '×' + x.lh)};
    // 계산된 Tab 순서
    const foc = [...document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, video[controls], [tabindex]')].filter(e => vis(e) && !e.disabled && e.tabIndex >= 0);
    const ordered = [...foc.filter(e => e.tabIndex > 0).sort((a, b) => a.tabIndex - b.tabIndex), ...foc.filter(e => e.tabIndex === 0)];
    out.tabComputed = {total: ordered.length, positiveTabindex: foc.filter(e => e.tabIndex > 0).length,
      first40: ordered.slice(0, 40).map((e, i) => { const r = R(e); return i + 1 + ' ' + label(e) + ' @' + r.x + ',' + r.y; }),
      indexOfPlay: ordered.indexOf($('play')) + 1, indexOfFirstToken: ordered.findIndex(e => e.classList.contains('token')) + 1, indexOfFirstBoardControl: ordered.indexOf($('view-2d')) + 1, indexOfAddHome: ordered.indexOf($('add-home')) + 1,
      backJumps: ordered.slice(1).map((e, i) => [ordered[i], e]).filter(([a, b]) => R(b).y < R(a).y - 150).slice(0, 10).map(([a, b]) => label(a) + '(y' + R(a).y + ')→' + label(b) + '(y' + R(b).y + ')')};
    // 단축키 노출
    const sh = document.querySelector('.shortcut-help');
    out.shortcuts = {text: sh.textContent, y: R(sh).y, inFirstViewport: R(sh).y < innerHeight, ariaKeyshortcuts: document.querySelectorAll('[aria-keyshortcuts]').length,
      playTitle: $('play').title, backTitle: $('back').title, buttonsVsKeys: '버튼 ±0.5초, 키 ←/→ ±10초', anyKbdOrHelpButton: !!document.querySelector('kbd,[id*=help],[id*=shortcut]')};
    out.status = {saveState: $('save-state').textContent, saveStateRect: R($('save-state')), saveStateFont: getComputedStyle($('save-state')).fontSize, notice: $('notice').textContent, autoStatus: $('auto-status').textContent.slice(0, 200), autoStatusLen: $('auto-status').textContent.length, autoBanner: $('auto-banner').textContent.slice(0, 200), boardStatus: $('board-status').textContent, fieldStatus: $('field-status').textContent.slice(0, 200)};
    // 신뢰 Tab 40회: focusin 기록
    const log = [];
    document.addEventListener('focusin', e => { const el = e.target, s = getComputedStyle(el); log.push({el: label(el), fv: el.matches(':focus-visible'), outline: s.outlineStyle + ' ' + s.outlineWidth + ' ' + s.outlineColor, y: Math.round(el.getBoundingClientRect().top + scrollY)}); });
    document.activeElement?.blur(); scrollTo(0, 0);
    window.__checkContinue = async () => {
      await sleep(200);
      out.tabTrusted = {count: log.length, noRing: log.filter(x => !x.fv || x.outline.startsWith('none')).map(x => x.el), list: log.map((x, i) => i + 1 + ' ' + x.el + (x.fv ? '' : ' [no focus-visible]') + ' ' + x.outline + ' y' + x.y)};
      // 스크린샷용: 맨 위로, 초점은 마지막 Tab 위치 유지
      scrollTo(0, 0);
      return out;
    };
    return {__input: Array.from({length: 40}, () => ({kind: 'key', key: 'Tab', code: 'Tab', vk: 9, wait: 60}))};
  }
  if (ARG.scenario === 'ball') {
    if (ARG.q !== 1) await switchQ(ARG.q);
    out.before = {fieldEnabled: $('field-enabled').checked, balltrack: $('field-balltrack').checked, legendVisible: [...document.querySelectorAll('.ball-track-legend')].filter(vis).length};
    $('field-balltrack').click(); await sleep(300);
    out.after = {fieldEnabled: $('field-enabled').checked, balltrack: $('field-balltrack').checked, legendVisible: [...document.querySelectorAll('.ball-track-legend')].filter(vis).length};
    out.cases = [];
    for (const c of ARG.cases) {
      await seekApp(c.t); await sleep(900); await seekApp(c.t); await sleep(400);
      const layer = document.querySelector('.field-layer'), ball = layer?.querySelector('.auto-marker.ball'), note = layer?.querySelector('.ball-unknown-note'), range = layer?.querySelector('.ball-range');
      const cs = ball && getComputedStyle(ball);
      const persons = [...(layer?.querySelectorAll('.auto-marker.person') || [])];
      const byTeam = {}; for (const p of persons) { const k = [...p.classList].find(c => c.startsWith('team-') && c !== 'team-manual') || '?'; if (!byTeam[k]) { const s = getComputedStyle(p); byTeam[k] = {n: 0, w: Math.round(p.getBoundingClientRect().width), radius: s.borderRadius, borderStyle: s.borderStyle, borderW: s.borderWidth, bg: s.backgroundColor, border: s.borderColor, transform: s.transform}; } byTeam[k].n++; }
      out.cases.push({name: c.name, t: c.t, state: ball ? (ball.classList.contains('ball-est') ? 'est' : 'obs') : (note ? 'unknown' : 'none'),
        ball: ball && {cls: ball.className, w: Math.round(ball.getBoundingClientRect().width), bg: cs.backgroundColor, borderStyle: cs.borderStyle, borderColor: cs.borderColor, shadow: cs.boxShadow, title: ball.title},
        range: range && R(range), note: note && {text: note.textContent, rect: R(note), font: getComputedStyle(note).fontSize}, layerAriaHidden: layer?.getAttribute('aria-hidden'),
        fieldStatus: $('field-status').textContent.slice(0, 160), personMarkers: persons.length, byTeam});
    }
    // 스크린샷: 마지막 사례 상태로 남김. 판 위치
    out.layout = layout();
    out.teamLegend = {visible: vis($('team-legend')), rect: R($('team-legend')), items: [...document.querySelectorAll('#team-legend > span')].filter(vis).map(s => s.textContent.trim())};
    scrollTo(0, 0);
    return out;
  }
  if (ARG.scenario === 'select') {
    if (ARG.q !== 1) await switchQ(ARG.q);
    await seekApp(ARG.t);
    $('number').value = '7'; $('add-home').click(); await sleep(100);
    const pr = $('pitch').getBoundingClientRect();
    $('pitch').scrollIntoView({block: 'center'}); await sleep(200);
    const pr2 = $('pitch').getBoundingClientRect();
    out.addTool = {notice: $('notice').textContent, cancelVisible: vis($('cancel-tool'))};
    window.__checkContinue = async () => {
      await sleep(300);
      const tok = document.querySelector('#tokens .token');
      out.afterPlace = {tokens: document.querySelectorAll('#tokens .token').length, tokenRect: R(tok), pressed: tok?.getAttribute('aria-pressed'), selectionLabel: $('selection-label').textContent, rosterPressed: [...$('roster').querySelectorAll('button')].map(b => b.textContent + ':' + b.getAttribute('aria-pressed')),
        notice: $('notice').textContent, videoWrapChildren: [...document.querySelector('.video-wrap').children].map(e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.className ? '.' + e.className : '') + (e.hidden ? '[hidden]' : '')),
        rosterRect: R($('roster')), selectionLabelRect: R($('selection-label')), pitchRect: R($('pitch')), nudgeRect: R(document.querySelector('.nudge-controls'))};
      const ap = $('auto-layer'), m = ap.querySelector('.auto-marker.person');
      out.autoMarkers = {count: ap.querySelectorAll('.auto-marker').length, pointerEvents: getComputedStyle(ap).pointerEvents, fieldLayerPresent: !!document.querySelector('.field-layer')};
      if (m) { const r = m.getBoundingClientRect(); out.autoMarkers.hitAtMarker = label(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); out.autoMarkers.markerTitle = m.title; }
      // '1Q 00:30 보기' 버튼: 현재 쿼터와 무관하게 1Q로 가는지
      const before = $('quarter').value; $('example').click(); await sleep(1500);
      out.exampleButton = {text: $('example').textContent, quarterBefore: before, quarterAfter: $('quarter').value};
      if (before !== $('quarter').value) await switchQ(+before);
      await seekApp(ARG.t); // 스크린샷용: 원래 쿼터·시각으로 돌아와 토큰을 다시 신뢰 클릭으로 선택
      $('pitch').scrollIntoView({block: 'center'}); await sleep(200);
      const tok2 = document.querySelector('#tokens .token');
      window.__checkContinue = async () => {
        await sleep(300);
        const t3 = document.querySelector('#tokens .token');
        out.final = {tokens: document.querySelectorAll('#tokens .token').length, pressed: t3?.getAttribute('aria-pressed'), selectionLabel: $('selection-label').textContent, outline: t3 && getComputedStyle(t3).outline, scrollY: Math.round(scrollY),
          videoInViewport: (() => { const r = v.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; })(), selectionLabelInViewport: (() => { const r = $('selection-label').getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; })()};
        return out;
      };
      if (!tok2) return out;
      const tr2 = tok2.getBoundingClientRect();
      return {__input: [{kind: 'click', x: Math.round(tr2.left + tr2.width / 2), y: Math.round(tr2.top + tr2.height / 2), wait: 400}]};
    };
    return {__input: [{kind: 'click', x: Math.round(pr2.left + pr2.width * 0.4), y: Math.round(pr2.top + pr2.height * 0.5), wait: 400}]};
  }
  return out;
})()
