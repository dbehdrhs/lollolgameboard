// #34 작전판 표식 선택(설계 3.1-3, AC6): 영상 위 선수 표시를 켠 뒤 작전판 사람 표식을 신뢰 클릭하면 영상 링·목록 행·표식이 같은 선수를 고른다.
// 다시 누르면 해제. 영상 링을 고르면 작전판 표식도 따라간다. 표시를 끄면 판 클릭은 기존 동작(선택 없음).
// __CHECK_ARG__ = {q: 1, t: 179}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(400);
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(400); }
  v.pause(); $('time-input').value = ARG.t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - ARG.t) < .06, 'seek'); await sleep(300);
  $('player-overlay').click(); await wait(() => document.querySelectorAll('.pl-ring').length > 0, 'rings', 400); await sleep(500);
  const ringKeys = new Set([...document.querySelectorAll('.pl-ring')].map(g => g.dataset.key));
  const markers = () => [...document.querySelectorAll('#pitch .auto-marker.person[data-key]')];
  // 판에서 고를 표식: 영상 링이 있는 추적이고, 다른 표식과 가장 멀리 떨어진 것
  const cands = markers().filter(m => ringKeys.has(m.dataset.key)).map(m => { const r = m.getBoundingClientRect(); return {key: m.dataset.key, x: r.left + r.width / 2, y: r.top + r.height / 2}; });
  const all = markers().map(m => { const r = m.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; });
  for (const c of cands) c.gap = Math.min(...all.filter(a => a.x !== c.x || a.y !== c.y).map(a => Math.hypot(a.x - c.x, a.y - c.y)));
  cands.sort((a, b) => b.gap - a.gap);
  out.markers = markers().length; out.matching = cands.length;
  $('pitch').scrollIntoView({block: 'center'}); await sleep(250);
  const pos = k => { const m = document.querySelector(`#pitch .auto-marker.person[data-key="${k}"]`); const r = m.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; };
  const target = cands[0];
  const state = k => ({overlaySel: window.__playerOverlay?.selected ?? null, ringSel: !!document.querySelector(`.pl-ring.sel[data-key="${k}"]`), rowSel: !!document.querySelector(`.pl-row.sel[data-key="${k}"]`),
    markerSel: !!document.querySelector(`#pitch .auto-marker.pl-board-sel[data-key="${k}"]`), dimMarkers: document.querySelectorAll('#pitch .auto-marker.pl-board-dim').length,
    otherRingOpacity: [...document.querySelectorAll(`.pl-ring:not([data-key="${k}"])`)].slice(0, 2).map(g => g.getAttribute('opacity')), tokens: document.querySelectorAll('#tokens .token').length, paused: v.paused});
  const click = p => ({kind: out.coarse ? 'tap' : 'click', x: p.x, y: p.y, wait: 400});
  const stages = [
    async () => { out.target = target; return {__input: [click(pos(target.key))]}; },
    async () => { out.afterBoardClick = state(target.key); return {__input: [click(pos(target.key))]}; },
    async () => {
      out.afterSecondClick = state(target.key);
      // 영상 링에서 다른 선수를 고르면 판 표식이 따라간다(목록 행으로 고름)
      const other = cands[1]?.key; const row = document.querySelector(`.pl-row[data-key="${other}"]`); row?.click(); await sleep(300);
      out.afterListSelect = {key: other, ...state(other)};
      row?.click(); await sleep(200);
      // 표시를 끄면 판 클릭은 기존 동작: 선수 선택 없음
      $('player-overlay').click(); await sleep(300); $('pitch').scrollIntoView({block: 'center'}); await sleep(200);
      const m = document.querySelector('#pitch .auto-marker.person[data-key]'); const r = m.getBoundingClientRect();
      return {__input: [click({x: r.left + r.width / 2, y: r.top + r.height / 2})]};
    },
    async () => { out.overlayOff = {selected: window.__playerOverlay?.selected ?? null, boardSel: document.querySelectorAll('#pitch .pl-board-sel').length, notice: $('notice').textContent.slice(0, 40)}; out.overflowX = document.documentElement.scrollWidth - innerWidth; return out; },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { return await stages[i++](); } catch (e) { out.error = String(e); return out; } };
  return window.__checkContinue();
})()
