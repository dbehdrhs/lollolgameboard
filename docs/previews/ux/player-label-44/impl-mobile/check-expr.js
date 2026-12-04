// #44 UX 점검(product.ux): 영상 위 선수 표시(#34)의 번호·포지션 캡슐이 영상과 선수 몸을 얼마나 덮는지 잰다.
// 대안은 이 점검 페이지 안에서만 CSS·글자를 바꿔 흉내 낸다(제품 코드 변경 없음, 임시 프로필).
// 한계: 배치 계산(player_overlay.mjs의 w = 12 + 글자수×10, 높이 22)은 16px 기준 그대로라, 작은 글자 대안은 표시 개수를 보수적으로(적게) 잰다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/ux_player_label44.js --check-arg '{"q":1,"times":[934,189,145],"shot":"rec","shotT":934}' --widths 1440 --height 900 --out docs/previews/ux/player-label-44/desktop --app-port 8791 --cdp-port 9341
(async () => {
  const ARG = {"q":1,"times":[189],"modes":["cur"],"shot":"cur","shotT":189};
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  if (ARG.q && ARG.q !== 1) { $('quarter').value = String(ARG.q); $('quarter').dispatchEvent(new Event('change')); await wait(() => v.readyState >= 2, 'q'); await sleep(800); }
  $('layer-panel').open = true; await sleep(100);
  if (!$('player-overlay').checked) $('player-overlay').click();
  $('layer-panel').open = false;
  await wait(() => document.querySelector('.pl-layer') && !document.querySelector('.pl-layer').hidden, 'layer');
  const pdoc = await (await fetch(`/app/auto-v5/players-q${ARG.q || 1}.json`)).json();
  const out = {width: innerWidth, coarse: matchMedia('(pointer: coarse)').matches, scenes: {}};
  if (ARG.fs) { try { window.__minimap?.toggle(); } catch {} await sleep(1200); out.fullscreen = !!document.fullscreenElement; }

  // 대안(점검 페이지 안 흉내)
  const style = document.createElement('style'); document.head.append(style);
  const NUM = s => { const m = s.match(/^✎?(\d+≈?)/); return m ? m[1] : null; };
  let mode = 'cur', obs = null;
  const rewrite = () => { for (const c of document.querySelectorAll('.pl-cap')) { if (c.dataset.orig === undefined) c.dataset.orig = c.textContent; const o = c.dataset.orig, sel = c.classList.contains('sel');
    if (sel) { if (c.textContent !== o) c.textContent = o; c.style.display = ''; continue; }
    if (mode === 'nopos' || mode === 'dot' || mode === 'rec') { const n = NUM(o); if (!n) { c.style.display = 'none'; continue; } c.style.display = ''; if (c.textContent !== n) c.textContent = n; }
    else { c.style.display = ''; if (c.textContent !== o) c.textContent = o; } } };
  const CSS = {
    cur: '',
    small: '.pl-cap{height:16px;padding:0 4px;font:600 11px/14px system-ui,"Malgun Gothic",sans-serif;border-radius:8px}',
    alpha: '.pl-cap{opacity:.55!important}',
    ringonly: '.pl-cap:not(.sel){display:none!important}',
    nopos: '',
    dot: '.pl-cap:not(.sel){height:14px;min-width:14px;padding:0 3px;font:700 10px/12px system-ui,"Malgun Gothic",sans-serif;border-radius:7px}',
    rec: '.pl-cap:not(.sel){height:14px;min-width:14px;padding:0 3px;font:700 10px/12px system-ui,"Malgun Gothic",sans-serif;border-radius:7px;opacity:.85}',
  };
  const setMode = async m => { mode = m; style.textContent = CSS[m]; obs?.disconnect(); obs = new MutationObserver(rewrite); obs.observe(document.querySelector('.pl-layer'), {childList: true, subtree: true}); rewrite(); await sleep(250); rewrite(); };

  const measure = (t) => {
    const vr = v.getBoundingClientRect(), k = Math.min(vr.width / 1280, vr.height / 720), ox = vr.left + (vr.width - 1280 * k) / 2, oy = vr.top + (vr.height - 720 * k) / 2;
    const W = 1280 * k, H = 720 * k - 44;   // 기본 컨트롤 띠 44px 위 영역
    const f = Math.round(t * 25 / 5) * 5;
    const boxes = []; for (const tr of pdoc.tracks) { if (tr.start > f || tr.end < f) continue; const r = tr.s.find(x => x[0] === f); if (r) boxes.push([ox + r[1] * k, oy + r[2] * k, ox + r[3] * k, oy + r[4] * k]); }
    const caps = [...document.querySelectorAll('.pl-cap')].filter(c => c.style.display !== 'none' && getComputedStyle(c).display !== 'none').map(c => { const r = c.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom, c.textContent]; });
    const S = 2; let capPx = 0, bodyPx = 0, both = 0;
    for (let y = oy; y < oy + H; y += S) for (let x = ox; x < ox + W; x += S) {
      const inC = caps.some(c => x >= c[0] && x < c[2] && y >= c[1] && y < c[3]), inB = boxes.some(b => x >= b[0] && x < b[2] && y >= b[1] && y < b[3]);
      if (inC) capPx++; if (inB) bodyPx++; if (inC && inB) both++; }
    const tot = Math.ceil(W / S) * Math.ceil(H / S);
    const hidden = boxes.filter(b => { const a = (b[2] - b[0]) * (b[3] - b[1]); const ov = caps.reduce((s, c) => s + Math.max(0, Math.min(b[2], c[2]) - Math.max(b[0], c[0])) * Math.max(0, Math.min(b[3], c[3]) - Math.max(b[1], c[1])), 0); return ov / a >= 0.2; }).length;
    const capH = caps.length ? Math.round(Math.max(...caps.map(c => c[3] - c[1]))) : 0;
    return {video: {w: Math.round(W), h: Math.round(H + 44), x: Math.round(ox + scrollX), y: Math.round(oy + scrollY)}, players: boxes.length, medBoxH: boxes.length ? Math.round(boxes.map(b => b[3] - b[1]).sort((a, b) => a - b)[boxes.length >> 1]) : 0, rings: document.querySelectorAll('.pl-ring').length,
      caps: caps.length, withNumber: caps.filter(c => /\d/.test(c[4])).length, capH, capAreaPct: +(100 * capPx / tot).toFixed(2), bodyCoveredPct: bodyPx ? +(100 * both / bodyPx).toFixed(1) : 0, playersOver20pct: hidden, texts: caps.map(c => c[4]).slice(0, 8)};
  };
  const modes = ARG.modes || ['cur', 'small', 'alpha', 'ringonly', 'nopos', 'dot', 'rec'];
  for (const t of ARG.times) {
    v.currentTime = t; await wait(() => Math.abs(v.currentTime - t) < .3 && v.readyState >= 2, 'seek'); await sleep(900);
    const res = {};
    for (const m of modes) { await setMode(m); v.currentTime = t + 0.001; await sleep(500); res[m] = measure(t); }
    out.scenes[t] = res;
  }
  // 캡처: 지정 장면·대안
  if (ARG.shotT !== undefined) { await setMode(ARG.shot || 'cur'); v.currentTime = ARG.shotT; await sleep(900); v.currentTime = ARG.shotT + 0.001; await sleep(600);
    if (!document.fullscreenElement) { const vw = document.querySelector('.video-wrap'); scrollTo(0, vw.getBoundingClientRect().top + scrollY - 4); await sleep(300); }
    out.shotState = {mode: ARG.shot || 'cur', t: ARG.shotT, ...measure(ARG.shotT)}; }
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  return out;
})()
