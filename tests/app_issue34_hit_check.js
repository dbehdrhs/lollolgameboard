// #34 결함 ①·② 다시 확인: (1) 정지 화면에서 각 선수 링 중심을 눌렀을 때(그 자리 맨 위 요소에 클릭) 의도한 추적의 보정 창이 열리는지
// (애매하면 선택지에서 그 추적을 고름), (2) 보정 창을 연 채 쿼터를 바꾸면 창이 닫히고 저장 0건, 선택 해제, (3) 보정 의심 프레임에서 궤적·점선은 보이고 m 글자는 0.
// __CHECK_ARG__ = {scenes: [[1,179],[1,146],[3,183]], susScene: [3,181]}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches, scenes: []};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(400);
  const toQ = async q => { const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(q + 'Q')); if (sel.value === opt.value) return; const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(500); };
  const seek = async t => { v.pause(); $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek'); await sleep(400); };
  if (!$('player-overlay').checked) $('player-overlay').click();
  const proj = () => { try { const d = JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1') || 'null'); return d?.project || d; } catch { return null; } };
  const nFix = () => [1, 2, 3, 4].reduce((a, q) => a + ((proj()?.quarters?.[q]?.identityFixes || []).length), 0);
  const tap = (x, y) => { const t = document.elementFromPoint(x, y); if (!t) return null; t.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true, clientX: x, clientY: y, detail: 1, view: window})); return t; };
  const esc = () => document.querySelector('.pl-pop')?.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  for (const [q, t] of ARG.scenes) {
    await toQ(q); await seek(t);
    await wait(() => document.querySelectorAll('.pl-ring').length > 0, 'rings', 300); await sleep(300);
    const keys = [...document.querySelectorAll('.pl-ring')].map(g => g.dataset.key);
    let ok = 0, viaChooser = 0, wrong = [], miss = 0;
    for (const key of keys) {
      // 링 중심 = 링 모양의 중심(화면 좌표)
      const g = document.querySelector(`.pl-ring[data-key="${key}"]`); if (!g) { miss++; continue; }
      const r = g.querySelector('polygon,ellipse').getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      tap(cx, cy); await sleep(120);
      let opened = document.querySelector('.pl-pop .pl-pop-h')?.textContent || '';
      const ch = document.querySelector('.pl-chooser');
      if (ch) { const b = [...ch.querySelectorAll('button')].find(x => x.textContent.endsWith('추적 ' + key)); if (b) { b.click(); viaChooser++; await sleep(120); opened = document.querySelector('.pl-pop .pl-pop-h')?.textContent || ''; } }
      if (opened.startsWith(`추적 ${key} `)) ok++; else wrong.push({key, opened: opened.slice(0, 16), chooser: !!ch});
      esc(); await sleep(80);
      if (document.querySelector('.pl-chooser')) document.querySelector('.pl-chooser').remove();
      v.pause();
    }
    out.scenes.push({q, t, rings: keys.length, intendedOpened: ok, viaChooser, wrong: wrong.slice(0, 5), missing: miss});
  }
  // 한 번은 실제로 저장해 의도한 추적·쿼터에 들어가는지
  {
    const [q, t] = ARG.scenes[0]; await toQ(q); await seek(t); await sleep(300);
    const g = document.querySelector('.pl-ring'); const key = g.dataset.key; const r = g.querySelector('polygon,ellipse').getBoundingClientRect();
    const before = (proj()?.quarters?.[q]?.identityFixes || []).length;
    tap(r.left + r.width / 2, r.top + r.height / 2); await sleep(150);
    const ch = document.querySelector('.pl-chooser'); if (ch) { [...ch.querySelectorAll('button')].find(x => x.textContent.endsWith('추적 ' + key))?.click(); await sleep(120); }
    const pop = document.querySelector('.pl-pop'); pop.querySelector('[name=num]').value = '8'; pop.requestSubmit(); await sleep(400);
    const fx = proj()?.quarters?.[q]?.identityFixes || [];
    out.saveOne = {key, added: fx.length - before, lastKey: fx[fx.length - 1]?.key, ok: fx[fx.length - 1]?.key === 'auto-board-v4|' + key};
  }
  // 결함 ②: 창을 연 채 쿼터 변경 → 창 닫힘, 저장 0, 선택 해제
  {
    const [q, t] = ARG.scenes[2]; await toQ(q); await seek(t); await sleep(300);
    const g = document.querySelector('.pl-ring'); const r = g.querySelector('polygon,ellipse').getBoundingClientRect();
    tap(r.left + r.width / 2, r.top + r.height / 2); await sleep(150);
    document.querySelector('.pl-chooser')?.querySelector('button')?.click(); await sleep(120);
    const openBefore = !!document.querySelector('.pl-pop');
    const n0 = nFix();
    const pop = document.querySelector('.pl-pop'); const num = pop?.querySelector('[name=num]'); if (num) num.value = '5';
    await toQ(q === 1 ? 3 : 1); await sleep(400);
    const stillOpen = !!document.querySelector('.pl-pop');
    pop?.requestSubmit?.(); await sleep(300);   // 떨어진 창에 Enter를 보내도 저장되면 안 된다
    out.quarterSwitch = {openBefore, popClosed: !stillOpen, saved: nFix() - n0, selectedAfter: window.__playerOverlay?.selected ?? null};
  }
  // 보정 의심 프레임: 궤적·점선은 그리고 m 글자는 0, '보정 불확실' 표시
  {
    const [q, t] = ARG.susScene; await toQ(q); await seek(t); await sleep(300);
    const row = $('player-panel').querySelector('.pl-row'); row?.click(); await sleep(300);
    out.sus = {trailLines: document.querySelectorAll('.pl-trail line').length, distLines: document.querySelectorAll('.pl-dist line').length,
      distLabels: document.querySelectorAll('.pl-dist-label').length, uncertain: document.querySelectorAll('.pl-uncertain').length, dir: document.querySelectorAll('.pl-dir line').length};
  }
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  return out;
})()
