// #33 경기 타임라인 수락 확인(docs/design/timeline.md 4절 AC1–AC15). 새 임시 프로필(빈 localStorage)에서 실행한다.
// 신뢰된 입력(CDP): 핀 누르기(click/tap), 막대 끌기(drag/touchdrag), 손잡이·띠 키(key). 준비 단계(장면 만들기 등)만 스크립트로 한다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue33_check.js --check-arg '{"q":2,"scenes":[60,330,900]}' --widths 1440 --height 900 --app-port 8791 --cdp-port 9241 --out <dir>
//       390 터치는 --widths 390 --mobile --height 844
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const inView = el => { const r = el.getBoundingClientRect(); const h = Math.max(0, Math.min(innerHeight, r.bottom) - Math.max(0, r.top)); return +(h / Math.max(1, r.height)).toFixed(2); };
  const box = el => { const r = el.getBoundingClientRect(); return {x: +r.left.toFixed(1), y: +r.top.toFixed(1), w: +r.width.toFixed(1), h: +r.height.toFixed(1)}; };
  const TL = () => window.__timeline;
  const track = document.querySelector('.mtl-track');
  const xOf = t => { const w = TL().window(), r = track.getBoundingClientRect(); return r.left + (t - w.start) / (w.end - w.start) * r.width; };
  const barY = () => { const r = $('timeline').getBoundingClientRect(), rail = document.querySelector('.mtl-rail').getBoundingClientRect(); return rail.top + rail.height / 2; };
  const coarse = matchMedia('(pointer:coarse)').matches, touch = coarse;
  const out = {width: innerWidth, height: innerHeight, coarse};
  const ctl = () => [...document.querySelectorAll('button, select, input, a[href], summary, [role=button], [role=slider]')].filter(el => el.id !== 'video' && !el.closest('#tokens') && vis(el));
  const seekApp = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(200); };
  const key = (k, code, vk, extra = {}) => ({kind: 'key', key: k, code, vk, wait: 120, ...extra});

  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(500);
  const sel = $('quarter');
  if (+sel.value !== ARG.q) { sel.value = String(ARG.q); sel.dispatchEvent(new Event('change', {bubbles: true})); await sleep(300); await wait(() => v.readyState >= 2 && v.duration > 0, 'quarter'); await sleep(400); }
  v.pause(); window.scrollTo(0, 0); await sleep(200);

  // AC14: 기본 화면 조작 수(장면·구간 없음). #27 r2 확인과 같은 셈(+ role=slider 메인 막대)
  out.ac14 = {defaultVisible: ctl().length, ids: ctl().map(el => el.id || el.dataset.zoom || el.tagName.toLowerCase() + ':' + el.textContent.trim().slice(0, 10)), emptyHint: document.querySelector('.mtl-empty')?.textContent};
  // AC1·AC2
  const vb = v.getBoundingClientRect(), tb = $('timeline').getBoundingClientRect();
  out.ac1 = {overflowX: document.documentElement.scrollWidth - innerWidth};
  out.ac2 = {videoBottomToBarTop: +(tb.top - vb.bottom).toFixed(1)};
  out.removed = Object.fromEntries(['ab-set-a', 'ab-set-b'].map(id => [id, !$(id)]));
  out.nativeControls = v.controls;
  // AC3(390): 영상 위 끝으로 스크롤했을 때 영상·막대·작전판이 모두 화면 안
  v.scrollIntoView({block: 'start'}); await sleep(200);
  const hdr = document.querySelector('.app-header'), hdrH = getComputedStyle(hdr).position === 'sticky' ? hdr.getBoundingClientRect().height : 0;
  if (hdrH) { scrollBy(0, -hdrH); await sleep(150); }
  out.ac3 = {scrollY: Math.round(scrollY), video: inView(v), bar: inView($('timeline')), pitch: inView($('pitch')), span: Math.round($('pitch').getBoundingClientRect().bottom - v.getBoundingClientRect().top), viewport: innerHeight - hdrH};
  window.scrollTo(0, 0); await sleep(100);

  // 준비: 장면 3개(태그 서로 다르게)
  $('scene-panel').open = true;
  for (const [i, t] of ARG.scenes.entries()) { await seekApp(t); $('scene-title').value = `점검 장면 ${i + 1}`; $('scene-tag').selectedIndex = [1, 2, 4][i % 3]; $('scene-form').requestSubmit(); await sleep(150); }
  $('scene-panel').open = false;
  await seekApp(30); v.pause(); window.scrollTo(0, 0); await sleep(250);
  const pins = () => [...document.querySelectorAll('.mtl-pin')];
  out.ac5 = {pins: pins().length, xs: pins().map(p => Math.round(p.getBoundingClientRect().left)), glyphs: pins().map(p => p.textContent), labels: pins().map(p => p.getAttribute('aria-label'))};
  const target = pins()[1];
  target.scrollIntoView({block: 'center'}); await sleep(200);
  const pr = target.getBoundingClientRect(), clicks = [];
  const stages = [
    // AC4: 핀 한 번 누르기
    async () => ({__input: [{kind: touch ? 'tap' : 'click', x: pr.left + pr.width / 2, y: pr.top + pr.height / 2, wait: 500}]}),
    async () => {
      out.ac4 = {time: +v.currentTime.toFixed(2), want: ARG.scenes[1], videoInView: inView(v), paused: v.paused, tip: document.querySelector('.mtl-tip').textContent};
      // AC6: 2분 보기에서 막대를 한 번 끌어 60–68초 구간
      await seekApp(64); document.querySelector('[data-zoom="2m"]').click(); await sleep(200);
      $('timeline').scrollIntoView({block: 'center'}); await sleep(200);
      const y = barY(), x0 = xOf(ARG.scenes[0]), x1 = xOf(ARG.scenes[0] + 8);
      out.dragPx = {x0: +x0.toFixed(1), x1: +x1.toFixed(1), y: +y.toFixed(1), win: TL().window()};
      return {__input: [{kind: touch ? 'touchdrag' : 'drag', x: x0, y, x2: x1, y2: y, steps: 10, wait: 600}]};
    },
    async () => {
      const ab = () => document.getElementById('ab-status').textContent;
      { const sv = $('ab-save').getBoundingClientRect(), br = $('timeline').getBoundingClientRect(); out.saveNear = {inView: inView($('ab-save')), barToSave: Math.round(sv.top - br.bottom), size: [Math.round(sv.width), Math.round(sv.height)], scrollY: Math.round(scrollY), parent: $('ab-info').parentElement.id || $('ab-info').parentElement.className}; }   // 1회차 수정: 끌기 직후 스크롤 없이 [저장]
      { const y0 = scrollY; v.scrollIntoView({block: 'start'}); await sleep(150); out.ac3WithInfo = {video: inView(v), bar: inView($('timeline')), pitch: inView($('pitch')), save: inView($('ab-save')), span: Math.round($('pitch').getBoundingClientRect().bottom - v.getBoundingClientRect().top)}; window.scrollTo(0, y0); await sleep(100); }   // 정보 줄이 보일 때도 AC3
      out.ac6 = {status: ab(), loopOn: $('ab-toggle').getAttribute('aria-pressed') === 'true', time: +v.currentTime.toFixed(2), handles: [...document.querySelectorAll('.mtl-handle')].map(h => !h.hidden), sel: !document.querySelector('.mtl-sel').hidden};
      // AC8: 30초 보기
      document.querySelector('[data-zoom="30s"]').click(); await sleep(250);
      const w = TL().window(); out.ac8 = {zoom: TL().zoom(), secPerPx: +((w.end - w.start) / track.getBoundingClientRect().width).toFixed(4), mini: !document.querySelector('.mtl-mini').hidden};
      // AC12·AC7: A 손잡이에 초점, 일시정지 상태에서 → 0.5초, Shift+→ 0.04초. 재생 위치는 그대로
      v.pause(); await sleep(150);
      out.beforeKeys = {t: +v.currentTime.toFixed(3), status: ab()};
      document.querySelector('.mtl-handle[data-edge=a]').focus();
      return {__input: [key('ArrowRight', 'ArrowRight', 39), key('ArrowRight', 'ArrowRight', 39, {modifiers: 8}), key('ArrowLeft', 'ArrowLeft', 37, {wait: 300})]};
    },
    async () => {
      out.ac12 = {t: +v.currentTime.toFixed(3), tBefore: out.beforeKeys.t, status: document.getElementById('ab-status').textContent, focus: document.activeElement?.dataset?.edge};
      // 키보드만: 띠 Delete로 해제 → 초점 막대
      const band = document.querySelector('.mtl-band'); out.bandVisible = vis(band); band.focus();
      return {__input: [key('Delete', 'Delete', 46, {wait: 300})]};
    },
    async () => {
      out.ac7 = {afterDelete: {status: document.getElementById('ab-status').textContent, infoHidden: $('ab-info').hidden, focus: document.activeElement?.id}};
      // [ · ] 로 200–206초 지정(]는 반복도 켬). 초점은 막대(입력칸 밖)
      await seekApp(200); v.pause(); $('timeline').focus();
      return {__input: [key('[', 'BracketLeft', 219, {text: '['})]};
    },
    async () => { out.ac7.afterA = document.getElementById('ab-status').textContent; await seekApp(206); v.pause(); $('timeline').focus(); return {__input: [key(']', 'BracketRight', 221, {text: ']'})]}; },
    async () => {
      out.ac7.afterB = {status: document.getElementById('ab-status').textContent, on: $('ab-toggle').getAttribute('aria-pressed')};
      document.querySelector('.mtl-band').focus();
      return {__input: [key('Enter', 'Enter', 13, {text: '\r', wait: 300})]};
    },
    async () => {
      out.ac7.nameForm = {open: !$('ab-name-form').hidden, value: $('ab-name').value, focus: document.activeElement?.id};
      return {__input: [key('Enter', 'Enter', 13, {text: '\r', wait: 400})]};
    },
    async () => {
      const proj = JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || 'null');
      out.ac7.saved = proj?.project?.quarters?.[ARG.q]?.ranges || null;
      // AC10: 구간 2개 더(하나는 겹침) — 준비는 스크립트 키 이벤트와 저장 버튼
      const kd = k => document.body.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true}));
      for (const [a, b] of [[203, 210], [400, 410]]) { await seekApp(a); kd('['); await seekApp(b); kd(']'); $('ab-save').click(); await sleep(100); $('ab-name-form').requestSubmit(); await sleep(200); }
      document.querySelector('[data-zoom="all"]').click(); await sleep(250);
      const saved = [...document.querySelectorAll('.mtl-saved')];
      out.ac10 = {n: saved.length, colors: saved.map(b => b.style.getPropertyValue('--rc')), glyphs: saved.map(b => b.textContent), tops: saved.map(b => Math.round(b.getBoundingClientRect().top)), lefts: saved.map(b => Math.round(b.getBoundingClientRect().left)), list: $('range-count').textContent};
      // 띠 누르기 → 그 구간 반복(1회): 첫 띠
      const sb = saved[0]; sb.scrollIntoView({block: 'center'}); await sleep(150); const r = sb.getBoundingClientRect();
      v.pause();
      return {__input: [{kind: touch ? 'tap' : 'click', x: r.left + r.width / 2, y: r.top + r.height / 2, wait: 600}]};
    },
    async () => {
      out.savedClick = {status: document.getElementById('ab-status').textContent, playing: !v.paused, t: +v.currentTime.toFixed(2)};
      v.pause(); await sleep(100);
      // AC9: 누를 영역 크기와 겹침(손잡이·핀·띠). 60–68초 구간을 현재 A–B로, 전체 보기
      await seekApp(ARG.scenes[0]); const kd = k => document.body.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true}));
      kd('['); await seekApp(ARG.scenes[0] + 8); kd(']'); v.pause(); await sleep(250);
      const hits = [...document.querySelectorAll('.mtl-handle:not([hidden]), .mtl-pin, .mtl-saved, .mtl-band:not([hidden]), #ab-info:not([hidden]) > button')].map(el => ({k: el.className.split(' ')[0] + (el.dataset.edge || ''), ...box(el)}));
      let overlaps = 0; const pairs = [];
      for (let i = 0; i < hits.length; i++) for (let j = i + 1; j < hits.length; j++) { const a = hits[i], b = hits[j]; if (a.x < b.x + b.w - .5 && b.x < a.x + a.w - .5 && a.y < b.y + b.h - .5 && b.y < a.y + a.h - .5) { overlaps++; pairs.push(a.k + '×' + b.k); } }
      out.ac9 = {hits, minW: Math.min(...hits.map(h => h.w)), minH: Math.min(...hits.map(h => h.h)), overlaps, pairs: pairs.slice(0, 6)};
      // AC13 일부: 입력칸 밖 → 는 그대로 +10초(일시정지)
      document.activeElement?.blur(); const t0 = v.currentTime;
      out.ac13 = {t0: +t0.toFixed(2)};
      return {__input: [key('ArrowRight', 'ArrowRight', 39, {wait: 500})]};
    },
    async () => {
      out.ac13.arrowDelta = +(v.currentTime - out.ac13.t0).toFixed(2);
      // 자료 품질 줄: 공 추적(실험) 켜면만
      out.quality = {offHidden: document.querySelector('.mtl-quality').hidden};
      $('layer-panel').open = true; $('field-balltrack').click(); await sleep(1500);
      out.quality.on = {hidden: document.querySelector('.mtl-quality').hidden, spans: +document.querySelector('.mtl-quality').dataset.count, drawn: document.querySelectorAll('.mtl-quality i').length};
      $('field-balltrack').click(); $('layer-panel').open = false; await sleep(200);
      // 작전 구상 모드: 타임라인 비활성
      $('tactics-mode').click(); await sleep(250); out.tactics = {inert: $('match-timeline').hasAttribute('inert'), tip: document.querySelector('.mtl-tip').textContent}; $('analysis-mode').click(); await sleep(250);
      // 장면 200개 그리기 시간(설계 7절 위험)
      $('scene-panel').open = true; await seekApp(5);
      for (let i = 0; i < 200; i++) { v.currentTime = 5 + i * 7; $('scene-title').value = '부하 ' + i; $('scene-form').requestSubmit(); }
      await sleep(300); const t0 = performance.now(); for (let i = 0; i < 10; i++) TL().render(); out.perf200 = {scenes: document.querySelectorAll('#scene-list .scene-row').length, renderMs: +((performance.now() - t0) / 10).toFixed(1), pins: pins().length};
      $('scene-panel').open = false; window.scrollTo(0, 0);
      out.ac1.end = document.documentElement.scrollWidth - innerWidth;
      return out;
    },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { return await stages[i++](); } catch (e) { out.error = String(e) + ' @stage ' + (i - 1); return out; } };
  return window.__checkContinue();
})()
