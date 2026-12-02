// #37 UX 점검(product.ux): 대시보드 시안(app/drafts/dashboard-01/)을 앱과 같은 서버에서 열고 배치·지표·넘침·조작 크기를 잰다.
// appcheck는 앱 첫 화면(/)을 열므로, 시안을 화면 전체를 덮는 같은 출처 iframe으로 띄워 잰다(캡처도 iframe이 보인다).
// ARG.seed=true면 임시 프로필의 localStorage에 '시험' 장면·구간을 넣는다(임시 프로필은 실행 뒤 지워진다. 사용자 자료 아님).
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/ux_dashboard_check.js --check-arg '{"q":1,"t":179,"seed":true,"pick":true,"scroll":0}' --widths 1440 --height 1500 --out docs/previews/ux/dashboard-01/desktop --app-port 8791 --cdp-port 9341
(async () => {
  const ARG = {"q":1,"t":179,"seed":true,"pick":true,"scroll":".db-map"};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 900) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(50); } throw Error('timeout ' + label); };
  const KEY = 'lollolfc-local-mvp-v1';
  if (ARG.seed) {
    let saved = null; try { saved = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch {}
    const base = saved?.project || {quarters: {1: {}, 2: {}, 3: {}, 4: {}}};
    const q1 = base.quarters[1] = {...(base.quarters[1] || {})};
    q1.scenes = [{id: 'test-s1', time: 62, title: '시험 장면 1', tag: '수비 전환', note: ''}, {id: 'test-s2', time: 179, title: '시험 장면 2', tag: '공격', note: ''}, {id: 'test-s3', time: 905, title: '시험 장면 3', tag: '세트피스', note: ''}];
    q1.ranges = [{id: 'test-r1', name: '시험 구간 1', a: 170, b: 186, color: 0}, {id: 'test-r2', name: '시험 구간 2', a: 600, b: 640, color: 3}];
    base.quarters[2] = {...(base.quarters[2] || {}), scenes: [{id: 'test-s4', time: 300, title: '시험 장면 4', tag: '슈팅', note: ''}]};
    localStorage.setItem(KEY, JSON.stringify({...(saved || {}), project: base}));
  }
  const t0 = performance.now();
  const fr = document.createElement('iframe');
  fr.src = `/app/drafts/dashboard-01/index.html?q=${ARG.q}`;
  fr.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;border:0;z-index:2147483647;background:#10191e';
  document.body.append(fr); document.documentElement.style.overflow = 'hidden';
  await wait(() => fr.contentWindow.__dash && fr.contentDocument.getElementById('video').readyState >= 1, 'dash');
  const W = fr.contentWindow, D = fr.contentDocument, S = W.__dash, v = D.getElementById('video');
  await wait(() => S.players[ARG.q] !== undefined && S.speed[ARG.q] !== undefined, 'data', 1200);
  const loadMs = Math.round(performance.now() - t0);
  v.currentTime = ARG.t; await wait(() => Math.abs(v.currentTime - ARG.t) < .5 && v.readyState >= 2, 'seek'); await sleep(600);
  if (ARG.pick) { const b = D.querySelector('#pl-list li button'); if (b) { b.click(); await sleep(300); } }
  const rect = s => { const e = D.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return {x: Math.round(r.left), y: Math.round(r.top + W.scrollY), w: Math.round(r.width), h: Math.round(r.height)}; };
  const txt = s => (D.querySelector(s)?.textContent || '').replace(/\s+/g, ' ').trim();
  const out = {width: W.innerWidth, coarse: W.matchMedia('(pointer: coarse)').matches, loadMs, quarter: S.q, time: +v.currentTime.toFixed(2)};
  out.layout = Object.fromEntries(['.db-head', '.db-kpis', '.db-video', '.video-wrap', '#tl', '.db-map', '.db-players', '.db-flow', '.db-scenes'].map(s => [s, rect(s)]));
  out.docHeight = D.documentElement.scrollHeight;
  out.overflowX = D.documentElement.scrollWidth - W.innerWidth;
  out.kpis = Object.fromEntries([...D.querySelectorAll('.kpi')].map(k => [k.id, {v: txt('#' + k.id + ' .kpi-v'), s: txt('#' + k.id + ' .kpi-s')}]));
  out.flowRows = [...D.querySelectorAll('.flow-row:not(.flow-headrow)')].map(r => r.textContent.replace(/\s+/g, ' ').trim());
  out.mapDots = D.querySelectorAll('#pitch-dots > *').length; out.mapSusDots = D.querySelectorAll('#pitch-dots .sus').length;
  out.playerRows = D.querySelectorAll('#pl-list li button').length; out.playerCount = txt('#pl-count');
  out.detail = txt('#pl-detail').slice(0, 300); out.trail = D.querySelectorAll('#pitch-trail polyline').length; out.spark = D.querySelectorAll('#pl-detail .spark').length;
  out.scenes = {items: D.querySelectorAll('#sc-list li button').length, chips: [...D.querySelectorAll('#sc-chips button')].map(b => b.textContent), empty: txt('#sc-list .empty').slice(0, 120)};
  out.timeline = {pins: D.querySelectorAll('#tl-svg path').length, rangeBands: D.querySelectorAll('#tl-svg > rect').length - 2, axis: [...D.querySelectorAll('#tl-axis span')].map(s => s.textContent).join(' ')};
  out.experiment = {ballDefault: D.getElementById('exp-ball').checked, expTags: D.querySelectorAll('.tag.exp').length};
  // 조작 크기(보이는 것만): 가장 작은 높이·너비
  const ctrls = [...D.querySelectorAll('button, summary, input, [role=slider], [role=tab]')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !e.closest('[hidden]') && !(e.closest('details:not([open])') && !e.closest('summary')); });
  const sizes = ctrls.map(e => { const r = e.getBoundingClientRect(); const c = e.closest('label') || e; const cr = c.getBoundingClientRect(); return {id: e.id || e.textContent.trim().slice(0, 12) || e.tagName, w: Math.round(Math.max(r.width, cr.width)), h: Math.round(Math.max(r.height, cr.height))}; });
  out.controls = {count: sizes.length, minH: Math.min(...sizes.map(s => s.h)), under44: sizes.filter(s => s.h < 44 || s.w < 44).map(s => `${s.id}:${s.w}x${s.h}`).slice(0, 20)};
  // 기존 앱의 #36 디버그 낱말이 시안 화면에 있는지
  const vis = [...D.querySelectorAll('body *')].filter(e => e.children.length === 0 && e.getBoundingClientRect().width > 0).map(e => e.textContent).join(' ');
  out.debugWords = Object.fromEntries(['v5', 'B2t', 'fps', '프레임', 'auto-board', '추적 번호', '로컬 예제', 'track'].map(w => [w, vis.split(w).length - 1]));
  // 캡처 위치
  if (ARG.scroll && ARG.scroll !== "0") { const target = D.querySelector(ARG.scroll); if (target) W.scrollTo(0, target.getBoundingClientRect().top + W.scrollY - 8); await sleep(300); }
  out.scrollY = Math.round(W.scrollY);
  return out;
})()
