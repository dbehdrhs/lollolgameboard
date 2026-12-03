// #39 경기 이벤트(실험, 기본 꺼짐) 화면 점검: 기본 꺼짐·자료 안 받음, 켜면 타임라인 이벤트 줄·소유 띠·상태 한 줄, 누르기·방향키 이동, 끄면 사라짐.
// 서비스 모드: --app-query 없이. 개발 모드(신뢰도 보임): --app-query dev=1. 새 임시 프로필(localStorage만 씀).
// __CHECK_ARG__ = {q: 1, t: 30}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches, mode: document.documentElement.dataset.mode};
  const fetched = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => /events-q\d\.json/.test(n));
  const external = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin));
  const tabStops = () => { const a = []; const all = [...document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]')].filter(el => el.tabIndex >= 0 && !el.disabled && vis(el) && el.id !== 'video' && !el.closest('#tokens') && !el.closest('[inert]')); for (const el of all) a.push(el.id || el.className || el.tagName); return a; };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(600); }
  v.pause(); $('time-input').value = ARG.t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - ARG.t) < .06, 'seek'); await sleep(600);
  const toggle = $('game-events'), row = document.querySelector('.mtl-gev'), status = $('event-status');

  // 1. 기본: 꺼짐, 줄·상태 숨김, 자료를 받지 않음, Tab 정지 수(접힌 상태 = 기본 화면, 그다음 레이어 접힘을 열고 켜기 전후 비교)
  const closedStops = tabStops().length;
  $('layer-panel').open = true; await sleep(150);
  out.default = {closedStops,checked: toggle.checked, rowHidden: !vis(row), statusHidden: !vis(status), fetched: fetched().length, tabStops: tabStops().length, inExpGroup: !!toggle.closest('.exp-group'), tier: toggle.closest('[data-tier]')?.dataset.tier};
  ok(!toggle.checked && out.default.rowHidden && out.default.statusHidden, '1 기본 꺼짐·숨김');
  ok(out.default.fetched === 0, '1 기본에서 events 자료를 받음');
  ok(out.default.inExpGroup && out.default.tier === 'exp', '1 실험 묶음 안');

  // 2. 켜기
  toggle.click(); await wait(() => row.dataset.state === 'ready' || row.dataset.state === 'missing', 'events load'); await sleep(300);
  const marks = () => [...row.querySelectorAll('.mtl-gev-mark')], poss = () => row.querySelectorAll('.mtl-gev-poss').length;
  out.on = {state: row.dataset.state, rowVisible: vis(row), marks: marks().length, types: [...new Set(marks().map(m => m.dataset.type))].sort(), poss: poss(),
    status: status.textContent, statusVisible: vis(status), expNote: $('exp-note-video').textContent, tabStops: tabStops().length, rowH: Math.round(row.getBoundingClientRect().height)};
  ok(out.on.state === 'ready' && out.on.rowVisible, '2 켜면 이벤트 줄');
  ok(out.on.marks > 5 && out.on.poss > 5, '2 표식·소유 띠');
  ok(/공 소유/.test(out.on.status) && /공격 방향/.test(out.on.status) && out.on.statusVisible, '2 상태 한 줄');
  ok(out.mode === 'dev' ? /신뢰도|r \d/.test(out.on.status + marks()[0]?.title) : !/신뢰도|r \d|m\/s/.test(out.on.status) && !/신뢰도/.test(marks()[0]?.title || ''), '2 신뢰도는 개발 모드만');
  ok(/경기 이벤트\(실험\)/.test(out.on.expNote) || /경기 이벤트/.test(out.on.expNote), '2 실험 안내 한 줄');
  ok(out.on.tabStops === out.default.tabStops + 1, `2 켜면 Tab 정지 +1(${out.default.tabStops}→${out.on.tabStops})`);
  ok(out.on.rowH >= (out.coarse ? 28 : 18), '2 줄 높이');
  // 2b. 사용자 답 '나'(12-03): 공 뺏김은 개발 모드에서만, 개발 모드에서는 정확도 안내. 토글 이름도 맞춤
  const label = toggle.parentElement.textContent;
  out.turnover = {types: out.on.types, label: label.trim(), title: marks().find(x => x.dataset.type === 'turnover')?.title || ''};
  if (out.mode === 'dev') { ok(out.on.types.includes('turnover'), '2b 개발 모드는 뺏김 표식'); ok(/정확도 50%.*2판 개선 대상/.test(out.turnover.title), '2b 개발 모드 뺏김 정확도 안내'); ok(/뺏김/.test(label), '2b 개발 모드 토글 이름에 뺏김'); }
  else { ok(!out.on.types.includes('turnover'), '2b 서비스 화면은 뺏김 표식 없음'); ok(!/뺏김/.test(label) && !/뺏김/.test(out.on.status), '2b 서비스 화면 글에 뺏김 없음'); }

  // 3. 표식 누르기 → 이벤트 1초 앞으로
  const m = marks().find(x => x._ev.t > 5) || marks()[0], r = row.getBoundingClientRect();
  const target = m._ev.t - 1;
  row.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, cancelable: true, clientX: r.left + parseFloat(m.style.left), clientY: r.top + 6, pointerType: out.coarse ? 'touch' : 'mouse'}));
  await wait(() => !v.seeking && Math.abs(v.currentTime - target) < 0.15, 'mark seek', 200).catch(() => {});
  out.click = {eventT: m._ev.t, type: m._ev.type, t: +v.currentTime.toFixed(2), tip: document.querySelector('.mtl-tip').textContent};
  ok(Math.abs(out.click.t - target) < 0.15, `3 표식 누르면 1초 앞(${out.click.t} vs ${target})`);
  await sleep(300);

  // 4. 방향키: 다음·이전 이벤트
  row.focus(); const t0 = v.currentTime;
  row.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true, cancelable: true})); await sleep(500);
  const t1 = v.currentTime;
  row.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft', bubbles: true, cancelable: true})); await sleep(500);
  out.keys = {t0: +t0.toFixed(2), right: +t1.toFixed(2), left: +v.currentTime.toFixed(2), focus: document.activeElement === row};
  ok(t1 > t0 + 0.05, '4 → 다음 이벤트');
  ok(Math.abs(v.currentTime - t0) < 0.15, '4 ← 원래 이벤트로');
  ok(out.keys.focus, '4 초점 유지');

  // 5. 30초 보기에서도 보임, 상태가 소유 조각 안이면 팀 이름
  document.querySelector('[data-zoom="30s"]').click(); await sleep(400);
  out.zoom30 = {marks: marks().length, poss: poss()};
  ok(out.zoom30.marks + out.zoom30.poss >= 1, '5 30초 보기 표시');
  document.querySelector('[data-zoom="all"]').click(); await sleep(300);

  // 6. 작전 모드에서는 숨김, 돌아오면 다시
  $('tactics-mode').click(); await sleep(400);
  out.tactics = {rowHidden: !vis(row), statusHidden: !vis(status)};
  ok(out.tactics.rowHidden && out.tactics.statusHidden, '6 작전 모드 숨김');
  $('analysis-mode').click(); await sleep(400);
  ok(vis(row), '6 분석 모드로 돌아오면 다시');

  // 7. 끄면 사라짐
  toggle.click(); await sleep(300);
  out.off = {rowHidden: !vis(row), statusHidden: !vis(status), expNote: $('exp-note-video').textContent, tabStops: tabStops().length};
  ok(out.off.rowHidden && out.off.statusHidden, '7 끄면 숨김');
  ok(out.off.tabStops === out.default.tabStops, '7 Tab 정지 원래대로');

  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  ok(out.overflowX <= 0, '8 가로 넘침');
  out.external = external(); ok(!out.external.length, '8 외부 요청 ' + out.external.join(','));
  // 화면 사진용(ARG.shot): 다시 켜고 2분 보기, 이벤트 하나 앞에 멈춘 상태로 끝낸다
  if (ARG.shot) { toggle.click(); await sleep(300); document.querySelector('[data-zoom="2m"]').click(); await sleep(300); row.focus(); row.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true, cancelable: true})); await sleep(900); document.querySelector('.mtl').scrollIntoView({block: 'center'}); await sleep(300); }
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
