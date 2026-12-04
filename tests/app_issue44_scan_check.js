// #44 가림 훑기: 기본 '번호만' 상태로 쿼터마다 step초 간격으로 보며 전체 캡슐 0, 배지 면적·몸 가림·띠 겹침·배지끼리 겹침·배지-자기 링 거리를 센다
// 보호 구간 300–310·600–610초는 건너뛴다. arg {"step":20,"fs":true}(fs = 영상 칸을 화면 전체로, 전체 화면 흉내). docs/design/player-label-44.md 9.4
(async () => {
  const ARG = __CHECK_ARG__, {$, sleep} = __CHECK_LIB__, v = $('video');
  // 시간이 다 돼도 멈추지 않고 다음 시각으로 넘어가야 해서 check_lib의 wait(시간 초과 시 예외) 대신 false를 돌려준다
  const wait = async (p, n = 400) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } return false; };
  await wait(() => v.readyState >= 2 && v.duration > 0); await sleep(800);
  try { localStorage.removeItem('lollolfc.playerLabels'); } catch {}
  $('layer-panel').open = true; await sleep(100); if (!$('player-overlay').checked) $('player-overlay').click(); $('layer-panel').open = false;
  await wait(() => document.querySelector('.pl-layer') && !document.querySelector('.pl-layer').hidden);
  if (ARG.fs) { const w = document.querySelector('.video-wrap'); Object.assign(w.style, {position: 'fixed', left: '0', top: '0', width: '100vw', height: '100vh', zIndex: '60', background: '#000', margin: '0', maxWidth: 'none'}); v.style.width = '100%'; v.style.height = '100%'; v.style.maxHeight = 'none'; await sleep(500); }   // dev #44 2회차: 전체 화면 흉내(배지가 보이는 크기)
  const out = {width: innerWidth, rows: [], agg: {}};
  for (const q of [1, 2, 3, 4]) {
    if ($('quarter').value !== String(q)) { $('quarter').value = String(q); $('quarter').dispatchEvent(new Event('change')); await wait(() => v.readyState >= 2); await sleep(900); }
    const doc = await (await fetch(`/app/auto-v5/players-q${q}.json`)).json();
    for (let t = 10; t < v.duration - 5; t += ARG.step) {
      if ((t >= 299 && t <= 311) || (t >= 599 && t <= 611)) continue;
      v.currentTime = t; await wait(() => Math.abs(v.currentTime - t) < .3 && v.readyState >= 2 && !v.seeking); await sleep(350);
      const vr = v.getBoundingClientRect(), k = Math.min(vr.width / 1280, vr.height / 720), ox = vr.left + (vr.width - 1280 * k) / 2, oy = vr.top + (vr.height - 720 * k) / 2;
      const band = oy + 720 * k - 44, f = Math.round(t * 25 / 5) * 5, area = 1280 * k * (720 * k - 44);
      const boxes = [], bkeys = []; for (const tr of doc.tracks) { if (tr.start > f || tr.end < f) continue; const r = tr.s.find(x => x[0] === f); if (r) { boxes.push([ox + r[1] * k, oy + r[2] * k, ox + r[3] * k, oy + r[4] * k]); bkeys.push(String(tr.key)); } }
      const caps = [...document.querySelectorAll('.pl-cap')].map(c => { const r = c.getBoundingClientRect(); return {r: [r.left, r.top, r.right, r.bottom], badge: c.classList.contains('pl-badge'), txt: c.textContent, key: c.dataset.key, fs: parseFloat(getComputedStyle(c).fontSize)}; });
      const inter = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
      const capA = caps.reduce((s, c) => s + (c.r[2] - c.r[0]) * (c.r[3] - c.r[1]), 0);
      const maxBody = boxes.length ? Math.max(0, ...boxes.map(b => caps.reduce((s, c) => s + inter(b, c.r), 0) / Math.max(1, (b[2] - b[0]) * (b[3] - b[1])))) : 0;
      const own = (c, i) => c.key && c.key.split(':').slice(-2).join(':') === bkeys[i];
      const maxOther = boxes.length ? Math.max(0, ...boxes.map((b, i) => caps.filter(c => !own(c, i)).reduce((s, c) => s + inter(b, c.r), 0) / Math.max(1, (b[2] - b[0]) * (b[3] - b[1])))) : 0;
      let capOverlap = 0; for (let i = 0; i < caps.length; i++) for (let j = i + 1; j < caps.length; j++) if (inter(caps[i].r, caps[j].r) > 0.5) capOverlap++;
      const dist = caps.filter(c => c.badge).map(c => { const rr = document.querySelector(`.pl-ring[data-key="${c.key}"]`)?.getBoundingClientRect(); return rr ? Math.round(Math.hypot((c.r[0] + c.r[2]) / 2 - (rr.left + rr.width / 2), (c.r[1] + c.r[3]) / 2 - (rr.top + rr.height / 2)) - rr.width / 2) : null; });
      const offVideo = caps.filter(c => c.r[0] < ox - .5 || c.r[2] > ox + 1280 * k + .5 || c.r[1] < oy - .5).length;
      out.rows.push({q, t, players: boxes.length, rings: document.querySelectorAll('.pl-ring').length, caps: caps.length, full: caps.filter(c => !c.badge).length, badges: caps.filter(c => c.badge).map(c => c.txt),
        fs: [...new Set(caps.map(c => c.fs))], areaPct: +(100 * capA / area).toFixed(2), maxBodyPct: +(100 * maxBody).toFixed(1), maxOtherPct: +(100 * maxOther).toFixed(1), inBand: caps.filter(c => c.r[3] > band + .5).length, capOverlap, offVideo, distBeyondRing: dist});
    }
  }
  const R = out.rows; out.agg = {scenes: R.length, withBadge: R.filter(r => r.badges.length).length, maxBadges: Math.max(...R.map(r => r.badges.length)), fullTotal: R.reduce((s, r) => s + r.full, 0),
    maxArea: Math.max(...R.map(r => r.areaPct)), over05: R.filter(r => r.areaPct > 0.5).map(r => `${r.q}Q${r.t}:${r.areaPct}`), maxBody: Math.max(...R.map(r => r.maxBodyPct)),
    maxOther: Math.max(...R.map(r => r.maxOtherPct)), other2: R.filter(r => r.maxOtherPct > 2).map(r => `${r.q}Q${r.t}:${r.maxOtherPct}`), other20: R.filter(r => r.maxOtherPct > 20).length, body2: R.filter(r => r.maxBodyPct > 2).map(r => `${r.q}Q${r.t}:${r.maxBodyPct}`), inBand: R.reduce((s, r) => s + r.inBand, 0), capOverlap: R.reduce((s, r) => s + r.capOverlap, 0), offVideo: R.reduce((s, r) => s + r.offVideo, 0),
    maxDist: Math.max(0, ...R.flatMap(r => r.distBeyondRing.filter(x => x != null))), texts: [...new Set(R.flatMap(r => r.badges))], fonts: [...new Set(R.flatMap(r => r.fs))]};
  out.external = performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin));
  return out;
})()
