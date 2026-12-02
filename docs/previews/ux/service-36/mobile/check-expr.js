// #36 UX 점검(product.ux): 서비스 화면에 보이는 글·상태 표시·접힌 패널 내용을 모아 서비스/실험/개발 도구 분류 근거로 쓴다.
// 제품 코드는 바꾸지 않는다. 조작은 누르지 않고 접힌 묶음만 연다. 새 임시 프로필에서 실행한다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/ux_service_inventory.js --check-arg '{"q":1,"t":30}' --widths 1440 --height 900 --out docs/previews/ux/service-36/desktop --app-port 8791 --cdp-port 9341
(async () => {
  const ARG = {"q":1,"t":30};
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  $('time-input').value = ARG.t; $('seek').click(); await sleep(800);
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const txt = el => (el ? el.textContent : '').replace(/\s+/g, ' ').trim().slice(0, 300);
  const SEL = 'button, select, input, a[href], summary, [role=button]';
  const ctrls = () => [...document.querySelectorAll(SEL)].filter(el => !(el.tagName === 'INPUT' && el.type === 'hidden') && el.id !== 'video');
  const out = {width: innerWidth, coarse: matchMedia('(pointer: coarse)').matches};
  out.defaultVisibleControls = ctrls().filter(vis).length;
  // 기본 화면에 보이는 상태·설명 글(디버그 성격 판단용)
  out.statusTexts = Object.fromEntries(['save-state', 'notice', 'video-info', 'board-status', 'auto-banner', 'auto-badge', 'auto-status', 'field-status', 'field-warning', 'video-name'].map(id => [id, $(id) ? {visible: vis($(id)), text: txt($(id))} : 'missing']));
  out.headerBadge = txt(document.querySelector('.app-header .badge'));
  out.captionText = txt(document.querySelector('.video-caption'));
  out.footer = txt(document.querySelector('footer'));
  out.shortcutsLine = vis($('transport-shortcuts'));
  // 접힌 묶음을 열어 안의 글을 모은다(누르지 않음).
  const opened = {};
  for (const id of ['file-menu', 'board-legend', 'layer-panel', 'field-settings', 'manual-panel']) {
    const d = $(id); if (!d) { opened[id] = 'missing'; continue; }
    const was = d.open; d.open = true; await sleep(150);
    const cs = ctrls().filter(el => d.contains(el) && el.tagName !== 'SUMMARY');
    opened[id] = {visibleAfterOpen: cs.filter(vis).length, hiddenAttr: cs.filter(el => el.closest('[hidden]')).length, text: txt(d).slice(0, 300)};
    d.open = was;
  }
  out.folds = opened;
  // 체크박스 기본값(실험 옵션이 기본 켜짐인지)
  out.checkDefaults = Object.fromEntries([...document.querySelectorAll('input[type=checkbox]')].map(el => [el.id, {checked: el.checked, hidden: !!el.closest('[hidden]')}]));
  // 디버그 성격 낱말이 기본 화면에 보이는지
  const bodyVisible = [...document.querySelectorAll('body *')].filter(el => el.children.length === 0 && vis(el)).map(el => el.textContent).join(' ');
  out.debugWords = Object.fromEntries(['B2t', 'v5', '추적1', 'track', 'sus', 'qitem', '#2', 'ID', '실험', '근사', '로컬 예제'].map(w => [w, bodyVisible.split(w).length - 1]));
  out.links = [...document.querySelectorAll('a[href]')].map(a => ({href: a.getAttribute('href'), text: txt(a)}));
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  return out;
})()
