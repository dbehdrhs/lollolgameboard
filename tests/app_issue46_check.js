// #46 영상 펴서 보기(탑뷰) 점검. __CHECK_ARG__ = {"scenes":[30,179,934],"susScene":420,"play":4} (--app-query dev=1)
// PM 결정(12-04): 보정 점검 개발 도구. 칸은 개발 패널(?dev=1)에만. {"service":true}(dev 없이)는 서비스 화면에 칸·층·탑뷰 자료 받기가 0인지만 본다.
// 1 켜기·끄기, 2 재생·탐색·배속·A–B에 맞춰 바뀜 + 프레임 처리 시간, 3 경기장 선 오차(보정 정상 장면 3곳: 독립 h로 투영한 선 위 점이 펴진 화면에서 몇 m 어긋나는지),
// 4 보정 의심 장면 안내, 5 링크 재생(YouTube)에서는 쓰지 않음, 6 기본 조작·가로 넘침·외부 요청.
(async () => { const OUT = {}; try { return await (async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const out = {width: innerWidth, cw: document.documentElement.clientWidth};
  if (ARG.service) {   // 서비스 화면: 요소·단축키(없음)·자료 받기 0
    await sleep(1500); const box = $('topview-video'), lab = box?.closest('label');
    const r = {toggleVisible: !!box && box.getBoundingClientRect().width > 0 && !box.closest('[data-feat-off]') && getComputedStyle(box.closest('details') || box).display !== 'none', featOff: !!lab?.hasAttribute('data-feat-off'), devPanelShown: getComputedStyle($('dev-panel')).display !== 'none',
      layers: document.querySelectorAll('.tv-layer,.tv-canvas').length, api: !!window.__topview, state: window.__features?.state('topview-video')};   // 탑뷰를 만들지 않으므로(api 없음) 탑뷰의 자료 받기도 없다
    r.pass = !r.toggleVisible && !r.devPanelShown && r.layers === 0 && !r.api;   // 라이브 설정은 state hidden·featOff, 개발 설정(8790)은 experimental이지만 개발 모드가 아니라 만들지 않음
    return r;
  }
  const T = await import('/app/topview_core.mjs');
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  const vis = el => { if (!el || el.closest('[hidden]') || el.closest('[data-feat-off]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const tabStops = () => [...document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]')].filter(el => el.tabIndex >= 0 && !el.disabled && vis(el) && el.id !== 'video' && !el.closest('#tokens') && !el.closest('[inert]')).length;
  out.tab0 = tabStops();
  const tv = window.__topview, layer = document.querySelector('.tv-layer'), canvas = document.querySelector('.tv-canvas');
  out.supported = tv?.supported; ok(tv && tv.supported, '0 WebGL 지원');
  const seek = async t => { v.currentTime = t; await wait(() => Math.abs(v.currentTime - t) < .05 && !v.seeking && v.readyState >= 2, 'seek ' + t); await sleep(500); };
  const nonBlank = () => { const c = document.createElement('canvas'); c.width = 64; c.height = 41; const x = c.getContext('2d'); x.drawImage(canvas, 0, 0, 64, 41); const d = x.getImageData(0, 0, 64, 41).data; let n = 0, bg = 0; for (let i = 0; i < d.length; i += 4) { n++; if (Math.abs(d[i] - 13) < 6 && Math.abs(d[i + 1] - 26) < 6 && Math.abs(d[i + 2] - 31) < 6) bg++; } return +(1 - bg / n).toFixed(3); };
  // 1 켜기
  $('dev-panel').open = true; await sleep(100); const box = $('topview-video'); out.toggleVisible = vis(box); box.click(); $('dev-panel').open = false; await sleep(300);
  ok(out.toggleVisible && tv.on && !layer.hidden, '1 개발 패널 칸으로 켜짐');
  out.expNote = $('exp-note-video').textContent; ok(/보정 점검/.test(out.expNote), '1 영상 위 안내 한 줄');
  // 3 선 오차(보정 정상 장면): 지면 선 위 점 G → 독립 h(players-q1.json)로 영상 점 p → 펴진 화면은 p를 Hfit⁻¹(p)에 놓는다 → |Hfit⁻¹(p) − G| (m)
  const hs = (await (await fetch('/app/auto-v5/players-q1.json')).json()).h;
  const inv = H => { const [a, b, c, d, e, f, g, h, i] = H; return [e * i - f * h, -(b * i - c * h), b * f - c * e, -(d * i - f * g), a * i - c * g, -(a * f - c * d), d * h - e * g, -(a * h - b * g), a * e - b * d]; };
  out.scenes = {};
  for (const t of ARG.scenes) {
    await seek(t); await sleep(300);
    const f = Math.floor(t * 25 + 1e-6), last = window.__topviewLast, h = hs[String(f - f % 5)];
    const doc = await (await fetch(`/app/auto-v5/field-q1-${String(Math.floor(f / 1500) * 1500).padStart(6, '0')}.json`)).json(); const fr = doc.frames.find(x => x.i === f), m = T.frameMapping(fr, doc), Hi = inv(m.H), d = doc.dims_assumed;
    const pts = []; for (let X = 0; X <= d.length; X += 2.5) for (const Y of [-25.2, -20.16, 0, 20.16, 25.2]) pts.push([X, Y]); for (let Y = -25; Y <= 25; Y += 2.5) pts.push([d.length / 2, Y], [16.5, Y], [d.length - 16.5, Y]);
    const errs = []; for (const [X, Y] of pts) { const p = T.applyH(h, X, Y); if (p[0] < 0 || p[0] > 1280 || p[1] < 0 || p[1] > 720) continue; const g = T.applyH(Hi, p[0], p[1]); errs.push(Math.hypot(g[0] - X, g[1] - Y)); }
    errs.sort((a, b) => a - b);
    const pxPerM = document.querySelector('.tv-box').getBoundingClientRect().width / 105 * T.boardScale(d);
    out.scenes[t] = {frameShown: last?.f, sus: last?.sus, resid: last?.resid, pts: errs.length, medM: +errs[errs.length >> 1].toFixed(2), p90M: +errs[Math.floor(errs.length * .9)].toFixed(2), medPx: +(errs[errs.length >> 1] * pxPerM).toFixed(1), nonBlank: nonBlank(), status: document.querySelector('.tv-status').textContent};
    ok(last?.f === f, `2 ${t}초 탐색에 맞춘 프레임 ${last?.f} ≠ ${f}`);
    ok(out.scenes[t].nonBlank > 0.2, `1 ${t}초 화면이 비어 있음`);
  }
  // 4 보정 의심 장면
  await seek(ARG.susScene); out.sus = {status: document.querySelector('.tv-status').textContent, last: window.__topviewLast}; ok(/보정 불확실/.test(out.sus.status), '4 보정 의심 안내');
  // 2 재생·배속·A–B·처리 시간
  await seek(ARG.scenes[1]); tv.resetStats(); v.playbackRate = 1; await v.play().catch(() => {}); await sleep(ARG.play * 1000);
  out.play1 = {stats: tv.stats(), follow: Math.abs((window.__topviewLast?.f ?? -99) / 25 - v.currentTime)}; ok(out.play1.stats.n > ARG.play * 10, '2 재생 중 프레임마다 그림 ' + out.play1.stats.n); ok(out.play1.follow < 0.25, '2 재생 따라감 ' + out.play1.follow);
  v.playbackRate = 2; await sleep(1500); out.play2 = {follow: Math.abs((window.__topviewLast?.f ?? -99) / 25 - v.currentTime)};
  { const ps = $('play-state'), cs = getComputedStyle(ps); out.playState = {hidden: ps.hidden, visibility: cs.visibility, z: +cs.zIndex, layerZ: +getComputedStyle(layer).zIndex, text: ps.textContent}; ok(!ps.hidden && cs.visibility === 'visible' && out.playState.z > out.playState.layerZ && /2×/.test(ps.textContent), '2 펴서 보기 중에도 재생 상태(배속) 표시 ' + JSON.stringify(out.playState)); } ok(out.play2.follow < 0.3, '2 2배속 따라감 ' + out.play2.follow); v.playbackRate = 1;
  v.pause(); await sleep(200);
  const t0 = v.currentTime; v.focus(); for (const [k, dt] of [['[', 0], [']', 2]]) { if (dt) { v.currentTime = t0 + dt; await wait(() => !v.seeking, 'ab'); } document.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true})); await sleep(150); }
  await v.play().catch(() => {}); await sleep(3200); v.pause(); await sleep(300);
  out.ab = {t: +v.currentTime.toFixed(2), a: +t0.toFixed(2), shown: window.__topviewLast?.f / 25, inLoop: v.currentTime >= t0 - .1 && v.currentTime <= t0 + 2.1};
  ok(out.ab.inLoop && Math.abs(out.ab.shown - v.currentTime) < .1, '2 A–B 반복 중 따라감 ' + JSON.stringify(out.ab));
  out.statsMs = tv.stats(); $('ab-clear')?.click(); await sleep(200);   // 점검이 만든 A–B 구간을 지운다(기본 조작 수 비교)
  // 5 링크 재생에서는 쓰지 않음(YouTube 재생 중을 흉내: __yt.active)
  const yt = window.__yt, act = yt.active; yt.active = () => true; tv.set(false); tv.set(true); out.yt = {on: tv.on, notice: $('notice').textContent}; yt.active = act;
  ok(!out.yt.on && /YouTube/.test(out.yt.notice), '5 링크 재생에서는 켜지지 않음');
  // 끄기
  tv.set(true); await sleep(200); tv.set(false); await sleep(200); out.offHidden = layer.hidden; ok(out.offHidden && !box.checked, '1 끄기');
  out.tab1 = tabStops(); ok(out.tab1 === out.tab0, `6 기본 조작 ${out.tab0}→${out.tab1}`);
  out.overflowX = document.documentElement.scrollWidth - document.documentElement.clientWidth; ok(out.overflowX <= 0, '6 가로 넘침');
  out.external = performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin)); ok(!out.external.length, '6 외부 요청');
  // 캡처용: 마지막 장면을 켜 둔 채 끝낸다
  if (ARG.shotT) { await seek(ARG.shotT); tv.set(true); await sleep(600); document.querySelector('.video-wrap').scrollIntoView({block: 'start'}); await sleep(300); }
  out.fails = fails; out.pass = !fails.length;
  return out;
})(); } catch (e) { return {error: String(e && e.stack || e)}; } })()
