// #38 수락 확인: 영상+미니맵 전체 화면. 세 진입 경로(앱 단추·영상 두 번 누르기·F), 가운데 아래 기본 자리, 끌어 옮기기·기억·되돌리기·화면 밖 금지,
// 컨트롤 띠 자리 비움, 방향키 이동(재생 단축키와 안 겹침), M 보이기/숨기기, 재생·탐색·배속·A–B, 작전판과 같은 내용, 나온 뒤 원래 자리.
// 새 임시 프로필(브라우저 저장소)에만 쓴다. 실제 사용자 자료에는 쓰지 않는다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue38_check.js --check-arg '{}' --widths 1440 --app-port 8791 --cdp-port 9241 --out <dir>
//   휴대폰: --mobile --widths 390 --height 844 (터치 끌기), 가로: --mobile --widths 844 --height 390. {"shot":true}면 전체 화면 상태로 끝낸다(화면 사진용)
(async () => {
  const ARG = __CHECK_ARG__ || {};
  const $ = id => document.getElementById(id), v = $('video'), wrap = v.parentElement;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const touch = matchMedia('(pointer:coarse)').matches;
  const key = (k, code, vk, extra = {}) => ({kind: 'key', key: k, code, vk, ...extra});
  const r1 = x => Math.round(x * 10) / 10;
  const out = {width: innerWidth, height: innerHeight, touch};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  try { localStorage.removeItem('lollolfc.minimap.v1'); } catch {}
  // headless Chrome은 요소 전체 화면을 거절한다('not granted'). 브라우저 쪽 전환만 대신한다: 신뢰된 입력(사용자 활성화)이 있을 때만 들어가고 fullscreenchange를 보낸다.
  // 실제 브라우저의 전체 화면·Esc는 사용자 확인(needs-user)에서 본다.
  let fake = null; out.stub = {realEnabled: document.fullscreenEnabled, calls: []};
  Object.defineProperty(document, 'fullscreenElement', {configurable: true, get: () => fake});
  const fire = () => document.dispatchEvent(new Event('fullscreenchange'));
  wrap.requestFullscreen = function () { const act = navigator.userActivation.isActive; out.stub.calls.push(act); if (!act) return Promise.reject(new TypeError('no user activation')); fake = wrap; fire(); return Promise.resolve(); };
  document.exitFullscreen = function () { fake = null; fire(); return Promise.resolve(); };
  const mm = window.__minimap;
  ok(!!mm && mm.supported, 'minimap api·전체 화면 지원');
  const seekApp = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(300); };
  await seekApp(46); v.pause();
  const SAFE = 88;
  const fsNow = () => document.fullscreenElement === wrap;
  const box = () => document.querySelector('.minimap');
  const R = el => { const r = el.getBoundingClientRect(); return {x: r1(r.left), y: r1(r.top), w: r1(r.width), h: r1(r.height), b: r1(r.bottom), rgt: r1(r.right)}; };
  const marks = () => [...document.querySelectorAll('#pitch .field-marker, #pitch .auto-marker')].filter(e => e.offsetParent).map(e => `${e.className}|${e.style.left}|${e.style.top}`).sort();
  const geomCheck = (tag) => {
    const r = R(box()), W = innerWidth, H = innerHeight;
    const g = {...r, vw: W, vh: H, inside: r.x >= 0 && r.y >= 0 && r.rgt <= W && r.b <= H, stripOverlapPx: Math.max(0, r.b - (H - SAFE)), widthRatio: +(r.w / W).toFixed(3)};
    ok(g.inside, tag + ' 화면 안'); const fb = document.querySelector('.fs-bar').getBoundingClientRect(); g.fsBarOverlap = !(r.b <= fb.top || r.y >= fb.bottom || r.rgt <= fb.left || r.x >= fb.right); ok(!g.fsBarOverlap, tag + ' 끝내기 도구와 안 겹침'); ok(g.stripOverlapPx === 0, tag + ' 컨트롤 띠 자리 비움');
    return g;
  };
  const ctl = () => [...document.querySelectorAll('button, select, input, a[href], summary, [role=button], [role=slider]')].filter(el => el.id !== 'video' && !el.closest('#tokens') && el.offsetParent && getComputedStyle(el).visibility !== 'hidden');
  out.default = {controlslist: v.getAttribute('controlslist'), fsBtn: !!$('fullscreen') && !$('fullscreen').hidden, minimapHidden: box().hidden, pitchInBoard: !!$('pitch').closest('.board-panel'), controls: ctl().length, overflowX: document.documentElement.scrollWidth - innerWidth};
  ok(/nofullscreen/.test(out.default.controlslist || ''), '영상 기본 전체 화면 단추 숨김');
  ok(out.default.minimapHidden && out.default.pitchInBoard, '일반 화면: 작전판 원래 자리');
  const boardMarks = marks();
  const tap = el => { const r = el.getBoundingClientRect(); return {kind: touch ? 'tap' : 'click', x: r.left + r.width / 2, y: r.top + r.height / 2, wait: 900}; };
  const stages = [
    // 경로 1: 앱 단추
    async () => { $('fullscreen').scrollIntoView({block: 'center'}); await sleep(200); return {__input: [tap($('fullscreen'))]}; },
    async () => {
      await sleep(400);
      out.enterButton = {fs: fsNow(), pitchInMinimap: !!$('pitch').closest('.minimap'), btnPressed: $('fullscreen').getAttribute('aria-pressed'), fsBar: !document.querySelector('.fs-bar').hidden};
      ok(out.enterButton.fs && out.enterButton.pitchInMinimap, '단추로 전체 화면 + 미니맵');
      const g = out.defaultPlace = geomCheck('기본 자리');
      ok(Math.abs(g.x + g.w / 2 - g.vw / 2) <= 2, '가운데'); ok(Math.abs(g.b - (g.vh - SAFE)) <= 2, '아래(띠 바로 위)');
      // 같은 내용: 전체 화면 직후 표식 = 일반 화면 표식(같은 노드)
      await sleep(300); const m = marks();
      out.sameContent = {board: boardMarks.length, minimap: m.length, equal: JSON.stringify(m) === JSON.stringify(boardMarks)};
      ok(out.sameContent.equal, '작전판과 같은 내용');
      // 재생과 동기: 1초 재생 뒤 시각·표식이 움직인다
      const t0 = v.currentTime; await v.play().catch(() => {}); await sleep(1200); v.pause(); await sleep(400);
      out.playSync = {advanced: r1(v.currentTime - t0), marksChanged: JSON.stringify(marks()) !== JSON.stringify(m)};
      ok(out.playSync.advanced > 0.5 && out.playSync.marksChanged, '재생과 미니맵 동기');
      // 끌어 옮기기(위 띠)
      const bar = box().querySelector('.mm-grip').getBoundingClientRect(), x = bar.left + Math.min(20, bar.width / 2), y = bar.top + bar.height / 2;
      out.dragFrom = [r1(x), r1(y)];
      return {__input: [{kind: touch ? 'touchdrag' : 'drag', x, y, x2: x - innerWidth * 0.25, y2: y - innerHeight * 0.3, steps: 10, wait: 500}]};
    },
    async () => {
      const g = out.dragged = geomCheck('끈 뒤');
      out.dragged.dx = r1(g.x - out.defaultPlace.x); out.dragged.dy = r1(g.y - out.defaultPlace.y);
      const topSafe = (() => { const b = document.querySelector('.fs-bar').getBoundingClientRect(); return b.bottom + 6; })();
      const ex = Math.max(8, out.defaultPlace.x - innerWidth * 0.25), ey = Math.max(topSafe, out.defaultPlace.y - innerHeight * 0.3);   // 가장자리에서 멈춤 반영
      out.dragged.expect = [r1(ex), r1(ey)];
      ok(Math.abs(g.x - ex) < 6 && Math.abs(g.y - ey) < 6, '끌어 옮김');
      out.stored = localStorage.getItem('lollolfc.minimap.v1');
      // 화면 밖으로 끌기 → 가장자리에서 멈춤
      const bar = box().querySelector('.mm-grip').getBoundingClientRect(), x = bar.left + Math.min(20, bar.width / 2), y = bar.top + bar.height / 2;
      return {__input: [{kind: touch ? 'touchdrag' : 'drag', x, y, x2: -200, y2: innerHeight + 300, steps: 8, wait: 500}]};
    },
    async () => {
      out.offscreenDrag = geomCheck('화면 밖으로 끈 뒤');
      ok(out.offscreenDrag.x === 8 && out.offscreenDrag.b === out.offscreenDrag.vh - SAFE, '가장자리에서 멈춤');
      // 다시 원하는 자리로(왼쪽 위 근처) 옮겨 둔다
      const bar = box().querySelector('.mm-grip').getBoundingClientRect(), x = bar.left + Math.min(20, bar.width / 2), y = bar.top + bar.height / 2;
      return {__input: [{kind: touch ? 'touchdrag' : 'drag', x, y, x2: x + 60, y2: 40, steps: 8, wait: 500}]};
    },
    // 경로 3 나가기: F
    async () => { out.beforeExit = geomCheck('나가기 전'); document.activeElement?.blur?.(); return {__input: [key('f', 'KeyF', 70, {text: 'f', wait: 900})]}; },
    async () => {
      await sleep(300);
      out.exitF = {fs: fsNow(), pitchInBoard: !!$('pitch').closest('.board-panel'), minimapHidden: box().hidden, fsBarHidden: document.querySelector('.fs-bar').hidden, btnText: $('fullscreen').textContent};
      ok(!out.exitF.fs && out.exitF.pitchInBoard && out.exitF.minimapHidden, 'F로 나옴·작전판 원래 자리');
      // 경로 2: 영상 두 번 누르기(터치 화면은 F 키로 대신)
      if (touch) return {__input: [key('f', 'KeyF', 70, {text: 'f', wait: 900})]};
      v.scrollIntoView({block: 'center'}); await sleep(200);
      const r = v.getBoundingClientRect();
      return {__input: [{kind: 'dblclick', x: r.left + r.width * 0.3, y: r.top + r.height * 0.4, wait: 900}]};
    },
    async () => {
      await sleep(300);
      out.enterDbl = {fs: fsNow(), via: touch ? 'F' : 'dblclick'};
      ok(out.enterDbl.fs, '두 번 누르기(또는 F)로 전체 화면');
      const g = out.remembered = geomCheck('다시 들어감');
      ok(Math.abs(g.x - out.beforeExit.x) < 3 && Math.abs(g.y - out.beforeExit.y) < 3, '옮긴 자리 기억');
      return {__input: [tap(box().querySelector('[data-act=reset]'))]};
    },
    async () => {
      const g = out.reset = geomCheck('되돌리기');
      ok(Math.abs(g.x - out.defaultPlace.x) < 3 && Math.abs(g.y - out.defaultPlace.y) < 3, '가운데 아래로 되돌림');
      // 크기 단추: 보통 → 크게
      const before = g.w; box().querySelector('[data-act=size]').click(); await sleep(250);
      out.size = {before, after: R(box()).w, label: box().querySelector('[data-act=size]').textContent};
      ok(out.size.after > before, '크기 키움');
      geomCheck('크게');
      box().querySelector('[data-act=size]').click(); box().querySelector('[data-act=size]').click(); await sleep(250);   // 작게 → 보통
      box().querySelector('[data-act=reset]').click(); await sleep(250);
      // 키보드: 미니맵 틀에 초점 → 방향키는 옮기기(영상 시각 그대로)
      box().focus(); out.focusOnBox = document.activeElement === box();
      out.kbT0 = v.currentTime; out.kbStart = R(box());
      return {__input: [key('ArrowLeft', 'ArrowLeft', 37), key('ArrowLeft', 'ArrowLeft', 37), key('ArrowUp', 'ArrowUp', 38, {modifiers: 8, wait: 300})]};
    },
    async () => {
      const r = R(box());
      out.keyboard = {dx: r1(r.x - out.kbStart.x), dy: r1(r.y - out.kbStart.y), timeMoved: r1(v.currentTime - out.kbT0)};
      const topSafe = document.querySelector('.fs-bar').getBoundingClientRect().bottom + 6, ey = r1(Math.max(topSafe, out.kbStart.y - 64) - out.kbStart.y);   // 위 도구 아래에서 멈춤 반영
      out.keyboard.expectDy = ey;
      ok(out.keyboard.dx === -32 && Math.abs(out.keyboard.dy - ey) <= 0.2 && out.keyboard.timeMoved === 0, '방향키로 옮기기(재생 단축키와 안 겹침)');
      // 초점이 미니맵 밖이면 ←/→는 그대로 10초 이동, [ ]는 A–B
      box().blur(); document.body.focus?.(); out.seekT0 = v.currentTime;
      return {__input: [key('ArrowRight', 'ArrowRight', 39, {wait: 600})]};
    },
    async () => {
      out.seekKey = r1(v.currentTime - out.seekT0);
      ok(Math.abs(out.seekKey - 10) < 0.2, '전체 화면에서 → 10초 이동');
      v.playbackRate = 2; await sleep(100); out.rate = v.playbackRate; v.playbackRate = 1;
      return {__input: [key('[', 'BracketLeft', 219, {text: '[', wait: 200})]};
    },
    async () => { await seekApp(v.currentTime + 4); return {__input: [key(']', 'BracketRight', 221, {text: ']', wait: 400})]}; },
    async () => {
      out.ab = {status: ($('ab-status')?.textContent || '').trim(), loop: $('ab-toggle')?.getAttribute('aria-pressed'), fs: fsNow()};
      ok(out.ab.loop === 'true' && out.ab.fs, '전체 화면에서 A–B 반복');
      $('ab-clear')?.click();
      // M: 숨기기 → 보이기
      return {__input: [key('m', 'KeyM', 77, {text: 'm', wait: 300})]};
    },
    async () => {
      out.mHide = {hidden: box().hidden, btn: document.querySelector('.fs-bar [data-act=mm]').textContent};
      ok(out.mHide.hidden, 'M으로 숨김');
      return {__input: [tap(document.querySelector('.fs-bar [data-act=mm]'))]};
    },
    async () => {
      out.mShow = {hidden: box().hidden};
      ok(!out.mShow.hidden, '단추로 다시 보임');
      if (ARG.shot) return out;
      // 나오기: 전체 화면 도구의 '끝내기' 단추(Esc는 브라우저가 처리 → 사용자 확인)
      return {__input: [tap(document.querySelector('.fs-bar [data-act=exit]'))]};
    },
    async () => {
      await sleep(300); out.exitBtn = {fs: fsNow()}; ok(!fsNow(), '끝내기 단추로 나옴');
      out.after = {pitchInBoard: !!$('pitch').closest('.board-panel'), controls: ctl().length, overflowX: document.documentElement.scrollWidth - innerWidth, marksEqualBoard: null};
      ok(out.after.pitchInBoard && out.after.overflowX <= 0, '나온 뒤 원래 화면');
      out.fails = fails; out.pass = !fails.length;
      return out;
    },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { const r = await stages[i++](); if (r === out) { out.fails = fails; out.pass = !fails.length; } return r; } catch (e) { out.error = String(e) + ' @stage ' + (i - 1); out.fails = fails; return out; } };
  return window.__checkContinue();
})()
