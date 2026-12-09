// #66 경기 서랍(release.json match-drawer, 시안 2). 세 가지로 돌린다.
// 1) 개발: --app-query dev=1 --release dev --check-arg '{"mode":"dev"}' → 단추·서랍, 경기 2줄과 지표, 개발 도구 5개, 줄 링크, YouTube 칸이 서랍 안, 서랍을 열기 전 dashboard.json 요청 0.
// 2) 서비스(개발 설정): --app-query "" --release dev --check-arg '{"mode":"service"}' → 서랍은 보이고 개발 도구 링크는 0.
// 3) 라이브: --release live --check-arg '{"mode":"live"}' → 단추 숨김, dashboard.json 요청 0, YouTube 칸은 파일 메뉴 그대로.
// python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/app_issue66_drawer_check.js … --widths 1440,390 --app-port 8792 --cdp-port 9242
// __CHECK_ARG__ = {"mode":"dev"}
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const arg = __CHECK_ARG__;
  const $ = id => document.getElementById(id);
  const vis = el => !!el && getComputedStyle(el).display !== 'none' && !el.closest('[hidden],[data-feat-off]') && el.getClientRects().length > 0;
  const req = () => performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => p.endsWith('/dashboard.json')).length;
  const out = {width: innerWidth, mode: arg.mode, search: location.search};
  await wait(() => $('quarter').options.length > 0, 'quarter list', 900);
  await sleep(800);
  const btn = $('match-drawer-btn'), panel = $('match-drawer');
  out.button = {visible: vis(btn), text: btn.textContent, expanded: btn.getAttribute('aria-expanded')};
  out.requestsBeforeOpen = req();
  out.ytFormParent = document.querySelector('.yt-form')?.parentElement?.className ?? null;
  out.matchSelectVisible = vis($('match'));
  if (arg.mode === 'live') return out;
  btn.click();
  await wait(() => window.__matchDrawer?.ready(), 'drawer data', 300);
  await sleep(200);
  const rows = [...panel.querySelectorAll('tbody tr')];
  out.open = {visible: vis(panel), expanded: btn.getAttribute('aria-expanded'), rect: (r => ({left: r.left, top: Math.round(r.top), width: Math.round(r.width)}))(panel.getBoundingClientRect()),
    headerBottom: Math.round(document.querySelector('.app-header').getBoundingClientRect().bottom)};
  out.rows = rows.map(tr => ({id: tr.dataset.match, current: tr.getAttribute('aria-current'), title: tr.querySelector('a').textContent, href: tr.querySelector('a').getAttribute('href'),
    sub: tr.querySelector('.md-sub').textContent, state: tr.cells[1].textContent, ball: tr.cells[2].textContent}));
  panel.querySelector('details:not([data-tier])').open = true;
  const dd = [...panel.querySelectorAll('.md-detail dd')].map(e => e.textContent);
  out.detail = {values: dd.length, notMeasured: dd.filter(t => t === '안 잼').length, emptyOrZero: dd.filter(t => t.trim() === '' || t.trim() === '0').length,
    headings: [...panel.querySelectorAll('.md-detail h3')].map(e => e.textContent), updated: [...panel.querySelectorAll('.md-detail .md-sub')].map(e => e.textContent)};
  const dev = [...panel.querySelectorAll('.md-dev a')];
  out.dev = {links: dev.map(a => a.getAttribute('href')), visible: dev.filter(vis).length};
  out.devLinksStatus = arg.mode === 'dev' ? await Promise.all(dev.map(a => fetch(a.href, {method: 'HEAD'}).then(r => r.status, () => 0))) : null;
  out.requestsAfterOpen = req();
  out.note = panel.querySelector('.md-note').textContent;
  out.overflowX = document.documentElement.scrollWidth > innerWidth;
  out.panelOverflowX = panel.scrollWidth > panel.clientWidth;
  document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  await sleep(100);
  out.afterEscape = {hidden: panel.hidden, expanded: btn.getAttribute('aria-expanded'), focusOnButton: document.activeElement === btn};
  btn.click(); await sleep(150);   // 캡처에는 서랍을 연 모습이 남는다
  return out;
})();
