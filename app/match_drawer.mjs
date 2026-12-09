// #66 경기 서랍(시안 2): 머리의 '경기 ▾' 단추가 여는 경기 표. 줄을 누르면 그 경기 화면으로 간다(페이지는 하나).
// 지표는 app/auto/dashboard.json 하나만 읽는다(서랍을 처음 열 때). 파일이 없으면 경기는 보이고 값은 '안 잼'이다.
// 개발 도구 묶음은 data-tier=dev라 ?dev=1에서만 보인다(#36).
import {drawerRows} from './dashboard_core.mjs';
import {matchSearch} from './match_core.mjs';

const DEV_PAGES = [['채점', '/app/dev/label.html'], ['두 시점 정렬 확인', '/app/dev/sync-check.html'], ['경기 이벤트 확인', '/app/dev/events-check.html'], ['미니맵 정답(#64)', '/app/dev/truth64.html']];
const h = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

export function createMatchDrawer({btn, panel, header, currentId, currentTitle, list, multiView, ytForm}) {
  let dash, loaded = false;
  btn.replaceChildren(h('span', {textContent: `경기: ${currentTitle}`}));   // 이름이 길어 잘려도 ▾는 남는다
  if (ytForm) panel.querySelector('.md-yt').append(ytForm);   // YouTube 링크 칸은 파일 메뉴에서 서랍으로 옮긴다(id·동작은 그대로)
  function render() {
    const rows = drawerRows(dash, list, {multiView});
    panel.querySelector('tbody').replaceChildren(...rows.map(r => {
      const a = h('a', {href: location.pathname + matchSearch(location.search, r.isDefault ? null : r.id), textContent: r.title});
      const tr = h('tr', {}, h('th', {scope: 'row'}, a, h('span', {className: 'md-sub', textContent: r.sub})), h('td', {}, h('span', {className: 'md-' + r.stateClass, textContent: r.stateText})), h('td', {textContent: r.ball}));
      if (r.id === currentId) tr.setAttribute('aria-current', 'true');
      tr.dataset.match = r.id;
      return tr;
    }));
    panel.querySelector('.md-detail').replaceChildren(...rows.map(r => h('section', {}, h('h3', {textContent: r.title + (r.preJudgment ? ' · 판정 전 값' : '')}),
      h('dl', {}, ...r.details.flatMap(([k, v]) => [h('dt', {textContent: k}), h('dd', {textContent: v})])), h('p', {className: 'md-sub', textContent: r.updated}))));
    const two = rows.find(r => r.twoView), dev = document.documentElement.dataset.mode === 'dev';   // 서비스 모드에서는 개발 링크를 만들지 않는다(#36)
    panel.querySelector('.md-dev').replaceChildren(...(!dev ? [] : [...DEV_PAGES, ...(two ? [['검증 확인(#65)', `/app/dev/verify65.html?match=${encodeURIComponent(two.id)}`]] : [])].map(([t, href]) => h('li', {}, h('a', {href, textContent: t})))));
    panel.querySelector('.md-note').textContent = dash ? `공 위치 칸: 카메라 1대 경기는 위치 있는 시간, 2대 경기는 정답 순간 중 5 m 안인 수. 잰 방법이 달라 서로 견주지 않습니다. 지표 파일 ${dash.generated}` : '지표 파일(app/auto/dashboard.json)이 없어 값을 보이지 않습니다.';
  }
  async function open() {
    panel.style.top = Math.round(header.getBoundingClientRect().bottom) + 'px';
    panel.hidden = false; btn.setAttribute('aria-expanded', 'true');
    if (!loaded) {
      render();
      try { const r = await fetch('/app/auto/dashboard.json', {cache: 'no-store'}); dash = r.ok ? await r.json() : null; } catch { dash = null; }
      loaded = true; render();
    }
  }
  function close() { panel.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
  btn.addEventListener('click', () => panel.hidden ? open() : close());
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !panel.hidden) { close(); btn.focus(); } });
  document.addEventListener('pointerdown', e => { if (!panel.hidden && !panel.contains(e.target) && !btn.contains(e.target)) close(); });
  return {open, close, ready: () => loaded};
}
