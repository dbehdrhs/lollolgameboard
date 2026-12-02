// #27 2회차 조작 점검표: 앱의 모든 조작(button·select·input·a·summary)을 모아 보이는지, 눌러 보면 무엇이 바뀌는지 잰다.
// 동작 여부 = 조작 뒤 0.6초 안에 화면(DOM) 변화·영상 시각/재생 변화·로컬 저장 변화·알림 문구 변화 가운데 하나라도 있는지(정지 상태에서 잼, 쉬는 동안의 변화는 뺌).
// 외부로 나가거나 화면을 떠나는 조작(YouTube 저장, 채점 링크, 내보내기 다운로드, 파일 고르기)은 누르지 않고 '누르지 않음'으로 적는다.
// {"q":1,"t":30,"probe":false} = {q: 1, t: 30, probe: true}
(async () => {
  const ARG = {"q":1,"t":30,"probe":false};
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  await sleep(800);
  const vis = el => { if (!el || el.closest('[hidden]')) return false; let d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const SEL = 'button, select, input, a[href], summary, [role=button]';
  const name = el => (el.id ? '#' + el.id : el.tagName.toLowerCase() + (el.dataset.team ? '[data-team=' + el.dataset.team + ']' : ''));
  const text = el => { const lab = el.closest('label'); return ((el.tagName === 'INPUT' || el.tagName === 'SELECT') && lab ? lab.textContent : (el.textContent || el.getAttribute('aria-label') || el.title || '')).replace(/\s+/g, ' ').trim().slice(0, 40); };
  const section = el => { const s = el.closest('details[id], section, header, .workspace-bar, .transport, .auto-tools, .board-tools, .camera-tools, .view3d-tools, .field-panel, .auto-team-panel, .ab-loop'); return s ? (s.id || s.className.split(' ')[0] || s.tagName.toLowerCase()) : 'other'; };
  const all = () => [...document.querySelectorAll(SEL)].filter(el => !(el.tagName === 'INPUT' && el.type === 'hidden') && el.id !== 'video');
  const list = all().map(el => ({id: name(el), text: text(el), kind: el.tagName.toLowerCase() + (el.type && el.tagName === 'INPUT' ? ':' + el.type : ''), section: section(el), visible: vis(el), hiddenAttr: !!el.closest('[hidden]'), disabled: !!el.disabled}));
  const out = {width: innerWidth, height: innerHeight, total: list.length, visibleCount: list.filter(x => x.visible).length, controls: list};
  if (!ARG.probe) return out;
  // 동작 확인
  const SKIP = {'#youtube-download': '외부 요청(누르지 않음)', '#youtube-url': '입력칸(누르지 않음)', '#export': '파일 내려받기(누르지 않음)', '#import-trigger': '파일 고르기 창(누르지 않음)', '#import': '파일 고르기(누르지 않음)', 'a': '다른 화면으로 이동(누르지 않음)'};
  let muts = 0; const mo = new MutationObserver(r => { muts += r.length; }); mo.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
  const snap = () => ({t: +v.currentTime.toFixed(3), p: v.paused, ls: (() => { try { return localStorage.getItem('lollolfc-local-mvp-v1') || ''; } catch { return ''; } })(), n: $('notice').textContent});
  const reset = async () => { v.pause(); if ($('analysis-mode').getAttribute('aria-pressed') !== 'true') $('analysis-mode').click(); if ($('view-2d').getAttribute('aria-pressed') !== 'true') $('view-2d').click(); document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); document.activeElement?.blur?.(); await sleep(150); };
  $('time-input').value = ARG.t; $('seek').click(); await sleep(600);
  const res = [];
  for (const el of all()) {
    const id = name(el);
    if (SKIP[id] || (el.tagName === 'A' && SKIP.a)) { res.push({id, result: SKIP[id] || SKIP.a}); continue; }
    await reset();
    // 이 조작이 보이는 곳으로 간다: 숨김(hidden)이나 다른 모드 전용이면 그 모드로 바꿔 본다
    if (!vis(el) && el.closest('.tactic-panel')) { $('tactics-mode').click(); await sleep(200); }
    if (!vis(el) && el.closest('.view3d-tools')) { $('view-3d').click(); await sleep(200); }
    for (const d of [el.closest('details:not([open])')].filter(Boolean)) d.open = true;
    if (!vis(el)) { res.push({id, result: el.closest('[hidden]') ? '숨김(이 상태에서 볼 수 없음)' : '보이지 않음'}); continue; }
    if (el.disabled) { res.push({id, result: '비활성(이 상태)'}); continue; }
    await sleep(250); muts = 0; await sleep(400); const idle = muts;
    const a = snap(); muts = 0;
    const tag = el.tagName, type = el.type;
    try {
      if (tag === 'SELECT') { const o = el.value; const nx = [...el.options].find(x => x.value !== o && !x.disabled); if (nx) { el.value = nx.value; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); } }
      else if (tag === 'INPUT' && (type === 'range' || type === 'number')) { const o = +el.value || 0, st = +el.step || 1, mx = el.max !== '' ? +el.max : o + 10 * st; el.value = Math.min(mx, o + 5 * st); el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }
      else if (tag === 'INPUT' && type === 'color') { el.value = '#123456'; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }
      else if (tag === 'INPUT' && (type === 'text' || type === 'url')) { el.value = el.value + 'x'; el.dispatchEvent(new Event('input', {bubbles: true})); }
      else if (tag === 'TEXTAREA') { el.value += 'x'; el.dispatchEvent(new Event('input', {bubbles: true})); }
      else el.click();
    } catch (e) { res.push({id, result: 'error ' + e}); continue; }
    await sleep(600);
    const b = snap();
    const ch = [];
    if (muts > idle + 1) ch.push('화면 ' + muts);
    if (Math.abs(b.t - a.t) > 0.01) ch.push('시각 ' + (b.t - a.t).toFixed(2));
    if (b.p !== a.p) ch.push(b.p ? '정지' : '재생');
    if (b.ls !== a.ls) ch.push('저장');
    if (b.n !== a.n) ch.push('알림: ' + b.n.slice(0, 40));
    res.push({id, result: ch.length ? '동작' : '변화 없음', changes: ch});
    if (tag === 'INPUT' && type === 'checkbox') { el.click(); await sleep(200); }   // 체크박스는 되돌린다
  }
  mo.disconnect();
  out.probe = res;
  return out;
})()
