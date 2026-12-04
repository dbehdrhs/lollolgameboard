// #44 영상 위 선수 이름표 점검(수락 기준 AC1–AC8, docs/design/player-label-44.md 4절). 실제 앱 기본 상태로 잰다(흉내 없음).
// 기본 '번호만': 링 + 번호 있을 때만 12px 배지, 전체 캡슐(번호·포지션)은 선택·마우스 올림·키보드 초점 때만. [이름표: 모두]는 #34 동작.
// __CHECK_ARG__ = {"scenes":[[1,934],[1,189],[1,145],[3,411]],"numScene":[3,411],"fs":true}  (#44 2회차부터 배지 항목은 fs로 1920에서 잰다)
(async () => {
  // 키보드 초점은 신뢰된 키 입력이 있어야 :focus-visible이 된다. 프로브의 {__input}(CDP Input)으로 방향키를 보내고 __checkContinue로 이어 간다
  let gate, first; const keyed = new Promise(r => gate = r), firstP = new Promise(r => first = r);
  let result; window.__checkContinue = () => { gate(); return result; };
  result = (async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const out = {width: innerWidth, cw: document.documentElement.clientWidth, coarse: matchMedia('(pointer: coarse)').matches, scenes: {}};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  // #44 배지는 영상 너비 900 px 이상에서만 보인다(글자 최소 9px). fs = 영상 칸을 화면 전체로(전체 화면 흉내, 헤드리스는 진짜 전체 화면을 막음)
  if (ARG.fs) { const w = document.querySelector('.video-wrap'); Object.assign(w.style, {position: 'fixed', left: '0', top: '0', width: '100vw', height: '100vh', zIndex: '60', background: '#000', margin: '0', maxWidth: 'none'}); v.style.width = '100%'; v.style.height = '100%'; v.style.maxHeight = 'none'; await sleep(500); }
  try { localStorage.removeItem('lollolfc.playerLabels'); } catch {}
  $('layer-panel').open = true; await sleep(100);
  if (!$('player-overlay').checked) $('player-overlay').click();
  $('layer-panel').open = false;
  await wait(() => document.querySelector('.pl-layer') && !document.querySelector('.pl-layer').hidden, 'layer');
  const docs = {};
  const setQ = async q => { if ($('quarter').value !== String(q)) { $('quarter').value = String(q); $('quarter').dispatchEvent(new Event('change')); await wait(() => v.readyState >= 2, 'q'); await sleep(900); }
    docs[q] = docs[q] || await (await fetch(`/app/auto-v5/players-q${q}.json`)).json(); };
  const seek = async t => { v.currentTime = t; await wait(() => Math.abs(v.currentTime - t) < .3 && v.readyState >= 2 && !v.seeking, 'seek'); await sleep(700); };
  const caps = () => [...document.querySelectorAll('.pl-cap')].filter(c => getComputedStyle(c).display !== 'none');
  const full = () => caps().filter(c => !c.classList.contains('pl-badge'));
  const measure = (q, t) => {   // tests/ux_player_label44.js와 같은 방법: 컨트롤 띠 44px 위 영상 영역, 2px 격자, 사람 박스
    const vr = v.getBoundingClientRect(), k = Math.min(vr.width / 1280, vr.height / 720), ox = vr.left + (vr.width - 1280 * k) / 2, oy = vr.top + (vr.height - 720 * k) / 2;
    const W = 1280 * k, H = 720 * k - 44, f = Math.round(t * 25 / 5) * 5;
    const boxes = []; for (const tr of docs[q].tracks) { if (tr.start > f || tr.end < f) continue; const r = tr.s.find(x => x[0] === f); if (r) boxes.push([ox + r[1] * k, oy + r[2] * k, ox + r[3] * k, oy + r[4] * k]); }
    const cs = caps().map(c => { const r = c.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom, c.textContent]; });
    const S = 2; let capPx = 0, bodyPx = 0, both = 0;
    for (let y = oy; y < oy + H; y += S) for (let x = ox; x < ox + W; x += S) {
      const inC = cs.some(c => x >= c[0] && x < c[2] && y >= c[1] && y < c[3]), inB = boxes.some(b => x >= b[0] && x < b[2] && y >= b[1] && y < b[3]);
      if (inC) capPx++; if (inB) bodyPx++; if (inC && inB) both++; }
    const tot = Math.ceil(W / S) * Math.ceil(H / S);
    const over20 = boxes.filter(b => { const a = (b[2] - b[0]) * (b[3] - b[1]); const ov = cs.reduce((s, c) => s + Math.max(0, Math.min(b[2], c[2]) - Math.max(b[0], c[0])) * Math.max(0, Math.min(b[3], c[3]) - Math.max(b[1], c[1])), 0); return ov / a >= 0.2; }).length;
    const band = oy + 720 * k - 44;
    return {players: boxes.length, rings: document.querySelectorAll('.pl-ring').length, caps: cs.length, full: full().length, texts: cs.map(c => c[4]),
      areaPct: +(100 * capPx / tot).toFixed(2), bodyPct: bodyPx ? +(100 * both / bodyPx).toFixed(1) : 0, over20, inBand: cs.filter(c => c[3] > band + 0.5).length};
  };
  const lum = c => { const m = c.match(/[\d.]+/g).map(Number); const L = m.slice(0, 3).map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }); return 0.2126 * L[0] + 0.7152 * L[1] + 0.0722 * L[2]; };
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return +((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)).toFixed(2); };

  // AC1·AC2·AC7: 기본('번호만', 선택 없음)
  out.defaultPressed = document.querySelector('[data-labels=num]')?.getAttribute('aria-pressed');
  ok(out.defaultPressed === 'true', 'AC6 기본 이름표는 번호만');
  for (const [q, t] of ARG.scenes) {
    await setQ(q); await seek(t);
    const m = measure(q, t); out.scenes[`${q}Q ${t}`] = m;
    ok(m.areaPct <= 0.5, `AC1 ${q}Q ${t}초 면적 ${m.areaPct}%`);
    ok(m.bodyPct <= 2 && m.over20 === 0, `AC2 ${q}Q ${t}초 몸 가림 ${m.bodyPct}% · ${m.over20}명`);
    ok(m.full === 0, `AC1 ${q}Q ${t}초 선택 없이 전체 캡슐 ${m.full}`);
    ok(m.inBand === 0, `AC7 ${q}Q ${t}초 컨트롤 띠 겹침 ${m.inBand}`);
  }
  // AC3: 번호 배지
  { const [q, t] = ARG.numScene; await setQ(q); await seek(t);
    const bs = caps().filter(c => c.classList.contains('pl-badge'));
    out.ac3 = bs.map(b => { const s = getComputedStyle(b), r = b.getBoundingClientRect(), ring = document.querySelector(`.pl-ring[data-key="${b.dataset.key}"]`)?.getBoundingClientRect();
      const bg = s.backgroundColor, fg = s.color;
      return {text: b.textContent, font: parseFloat(s.fontSize), h: Math.round(r.height), contrast: contrast(fg, bg),
        dist: ring ? Math.round(Math.hypot(r.left + r.width / 2 - (ring.left + ring.width / 2), r.top + r.height / 2 - (ring.top + ring.height / 2))) : null, limit: ring ? Math.round(ring.width / 2 + 24) : null}; });
    // 그 선수 발이 기본 컨트롤 띠 안이면(390 3Q 411초) 명세대로 배지를 숨긴다. 그때는 '숨김'이 맞는지 본다
    const numRow = [...document.querySelectorAll('.pl-row')].find(r => /^\d/.test(r.textContent)), ringR = numRow && document.querySelector(`.pl-ring[data-key="${numRow.dataset.key}"]`)?.getBoundingClientRect();
    const vr = v.getBoundingClientRect(), k = Math.min(vr.width / 1280, vr.height / 720), band = vr.top + (vr.height - 720 * k) / 2 + 720 * k - 44;
    out.ac3inBand = !!ringR && ringR.top + ringR.height / 2 + 8 > band;
    ok(out.ac3.length >= 1 || out.ac3inBand, 'AC3 번호 배지 보임');
    // 글자 크기 기대값은 지금 영상 너비의 labelScale(1920 전체 화면 = 12px, 900–1440 = 9px)
    const sc = (await import('/app/player_core.mjs')).labelScale(vr.width); out.ac3expect = +sc.badgeFont.toFixed(2);
    for (const b of out.ac3) { ok(Math.abs(b.font - sc.badgeFont) < 0.05 && b.contrast >= 4.5, `AC3 배지 ${b.text} 글자 ${b.font}px 대비 ${b.contrast}`); ok(b.dist != null && b.dist <= b.limit, `AC3 배지 ${b.text} 링에서 ${b.dist} > ${b.limit}`); } }
  // AC4: 선택하면 그 선수만 전체 캡슐(글자 = labelScale capFont, 1920 전체 화면 16px), 풀면 사라짐
  { const [q, t] = ARG.scenes[0]; await setQ(q); await seek(t);
    const rows = [...document.querySelectorAll('.pl-row')], row = rows.find(r => / [A-Z]{2}/.test(r.textContent)) || rows[0];
    row.click(); await sleep(250);
    const f1 = full(); out.ac4 = {selKey: row.dataset.key, full: f1.map(c => [c.dataset.key, c.textContent, getComputedStyle(c).fontSize])};
    ok(f1.length === 1 && f1[0].dataset.key === row.dataset.key && Math.abs(parseFloat(getComputedStyle(f1[0]).fontSize) - (await import('/app/player_core.mjs')).labelScale(v.getBoundingClientRect().width).capFont) < 0.05, 'AC4 선택한 선수만 전체 캡슐 ' + JSON.stringify(out.ac4.full));
    // AC5: 마우스 올림(다른 선수) → 100ms 안에 그 선수 전체 캡슐, 동시 최대 2개, 벗어나면 사라짐
    const infoKey = rows.find(r => r !== row && / [A-Z]{2}|\d/.test(r.textContent.split('·')[0]))?.dataset.key;   // 390은 정보 없는 '?' 캡슐을 그리지 않으므로 번호·포지션이 있는 선수
    const other = document.querySelector(`.pl-hit[data-key="${infoKey}"]`) || [...document.querySelectorAll('.pl-hit')].find(h => h.dataset.key !== row.dataset.key);
    const t0 = performance.now(); other.dispatchEvent(new PointerEvent('pointerenter', {pointerType: 'mouse'}));
    await wait(() => full().some(c => c.dataset.key === other.dataset.key), 'hover', 20).catch(() => {}); const dt = performance.now() - t0;
    out.ac5 = {hoverMs: Math.round(dt), hoverFull: full().map(c => c.dataset.key)};
    ok(dt <= 100 && full().some(c => c.dataset.key === other.dataset.key), `AC5 올림 캡슐 ${Math.round(dt)}ms`);
    ok(full().length <= 2, 'AC5 동시 전체 캡슐 ≤ 2: ' + full().length);
    other.dispatchEvent(new PointerEvent('pointerleave', {pointerType: 'mouse'})); await sleep(50);
    out.ac5.afterLeave = full().map(c => c.dataset.key); ok(!full().some(c => c.dataset.key === other.dataset.key), 'AC5 벗어나면 사라짐');
    // 터치 올림은 무시(탭 = 선택)
    other.dispatchEvent(new PointerEvent('pointerenter', {pointerType: 'touch'})); await sleep(50);
    ok(!full().some(c => c.dataset.key === other.dataset.key), 'AC5 터치 올림은 캡슐 없음'); other.dispatchEvent(new PointerEvent('pointerleave', {pointerType: 'touch'}));
    // 키보드 초점: 선택한 선수 단추에서 방향키로 옆 선수로 옮긴다(키보드 길)
    const selHit = document.querySelector(`.pl-hit[data-key="${row.dataset.key}"]`); selHit.focus();
    first({__input: [{kind: 'key', key: 'ArrowRight', code: 'ArrowRight', vk: 39, wait: 200}]}); await keyed; await sleep(150);
    const fk = document.activeElement?.dataset?.key; out.ac5.focusKey = fk; out.ac5.focusVisible = document.activeElement?.matches(':focus-visible'); out.ac5.focusFull = full().map(c => c.dataset.key);
    if (out.ac5.focusVisible) { ok(full().some(c => c.dataset.key === fk), 'AC5 초점 선수 전체 캡슐'); ok(full().length <= 2, 'AC5 초점 포함 ≤ 2'); }
    else ok(false, 'AC5 방향키 뒤 초점이 :focus-visible 아님 ' + fk);
    document.activeElement?.blur(); await sleep(100);
    out.ac5.afterBlur = full().map(c => c.dataset.key); ok(full().length === 1, 'AC5 초점이 나가면 선택 캡슐만');
    row.click(); await sleep(250); out.ac4.afterUnselect = full().length; ok(full().length === 0, 'AC4 선택 풀면 전체 캡슐 없음');
  }
  // AC6: [이름표: 모두] = #34 동작, 이 브라우저에 기억
  { const [q, t] = ARG.scenes[0]; document.querySelector('[data-labels=all]').click(); await sleep(250); await seek(t + 0.001);
    const m = measure(q, t); out.ac6 = {all: m, stored: localStorage.getItem('lollolfc.playerLabels'), pressed: document.querySelector('[data-labels=all]').getAttribute('aria-pressed')};
    ok(m.caps > 0 && m.full === m.caps && out.ac6.stored === 'all' && out.ac6.pressed === 'true', 'AC6 모두: 전체 캡슐 ' + m.caps);
    // 새로 연 앱(같은 브라우저)이 '모두'를 이어받는지: 같은 출처 iframe
    const fr = document.createElement('iframe'); fr.style.cssText = 'position:fixed;left:-3000px;top:0;width:1200px;height:800px'; fr.src = location.href; document.body.append(fr);
    try { await wait(() => fr.contentDocument?.getElementById('player-overlay') && fr.contentDocument.getElementById('video')?.readyState >= 1, 'iframe', 500);
      const d = fr.contentDocument; d.getElementById('player-overlay').click(); await wait(() => !d.getElementById('player-panel').hidden, 'iframe panel', 200); await sleep(300);
      out.ac6.reloadPressed = d.querySelector('[data-labels=all]').getAttribute('aria-pressed'); } catch (e) { out.ac6.reloadErr = String(e); }
    fr.remove();
    ok(out.ac6.reloadPressed === 'true', 'AC6 새로 열어도 모두 유지');
    document.querySelector('[data-labels=num]').click(); await sleep(250); out.ac6.backStored = localStorage.getItem('lollolfc.playerLabels'); ok(full().length === 0 && out.ac6.backStored === 'num', 'AC6 번호만으로 되돌림');
  }
  // AC8: 가로 넘침 0, 링 누를 자리 ≥ 44px(터치)
  out.overflowX = document.documentElement.scrollWidth - document.documentElement.clientWidth; ok(out.overflowX <= 0, 'AC8 가로 넘침 ' + out.overflowX);
  if (out.coarse) { const hs = [...document.querySelectorAll('.pl-hit')].map(h => h.getBoundingClientRect()); out.minHit = hs.length ? Math.round(Math.min(...hs.map(r => Math.min(r.width, r.height)))) : null; ok(out.minHit == null || out.minHit >= 44, 'AC8 누를 자리 ' + out.minHit); }
  out.external = performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin)); ok(!out.external.length, '외부 요청 ' + out.external.join(','));
  out.fails = fails; out.pass = !fails.length;
  return out;
  })();
  return Promise.race([firstP, result]);
})()
