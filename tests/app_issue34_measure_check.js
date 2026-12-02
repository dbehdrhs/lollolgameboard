// #34 보정 시간 자동 측정(설계 4.3의 '자동 실행 값' = 하한 참고, 사람 시간 아님). 링 신뢰 클릭 → '7' → Enter(번호만) 10회,
// 링 클릭 → '7' → 포지션 MF 클릭 → Enter(번호+포지션) 4회. 기록은 identityFixes[].ms(링 pointerdown → 저장)와 ?measure=1 화면 구석.
// __CHECK_ARG__ = {q: 1, t: 179}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(400);
  history.replaceState(null, '', '/?measure=1');
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(400); }
  v.pause(); $('time-input').value = ARG.t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - ARG.t) < .06, 'seek'); await sleep(300);
  $('player-overlay').click(); await wait(() => document.querySelectorAll('.pl-ring').length > 0, 'rings', 400); await sleep(400);
  const core = await import('/app/player_core.mjs');
  v.scrollIntoView({block: 'start'}); await sleep(200);
  const centers = () => [...document.querySelectorAll('.pl-ring')].map(g => { const r = g.querySelector('polygon,ellipse').getBoundingClientRect(); return {key: g.dataset.key, x: r.left + r.width / 2, y: r.top + r.height / 2}; });
  const radius = out.coarse ? 44 : 32;
  const clear = centers().filter(c => { const r = core.pickRing(centers(), c.x, c.y, radius, 10); return r.pick === c.key && !r.ambiguous.length; });   // 선택지 없이 바로 열리는 링
  out.rings = centers().length; out.clearRings = clear.length;
  const proj = () => { try { const d = JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || 'null'); return d?.project || d; } catch { return null; } };
  const K = (k, code, vk, text) => ({kind: 'key', key: k, code, vk, text, wait: 40});
  const ring = i => { const c = clear[i % clear.length]; return {kind: out.coarse ? 'tap' : 'click', x: c.x, y: c.y, wait: 300}; };
  const plan = [];
  for (let i = 0; i < 10; i++) plan.push(() => [ring(i), K('7', 'Digit7', 55, '7'), K('Enter', 'Enter', 13, '\r')]);
  for (let i = 0; i < 4; i++) {
    plan.push(() => [ring(10 + i), K('7', 'Digit7', 55, '7')]);
    plan.push(() => { const lab = document.querySelector('.pl-pop input[name=pos][value=MF]')?.closest('label'); const r = lab.getBoundingClientRect(); return [{kind: out.coarse ? 'tap' : 'click', x: r.left + r.width / 2, y: r.top + r.height / 2, wait: 60}, K('Enter', 'Enter', 13, '\r')]; });
  }
  let i = 0;
  window.__checkContinue = async () => {
    try {
      await sleep(250);
      (out.steps ||= []).push({i, fixes: (proj()?.quarters?.[ARG.q]?.identityFixes || []).length, pop: !!document.querySelector('.pl-pop'), chooser: !!document.querySelector('.pl-chooser'), err: document.querySelector('.pl-pop .pl-err')?.textContent || '', focus: (document.activeElement?.name || document.activeElement?.className || document.activeElement?.tagName || '').toString().slice(0, 20), head: document.querySelector('.pl-pop .pl-pop-h')?.textContent.slice(0, 30) || '', num: document.querySelector('.pl-pop [name=num]')?.value ?? null, target: clear[(i - 1) % clear.length] ? [clear[(i - 1) % clear.length].key, Math.round(clear[(i - 1) % clear.length].x), Math.round(clear[(i - 1) % clear.length].y)] : null});
      if (i < plan.length) return {__input: plan[i++]()};
      const fx = proj()?.quarters?.[ARG.q]?.identityFixes || [];
      const pick = f => fx.filter(f).map(x => x.ms).sort((a, b) => a - b), med = a => a.length ? (a[(a.length - 1) >> 1] + a[a.length >> 1]) / 2 : null;
      const num = pick(x => !x.position), pos = pick(x => x.position);
      out.fixes = fx.length; out.numberOnly = {n: num.length, ms: num, medianMs: med(num)}; out.withPosition = {n: pos.length, ms: pos, medianMs: med(pos)};
      out.allSeven = fx.every(x => x.number === 7); out.measureBox = document.getElementById('pl-measure')?.textContent || null;
      out.paused = v.paused; out.overflowX = document.documentElement.scrollWidth - innerWidth;
      return out;
    } catch (e) { out.error = String(e); return out; }
  };
  return window.__checkContinue();
})()
