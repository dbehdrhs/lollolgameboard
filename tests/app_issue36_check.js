// #36 서비스/개발 구분 수락 확인(docs/design/service-vs-devtools.md 6절 AC1–AC13 가운데 화면에서 재는 것).
// 서비스 모드: --app-query 없이 실행. 개발 모드: --app-query dev=1. 새 임시 프로필.
// __CHECK_ARG__ = {q: 1, t: 30}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const CTL = 'button, select, input, a[href], summary, [role=button], [role=slider]';
  const ctl = () => [...document.querySelectorAll(CTL)].filter(el => el.id !== 'video' && !el.closest('#tokens') && vis(el));
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches, mode: document.documentElement.dataset.mode, query: location.search};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(600); }
  v.pause(); $('time-input').value = ARG.t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - ARG.t) < .06, 'seek'); await sleep(800);
  const devEls = () => [...document.querySelectorAll('[data-tier=dev]')];
  // AC1·AC9: 기본 화면
  out.ac1 = {devVisible: devEls().filter(vis).length, devTotal: devEls().length};
  out.ac9 = {defaultVisible: ctl().length, ids: ctl().map(el => el.id || el.dataset.zoom || el.tagName.toLowerCase() + ':' + el.textContent.trim().slice(0, 10))};
  out.texts = {badge: vis(document.querySelector('.app-header .badge')) ? document.querySelector('.app-header .badge').textContent : null, videoInfo: $('video-info').textContent, warning: vis($('field-warning')) ? $('field-warning').textContent : null, caption: document.querySelector('.video-caption').textContent, footer: document.querySelector('footer').textContent.slice(0, 80)};
  // AC7
  out.ac7 = {warningLen: $('field-warning').textContent.length, visible: vis($('field-warning'))};
  // AC2·AC3·AC10: 모든 접힘을 연다(파일 메뉴 포함)
  const opened = [...document.querySelectorAll('details')].filter(d => !d.open); opened.forEach(d => { d.open = true; }); await sleep(300);
  out.ac2 = {devControlsVisible: ctl().filter(el => el.closest('[data-tier=dev]')).length, list: ctl().filter(el => el.closest('[data-tier=dev]')).map(el => el.id || el.textContent.trim().slice(0, 12)).slice(0, 20)};
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); const seen = []; let n;
  while ((n = walker.nextNode())) { const p = n.parentElement; if (p && !p.closest('script,style,option') && n.textContent.trim() && vis(p)) seen.push(n.textContent.trim()); }
  for (const o of document.querySelectorAll('select')) if (vis(o)) for (const op of o.options) seen.push(op.textContent);
  const visText = seen.join(' | ');
  const BAD = [/v5/, /B2t/, /B2\(/, /프레임 \d/, /auto-board/, /fps/, /하프라인 검증/, /추적 번호/, /로컬 예제/];
  out.ac3 = Object.fromEntries(BAD.map(r => [String(r), (visText.match(new RegExp(r.source, 'g')) || []).length]));
  out.ac3.hits = BAD.flatMap(r => seen.filter(t => r.test(t)).map(t => t.slice(0, 60))).slice(0, 8);
  out.ac10 = {devLinksVisible: [...document.querySelectorAll('a[href^="/app/dev/"]')].filter(vis).length, labelPage: (await fetch('/app/dev/label.html')).status, oldPage: (await fetch('/app/label.html')).status};
  out.ac13 = {overflowXAllOpen: document.documentElement.scrollWidth - innerWidth};
  // AC5: 실험 묶음
  const exp = [...document.querySelectorAll('[data-tier=exp] input[type=checkbox]')];
  out.ac5 = {groups: document.querySelectorAll('.exp-group').length, items: exp.map(i => i.id), badges: document.querySelectorAll('.exp-group .exp-badge').length, checked: exp.filter(i => i.checked).length, inLayerPanel: exp.every(i => i.closest('#layer-panel'))};
  // AC6: 하나씩 켜면 한 줄 안내, 끄면 사라짐
  out.ac6 = [];
  const NOTE_IDS = ['exp-note-board', 'exp-note-video'].filter(id => $(id));   // 영상 쪽 안내는 #34 선수 표시가 있을 때만
  for (const i of exp) {
    i.click(); await sleep(400);
    const notes = NOTE_IDS.map(id => $(id)).filter(e => !e.hidden);
    const r = {id: i.id, shown: notes.map(e => ({id: e.id, len: e.textContent.length, text: e.textContent, h: Math.round(e.getBoundingClientRect().height)}))};
    i.click(); await sleep(300);
    r.afterOff = NOTE_IDS.filter(id => !$(id).hidden).length;
    out.ac6.push(r);
  }
  // AC4: 서비스 모드에서는 개발 레이어 효과 0(선수 박스·학습 검출기 공)
  const po = $('player-overlay');   // #34 선수 표시가 없는 판(push용 #36)에서는 학습 검출기 공만 확인
  if (po) { po.click(); await sleep(800); }
  out.ac4 = {boxesChecked: $('player-boxes')?.checked ?? null, ftChecked: $('field-balltrack-ft').checked, boxRects: document.querySelectorAll('.pl-layer rect').length, ftLegend: [...document.querySelectorAll('.ball-track-ft-legend')].filter(e => !e.hidden).length};
  if (po) { po.click(); await sleep(300); }
  // AC12: 개발 모드 상태를 저장하지 않음
  out.ac12 = {storageKeys: Object.keys(localStorage), devInStorage: Object.keys(localStorage).some(k => /dev/i.test(k)) || Object.values(localStorage).some(x => /"dev"|dev=1|data-mode/.test(x))};
  opened.forEach(d => { d.open = false; });
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  return out;
})()
