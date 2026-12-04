// #47 기능 스위치 점검: app/release.json 상태(live / experimental / hidden)에 따라 기능이 라이브 화면에서 사라지고 나타나는지.
// 상태는 프로브 --release live --rel <기능>=<상태>로 준다(앱의 ?release=live&rel_<기능>=<상태>, release.json을 읽는 같은 길).
// __CHECK_ARG__ = {"feature":"coach-notes","expect":"hidden"}   feature: coach-notes(#26) | game-events(#39) | youtube-link(#40) | ab-repeat | fullscreen-minimap ...
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]') || el.closest('[data-feat-off]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const F = ARG.feature, E = ARG.expect, gate = window.__features;
  const out = {width: innerWidth, feature: F, expect: E, url: location.search};
  const tabStops = () => [...document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]')].filter(el => el.tabIndex >= 0 && !el.disabled && vis(el) && el.id !== 'video' && !el.closest('#tokens') && !el.closest('[inert]')).length;
  const external = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin));
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  out.state = gate.state(F); out.on = gate.on(F); out.problems = gate.rel.problems; out.devConfig = gate.rel.devConfig;
  ok(out.state === E, `0 상태 ${out.state} ≠ ${E}`);
  out.tabStops = tabStops();
  const feats = () => [...document.querySelectorAll(`[data-feature="${F}"]`)];
  const kind = gate.features.find(f => f.id === F)?.kind;
  const layer = $('layer-panel'), exp = layer.querySelector('.exp-group'), main = layer.querySelector('.auto-tools');
  const openLayer = async () => { layer.open = true; await sleep(150); };
  out.optIn = !!$('feat-' + F);

  if (kind === 'ui') {
    // 화면 요소: live면 그대로(원래 숨김 조건인 요소는 hidden 속성), 꺼지면 data-feat-off
    out.offEls = feats().filter(e => e.hasAttribute('data-feat-off')).length; out.els = feats().length;
    if (E === 'live') { ok(out.offEls === 0, `1 live인데 꺼진 요소 ${out.offEls}`); ok(!out.optIn, '1 live에는 실험 켜기 칸 없음'); }
    else { ok(out.offEls === out.els && out.els > 0, `1 ${E}: 요소 ${out.offEls}/${out.els} 꺼짐`); }
    if (E === 'experimental') {   // 실험 묶음 안 켜기 칸(기본 꺼짐) → 켜면 보인다 → 끄면 다시 숨는다
      await openLayer(); const box = $('feat-' + F);
      out.exp = {inExpGroup: !!box && exp.contains(box), checked: box?.checked, badge: !!box?.closest('label')?.querySelector('.exp-badge'), visible: vis(box)};
      ok(out.exp.inExpGroup && out.exp.checked === false && out.exp.visible, '2 실험 켜기 칸(#48: 실험 표시는 묶음 제목 하나) ' + JSON.stringify(out.exp));
      box.click(); await sleep(200); out.exp.afterOn = feats().filter(e => e.hasAttribute('data-feat-off')).length; ok(out.exp.afterOn === 0 && gate.on(F), '2 켜면 보임');
      box.click(); await sleep(200); out.exp.afterOff = feats().filter(e => e.hasAttribute('data-feat-off')).length; ok(out.exp.afterOff === out.els && !gate.on(F), '2 끄면 숨음');
      layer.open = false; await sleep(100);
    }
    if (E === 'hidden') ok(!out.optIn, '2 hidden에는 켜기 칸 없음');
  } else if (kind === 'toggle') {
    const inp = $({'game-events': 'game-events', 'player-overlay': 'player-overlay', 'ball-track': 'field-balltrack', 'field-speed': 'field-speed', 'team-guess': 'team-guess', 'topview-video': 'topview-video'}[F]);
    await openLayer(); const lab = inp.closest('label');
    out.toggle = {visible: vis(inp), inExp: exp.contains(lab), inMain: main.contains(lab), badge: !!lab.querySelector('.exp-badge'), checked: inp.checked};
    if (E === 'hidden') ok(!out.toggle.visible && !inp.checked, '1 hidden: 켜기 칸 안 보임 ' + JSON.stringify(out.toggle));
    if (E === 'experimental') ok(out.toggle.visible && out.toggle.inExp && !inp.checked, '1 experimental: 실험 묶음·기본 꺼짐 ' + JSON.stringify(out.toggle));
    if (E === 'live') ok(out.toggle.visible && out.toggle.inMain && !out.toggle.badge && !inp.checked, '1 live: 일반 레이어·실험 표시 없음·기본 꺼짐 ' + JSON.stringify(out.toggle));
    layer.open = false; await sleep(100);
  }

  // 기능별: 단축키·자료 받기·실제 동작
  const fetched = re => performance.getEntriesByType('resource').some(e => re.test(e.name));
  if (F === 'coach-notes') {
    out.coach = {drawBtn: vis($('coach-draw')), notesLane: vis(document.querySelector('.mtl-notes'))};
    ok(out.coach.drawBtn === (E === 'live'), `3 지시 그리기 단추 ${out.coach.drawBtn}`);
  }
  if (F === 'game-events') {
    // 켤 수 있으면 켜서 이벤트 줄·자료 받기를 본다. 숨김이면 자료를 받지 않아야 한다
    const inp = $('game-events'); out.events = {};
    if (E !== 'hidden') { inp.click(); await wait(() => fetched(/events-q\d\.json/), 'events fetch', 200).catch(() => {}); await sleep(400); out.events.fetched = fetched(/events-q\d\.json/); out.events.lane = vis(document.querySelector('.mtl-gev')); ok(out.events.fetched && out.events.lane, '3 켜면 이벤트 줄·자료 ' + JSON.stringify(out.events)); inp.click(); await sleep(200); }
    else { await sleep(500); out.events.fetched = fetched(/events-q\d\.json/); out.events.lane = vis(document.querySelector('.mtl-gev')); ok(!out.events.fetched && !out.events.lane, '3 hidden: 이벤트 자료 받지 않음·줄 없음 ' + JSON.stringify(out.events)); }
  }
  if (F === 'youtube-link') {
    const menu = $('file-menu'); menu.open = true; await sleep(150);
    out.yt = {form: vis(document.querySelector('.yt-form')), guide: vis($('vid-help').querySelector('summary'))};
    ok(out.yt.form === (E === 'live' || (E === 'experimental' && gate.on(F))), `3 링크 재생 칸 ${out.yt.form}`);
    ok(out.yt.guide, '3 #41 안내는 그대로');
    menu.open = false; await sleep(100);
  }
  if (F === 'ab-repeat') {   // [ ] 단축키
    v.focus(); for (const k of ['[', ']']) { document.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true})); await sleep(150); v.currentTime = v.currentTime + 2; await sleep(300); }
    out.ab = {info: vis($('ab-info')), handles: [...document.querySelectorAll('.mtl-handle')].filter(vis).length};
    ok((out.ab.info || out.ab.handles > 0) === (E === 'live'), '3 [ ] 단축키 ' + JSON.stringify(out.ab));
  }
  // #48: 단축키 안내는 접힌 '세부 이동' 안이라 보임 대신 기능 스위치로 꺼졌는지 본다
  if (F === 'fullscreen-minimap') { out.fs = {btn: vis($('fullscreen')), hint: (h => !!h && !h.closest('[data-feat-off]'))(document.querySelector('#transport-shortcuts [data-feature="fullscreen-minimap"]'))}; ok(out.fs.btn === (E === 'live') && out.fs.hint === (E === 'live'), '3 전체 화면 단추·안내 ' + JSON.stringify(out.fs)); }

  out.overflowX = document.documentElement.scrollWidth - document.documentElement.clientWidth; ok(out.overflowX <= 0, '4 가로 넘침 ' + out.overflowX);
  out.external = external(); ok(!out.external.length, '4 외부 요청 ' + out.external.join(','));
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
