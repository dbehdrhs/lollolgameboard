// #33 UX 흐름 점검(product.ux): 쿼터 선택 → 장면 찾기 → 구간 반복 → 작전판 비교를 현재 앱에서 재현하고 배치·조작 수를 잰다.
// 제품 코드는 바꾸지 않는다. 새 임시 프로필(빈 localStorage)에서 장면 3개를 만든 뒤 측정한다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/ux_timeline_flow.js --check-arg '{"q":2,"scenes":[60,300,900],"loop":8}' --widths 1440 --out docs/previews/ux/timeline-33/desktop --app-port 8791 --cdp-port 9341
(async () => {
  const ARG = {"q":2,"scenes":[60,300,900],"loop":8};
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const R = el => { if (!el) return null; const r = el.getBoundingClientRect(); return {top: Math.round(r.top + scrollY), bottom: Math.round(r.bottom + scrollY), left: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height)}; };
  const inView = el => { if (!el || !vis(el)) return 0; const r = el.getBoundingClientRect(); const h = Math.max(0, Math.min(innerHeight, r.bottom) - Math.max(0, r.top)); return +(h / Math.max(1, r.height)).toFixed(2); };   // 세로로 보이는 비율
  const out = {width: innerWidth, height: innerHeight, coarse: matchMedia('(pointer: coarse)').matches, steps: []};
  const step = (name, extra = {}) => out.steps.push({name, scrollY: Math.round(scrollY), videoInView: inView(v), timelineInView: inView($('timeline')), sceneListInView: inView($('scene-list')), pitchInView: inView($('pitch')), ...extra});
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(500);

  // 0. 첫 화면 배치
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  out.layout = Object.fromEntries(['quarter', 'video', 'timeline', 'ab-set-a', 'ab-status', 'fine-seek', 'scene-panel', 'scene-list', 'pitch', 'board-legend'].map(id => [id, R($(id))]));
  out.layout.abGroup = R(document.querySelector('.ab-loop'));
  out.seekBars = {nativeControls: v.controls, appTimeline: vis($('timeline'))};
  out.targets = Object.fromEntries(['timeline', 'ab-set-a', 'ab-set-b', 'ab-toggle', 'quarter', 'play', 'back-10', 'forward-10'].map(id => { const r = $(id).getBoundingClientRect(); return [id, {w: Math.round(r.width), h: Math.round(r.height)}]; }));
  out.sceneFoldDefault = $('scene-panel').open ? 'open' : 'closed';
  out.timelineMarkers = document.querySelectorAll('.timeline-label *:not(input)').length;   // 막대 위 이벤트 표시 요소 수(현재 앱은 0이어야 함)
  step('첫 화면');

  // 1. 쿼터 선택
  const sel = $('quarter'); const tq = performance.now();
  if (+sel.value !== ARG.q) { sel.value = String(ARG.q); sel.dispatchEvent(new Event('change', {bubbles: true})); await sleep(300); await wait(() => v.readyState >= 2 && v.duration > 0, 'quarter video'); }
  out.quarterSwitchMs = Math.round(performance.now() - tq);
  out.duration = +v.duration.toFixed(2);
  out.timelineSecPerPx = +(v.duration / Math.max(1, $('timeline').getBoundingClientRect().width)).toFixed(2);   // 막대 1px이 몇 초인지
  step('쿼터 선택', {quarter: ARG.q});

  // 2. 장면 만들기(테스트 자료) → 장면 찾기
  $('scene-panel').open = true; await sleep(100);
  for (const [i, t] of ARG.scenes.entries()) {
    $('time-input').value = t; $('seek').click(); await sleep(250);
    $('scene-title').value = `점검 장면 ${i + 1}`; $('scene-tag').selectedIndex = i % 3;
    $('scene-form').requestSubmit(); await sleep(200);
  }
  out.sceneRows = document.querySelectorAll('#scene-list .scene-row').length;
  $('scene-panel').open = (out.sceneFoldDefault === 'open'); window.scrollTo(0, 0); await sleep(150);
  // 사용자는 영상 근처에서 장면을 찾으려 함: 접힌 장면 목록을 열고 목록까지 스크롤
  const findSteps = [];
  if (!$('scene-panel').open) { findSteps.push('장면과 메모 펼치기'); $('scene-panel').open = true; await sleep(100); }
  const listTop = $('scene-list').getBoundingClientRect().top;
  if (listTop > innerHeight - 60) findSteps.push(`아래로 스크롤 ${Math.round(listTop - innerHeight / 2)}px`);
  $('scene-list').scrollIntoView({block: 'center'}); await sleep(200);
  step('장면 목록 찾기', {findSteps, distanceTimelineToSceneList: Math.round($('scene-list').getBoundingClientRect().top - $('timeline').getBoundingClientRect().bottom)});
  const target = document.querySelector('#scene-list .scene-row button[data-scene]');
  const want = ARG.scenes[0];
  target.click(); await sleep(400);
  step('장면 누르기(이동)', {time: +v.currentTime.toFixed(2), want, videoVisibleWithoutScroll: inView(v) >= 0.5});

  // 3. 구간 반복: 장면 시각부터 ARG.loop초. 현재 앱은 A 지정 → 이동 → B 지정 → 반복
  window.scrollTo(0, 0); await sleep(100);
  const abClicks = [];
  $('ab-set-a').click(); abClicks.push('A 지정');
  $('time-input').value = want + ARG.loop; $('seek').click(); abClicks.push(`B 위치로 이동(${vis($('time-input')) ? '세부 이동 입력' : '세부 이동 펼치기+입력'})`); await sleep(250);
  $('ab-set-b').click(); abClicks.push('B 지정');
  $('ab-toggle').click(); abClicks.push('반복'); await sleep(200);
  step('구간 반복 켜기', {abClicks, abStatus: $('ab-status').textContent, abOn: $('ab-toggle').getAttribute('aria-pressed')});

  // 4. 작전판 비교: 영상과 판이 한 화면에 함께 보이는가
  $('pitch').scrollIntoView({block: 'nearest'}); await sleep(200);
  step('작전판 비교', {bothVisible: inView(v) >= 0.5 && inView($('pitch')) >= 0.5});
  out.layoutAfter = Object.fromEntries(['video', 'timeline', 'scene-list', 'pitch'].map(id => [id, R($(id))]));
  out.overflowXEnd = document.documentElement.scrollWidth - innerWidth;
  try { v.pause(); } catch (e) {}
  window.scrollTo(0, 0);
  return out;
})()
