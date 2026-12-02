// #34 영상 위 선수 표시(UI A·B·C) 확인. 설계 수락 기준 AC1·2·4·5·6·9(일부)·10·11·16·17. DOM 확인은 화면 사용성 확인이고 인식 정확도 판정이 아니다.
// __CHECK_ARG__ = {q: 1, t: 179}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const R = e => { const r = e.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(500);
  const fetched = () => performance.getEntriesByType('resource').map(e => e.name.split('/').pop()).filter(n => n.startsWith('players-'));
  out.defaultOff = {checked: $('player-overlay').checked, layerHidden: document.querySelector('.pl-layer')?.hidden, panelHidden: $('player-panel').hidden, fetched: fetched()};
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(400); }
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek'); await sleep(300); };
  await seek(ARG.t);
  $('player-overlay').click();
  await wait(() => document.querySelectorAll('.pl-hit').length > 0, 'players', 400); await sleep(300);
  const core = await import('/app/player_core.mjs');
  const doc = await (await fetch(`/app/auto-v5/players-q${ARG.q}.json`)).json();
  const ix = core.indexPlayers(doc);
  const f = Math.round(v.currentTime * 25);
  const people = core.playersAt(ix, f);
  const hitsEls = [...document.querySelectorAll('.pl-hit')];
  out.ac1 = {frame: f, dataPeople: people.length, hits: hitsEls.length, rings: document.querySelectorAll('.pl-ring').length};
  // AC2: 링 중심(누를 자리 아래 끝 근처) 대 박스 하단 중앙. SVG 다각형/타원 중심을 직접 잰다
  const vr = v.getBoundingClientRect(), k = Math.min(vr.width / 1280, vr.height / 720), ox = (vr.width - 1280 * k) / 2, oy = (vr.height - 720 * k) / 2;
  const dists = [];
  for (const g of document.querySelectorAll('.pl-ring')) {
    const p = people.find(x => x.t.key === g.dataset.key); if (!p) continue;
    const shp = g.querySelector('polygon,ellipse'); let cx, cy;
    if (shp.tagName === 'ellipse') { cx = +shp.getAttribute('cx'); cy = +shp.getAttribute('cy'); }
    else { const pts = shp.getAttribute('points').split(' ').map(s => s.split(',').map(Number)); cx = pts.reduce((a, q) => a + q[0], 0) / pts.length; cy = pts.reduce((a, q) => a + q[1], 0) / pts.length; }
    const ex = ox + (p.s[1] + p.s[3]) / 2 * k, ey = oy + p.s[4] * k;
    dists.push(Math.hypot(cx - ex, cy - ey) / k);
  }
  out.ac2 = {n: dists.length, maxVideoPx: dists.length ? +Math.max(...dists).toFixed(2) : null, perspRings: document.querySelectorAll('.pl-ring polygon').length / 2};
  // AC4: 캡슐 글자 16px, 겹친 쌍 0, 상한
  const caps = [...document.querySelectorAll('.pl-cap')].map(R);
  let overlap = 0; for (let i = 0; i < caps.length; i++) for (let j = i + 1; j < caps.length; j++) { const a = caps[i], b = caps[j]; if (a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h) overlap++; }
  out.ac4 = {caps: caps.length, overlapPairs: overlap, font: document.querySelector('.pl-cap') ? getComputedStyle(document.querySelector('.pl-cap')).fontSize : null, texts: [...document.querySelectorAll('.pl-cap')].slice(0, 8).map(e => e.textContent)};
  // AC5: 이름 없음(명단 없음)
  out.ac5 = {note: $('player-panel').querySelector('.pl-note').textContent.slice(0, 40)};
  // AC6: 목록에서 선택 → 영상 링 선택, 다른 링 0.2
  const row = $('player-panel').querySelector('.pl-row'); const key = row?.dataset.key; row?.click(); await sleep(250);
  out.ac6 = {key, ringSel: !!document.querySelector(`.pl-ring.sel[data-key="${key}"]`), rowSel: !!document.querySelector(`.pl-row.sel[data-key="${key}"]`),
    otherOpacity: [...document.querySelectorAll('.pl-ring:not(.sel)')].slice(0, 3).map(g => g.getAttribute('opacity')), detail: $('player-panel').querySelector('.pl-detail').textContent.slice(0, 80),
    trailLines: document.querySelectorAll('.pl-trail line').length, distLabels: document.querySelectorAll('.pl-dist-label').length, sus: core.susAt(ix, f)};
  // AC9(일부): 포지션 FW 필터 → 포지션 미확정은 숨김, 선택한 선수는 남음
  $('player-panel').querySelector('[data-pos=FW]').click(); await sleep(200);
  out.ac9 = {fwHits: document.querySelectorAll('.pl-hit').length, selectedStill: !!document.querySelector(`.pl-hit[data-key="${key}"]`)};
  $('player-panel').querySelector('[data-pos=all]').click(); await sleep(200);
  // C 보정: 선택한 선수 링을 신뢰 클릭
  const hb = document.querySelector(`.pl-hit[data-key="${key}"]`) || document.querySelector('.pl-hit');
  hb.scrollIntoView({block: 'center'}); await sleep(200);
  const r = hb.getBoundingClientRect();
  out.fixTarget = {key: hb.dataset.key, frame: f, trackEnd: ix.tracks.find(t => t.key === hb.dataset.key)?.end};
  v.play().catch(() => {}); await sleep(200); out.playingBefore = !v.paused;
  const stages = [
    async () => ({__input: [{kind: 'click', x: r.left + r.width / 2, y: r.top + r.height - 4, wait: 400}]}),
    async () => {
      const ch = document.querySelector('.pl-chooser');   // 겹친 자리면 선택지에서 목표 추적을 고른다(결함 ① 수정 뒤 동작)
      out.chooserShown = !!ch;
      if (ch) { const b = [...ch.querySelectorAll('button')].find(x => x.textContent.endsWith('추적 ' + out.fixTarget.key)); out.chooserHadTarget = !!b; b?.click(); await sleep(200); }
      const pop = document.querySelector('.pl-pop');
      out.ac11 = {popover: !!pop, pausedOnOpen: v.paused, focusNum: document.activeElement?.name === 'num', range: pop?.querySelector('.pl-range')?.textContent};
      return {__input: [{kind: 'key', key: '7', code: 'Digit7', vk: 55, text: '7', wait: 80}, {kind: 'key', key: 'Enter', code: 'Enter', vk: 13, text: '\r', wait: 500}]};
    },
    async () => {
      const proj = JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || 'null');
      const fx = (proj?.project || proj)?.quarters?.[ARG.q]?.identityFixes || [];
      const last = fx[fx.length - 1];
      out.ac10 = {saved: fx.length, last, popClosed: !document.querySelector('.pl-pop'), resumed: !v.paused, notice: $('notice').textContent.slice(0, 60),
        fixedKeyIsTarget: last ? last.key.endsWith('|' + out.fixTarget.key) : null, rangeMatchesTrackEnd: last ? last.toFrame === ix.tracks.find(t => 'auto-board-v4|' + t.key === last.key)?.end : null};
      v.pause(); await sleep(200);
      const capNow = [...document.querySelectorAll('.pl-cap')].map(e => e.textContent);
      out.ac10.capCorrectedShown = capNow.some(t => t.startsWith('✎7'));
      // 이전 시각은 그대로
      await seek(Math.max(0, (out.fixTarget.frame - 10) / 25));
      const ixfix = fx;
      const fk = last ? last.key.split('|')[1] : out.fixTarget.key, t = ix.tracks.find(x => x.key === fk);
      out.ac10.beforeUnchanged = t ? core.identityAt(t, out.fixTarget.frame - 10, ixfix).status !== 'corrected' : null;
      out.ac10.otherTrackUnchanged = ix.tracks.filter(x => x.key !== fk).every(x => core.identityAt(x, out.fixTarget.frame, ixfix).status !== 'corrected');
      // 작전 구상 모드에서는 숨김
      $('tactics-mode').click(); await sleep(250); out.tacticsHidden = document.querySelector('.pl-layer').hidden; $('analysis-mode').click(); await sleep(250);
      out.ac17 = {overflowX: document.documentElement.scrollWidth - innerWidth};
      out.fetched = fetched();
      return out;
    },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { return await stages[i++](); } catch (e) { out.error = String(e); return out; } };
  return window.__checkContinue();
})()
