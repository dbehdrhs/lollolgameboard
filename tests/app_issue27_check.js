// #27 1차(P0 2·P1 4) 수락 기준 확인. 폭마다 같은 브라우저 프로필로 차례로 돈다(appcheck): 둘째 폭의 첫 화면이 첫째 폭에서 저장한 쿼터·시각으로 열리는지(P0-2) 본다.
// __CHECK_ARG__ = {q: 3, t: 150, endQ: 1, endT: 155}
// 단계형: {__input:[...]}로 신뢰 클릭(수동 배치)을 보낸다.
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const R = el => { if (!el) return null; const r = el.getBoundingClientRect(); return {x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), b: Math.round(r.bottom), r: Math.round(r.right)}; };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const out = {width: innerWidth, height: innerHeight, coarse: matchMedia('(pointer:coarse)').matches};
  // P0-2: 첫 화면(새로고침 = 이 폭 시작) 쿼터·시각, 저장된 위치
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  await sleep(600);
  out.start = {quarter: +$('quarter').value, t: +v.currentTime.toFixed(2), stored: (() => { try { return JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1:pos')); } catch { return 'error'; } })()};
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  const seekApp = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(250); };
  const switchQ = async q => { const sel = $('quarter'); const opt = [...sel.options].find(o => o.textContent.trim().startsWith(q + 'Q')); if (sel.value === opt.value) return; const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q' + q); await sleep(500); };

  const stages = [
    async () => {
      await switchQ(ARG.q); await seekApp(ARG.t);
      // P1-4: 재생 중 모든 이동은 재생 유지, 정지 중은 정지 유지
      const moves = [['back-small', 'click'], ['forward-small', 'click'], ['back', 'click'], ['forward', 'click'], ['back-10', 'click'], ['forward-10', 'click'], ['timeline', 'drag'], ['seek', 'input']];
      const run = async playing => {
        const r = {};
        for (const [id, how] of moves) {
          await seekApp(ARG.t + 20);
          if (playing) { await v.play(); await sleep(300); } else { v.pause(); await sleep(150); }
          const t0 = v.currentTime;
          if (how === 'drag') { const tr = document.querySelector('.mtl-track').getBoundingClientRect(), w = window.__timeline.window(), x = tr.left + (ARG.t + 40 - w.start) / (w.end - w.start) * tr.width; for (const type of ['pointerdown', 'pointerup']) $('timeline').dispatchEvent(new PointerEvent(type, {bubbles: true, clientX: x, clientY: tr.top + 10, pointerId: 1, button: 0, pointerType: 'mouse'})); }   // #33: 경기 타임라인 막대 누르기
          else if (how === 'input') { $('time-input').value = ARG.t + 30; $('seek').click(); }
          else $(id).click();
          await sleep(500);
          r[id] = {paused: v.paused, dt: +(v.currentTime - t0).toFixed(2)};
        }
        v.pause(); return r;
      };
      out.p14 = {playing: await run(true), paused: await run(false),
        keyshortcuts: [...document.querySelectorAll('[aria-keyshortcuts]')].map(e => e.id + '=' + e.getAttribute('aria-keyshortcuts')),
        hint: vis($('transport-shortcuts')) ? $('transport-shortcuts').textContent.trim() : null,
        hintNearPlay: (() => { const a = R($('transport-shortcuts')), b = R($('play')); return a && b ? a.y - b.b : null; })()};
      // P0-1: 수동 배치(신뢰 클릭) 준비
      await seekApp(ARG.t); $('number').value = '7'; $('add-home').click(); await sleep(150);
      $('pitch').scrollIntoView({block: 'center'}); await sleep(250);
      const pr = $('pitch').getBoundingClientRect();
      out.p01 = {fieldOn: $('pitch').classList.contains('field-on')};
      return [{kind: 'click', x: pr.left + pr.width * 0.42, y: pr.top + pr.height * 0.55, wait: 600}];
    },
    async () => {
      const tok = [...document.querySelectorAll('#tokens .token')];
      out.p01 = {...out.p01, notice: $('notice').textContent, tokens: tok.map(t => ({text: t.textContent, rect: R(t), visible: vis(t)})), fieldOnAfter: $('pitch').classList.contains('field-on')};
      // 토큰이 자동 마커보다 위에 있어 눌리는지(elementFromPoint)
      const t0 = tok[0];
      if (t0) { const r = t0.getBoundingClientRect(); const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); out.p01.topmost = hit === t0 || t0.contains(hit); }
      // P1-5: 범례(판 바로 아래 하나, 켜진 층만)
      const lg = $('board-legend');
      const items = () => [...lg.querySelectorAll('.position-legend > span, .team-legend > span')].filter(vis).map(e => e.textContent.trim().slice(0, 18));
      out.p15 = {open: lg.open, gapBelowPitch: R(lg).y - R($('pitch')).b, legendsOutside: document.querySelectorAll('.position-legend, .team-legend').length - lg.querySelectorAll('.position-legend, .team-legend').length};
      if (!lg.open) { lg.open = true; await sleep(100); }
      out.p15.itemsFieldOn = items();
      $('field-balltrack').click(); await sleep(300); out.p15.itemsBallTrackOn = items(); $('field-balltrack').click(); await sleep(200);
      // P1-3: 비교 배치(영상·작전판이 한 화면 안에 함께)
      window.scrollTo(0, 0); await sleep(200);
      const V = R(v), P = R($('pitch'));
      const span = Math.max(V.b, P.b) - Math.min(V.y, P.y);
      out.p13 = {video: V, pitch: P, spanTopToBottom: span, fitsHeight: span <= innerHeight, sideBySide: P.x >= V.r - 2, overflowX: document.documentElement.scrollWidth - innerWidth};
      // 실제로 한 스크롤 위치에서 둘 다 화면 안에 들어오는지
      window.scrollTo(0, Math.max(0, Math.min(V.y, P.y) + scrollY - 4)); await sleep(200);
      const V2 = R(v), P2 = R($('pitch'));
      out.p13.bothInViewport = V2.y >= 0 && P2.y >= 0 && V2.b <= innerHeight && P2.b <= innerHeight;
      window.scrollTo(0, 0);
      // P1-6: 조작 요소 클릭 영역(체크박스·라디오는 라벨 포함). 2회차부터 세부 이동·표시 레이어는 접혀 있으므로 펼친 뒤 잰다
      for (const id of ['fine-seek', 'layer-panel']) if ($(id)) $(id).open = true;
      await sleep(150);
      const ctl = [...document.querySelectorAll('button, select, input, a[href], summary, [role=button]')].filter(vis);
      const area = el => { const lab = (el.type === 'checkbox' || el.type === 'radio') && el.closest('label'); return R(lab || el); };
      const small = ctl.map(el => ({id: el.id || el.tagName.toLowerCase() + ':' + (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 16), a: area(el)})).filter(x => x.a.w < 24 || x.a.h < 24);
      const main = ['play', 'back', 'forward', 'back-small', 'forward-small', 'back-10', 'forward-10', 'seek', 'quarter', 'speed', 'ab-toggle', 'ab-clear',   // #33: A·B 지정 버튼 없음
        'field-balltrack', 'auto-enabled', 'auto-team', 'field-speed'];
      const mainH = Object.fromEntries(main.map(id => [id, vis($(id)) ? area($(id))?.h : null]));   // 숨긴 조작(2회차: 구간 해제는 구간이 있을 때만)은 null
      out.p16 = {controls: ctl.length, under24: small, mainHeights: mainH, mainUnder44: Object.entries(mainH).filter(([, h]) => h !== null && h < 44).map(([k]) => k)};
      for (const id of ['fine-seek', 'layer-panel']) if ($(id)) $(id).open = false;
      // P0-2: 마지막 쿼터·시각을 남긴다(다음 폭 = 새로고침에서 확인)
      await switchQ(ARG.endQ); await seekApp(ARG.endT); await v.play(); await sleep(2600); v.pause(); await sleep(300);
      out.end = {quarter: +$('quarter').value, t: +v.currentTime.toFixed(2), stored: JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1:pos') || 'null')};
      return null;
    },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { const input = await stages[i++](); return input ? {__input: input} : out; } catch (e) { out.error = String(e); return out; } };
  return window.__checkContinue();
})()
