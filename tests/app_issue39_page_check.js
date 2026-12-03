// #39 사용자 확인 페이지(/app/dev/events-check.html) 점검: 같은 출처 iframe으로 열어 항목 40개·장면 재생(−3초)·판정·결과 문자열·저장·외부 요청 0.
// __CHECK_ARG__ = {}
(async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  document.body.innerHTML = ''; document.body.style.margin = '0';
  const f = document.createElement('iframe'); f.style.cssText = `border:0;width:${innerWidth}px;height:${innerHeight}px`; f.src = '/app/dev/events-check.html'; document.body.append(f);
  await wait(() => f.contentDocument?.querySelectorAll('.card').length > 0, 'cards');
  const d = f.contentDocument, w = f.contentWindow, $ = id => d.getElementById(id), v = $('video');
  const cards = [...d.querySelectorAll('.card')];
  const out = {width: innerWidth, cards: cards.length, first: cards[0].querySelector('.claim').textContent, h2: cards[0].querySelector('h2').textContent, code0: $('code').value, progress0: $('progress').textContent};
  ok(out.cards === 40, '1 항목 40개');
  ok(/^E1:_{40}$/.test(out.code0), '1 처음 결과 문자열');
  ok(/\d+초\(/.test(out.h2) || /쿼터 전체/.test(out.h2), '1 시각 초+분·초');
  const items = JSON.parse(await (await fetch('/app/auto-v5/events-check-items.json')).text()).items;
  out.types = items.reduce((a, it) => (a[it.type] = (a[it.type] || 0) + 1, a), {});
  ok(out.types.direction === 4 && out.types.pass + out.types.turnover + out.types.shot === 36, '1 종류 구성');
  // 2. 사건 항목 재생: t−3초부터
  const k = items.findIndex(it => it.t != null);
  cards[k].querySelector('.btns button').click();
  await wait(() => v.readyState >= 2 && Math.abs(v.currentTime - Math.max(0, items[k].t - 3)) < 0.6, 'play', 900);
  out.play = {target: items[k].t - 3, t: +v.currentTime.toFixed(2), now: $('now').textContent, cur: cards[k].classList.contains('cur'), quarterSrc: decodeURIComponent(v.currentSrc).includes(items[k].quarter + 'Q')};
  ok(out.play.cur && out.play.quarterSrc, '2 장면 재생(쿼터 영상)');
  // 3. 판정 → 문자열·저장
  cards[0].querySelector('[data-m=o]').click(); cards[1].querySelector('[data-m=x]').click(); cards[2].querySelector('[data-m="?"]').click(); cards[2].querySelector('[data-m="?"]').click(); cards[3].querySelector('[data-m="?"]').click();
  await sleep(100);
  out.code = $('code').value; out.progress = $('progress').textContent; out.stored = w.localStorage.getItem('lollolfc-events-check-e1')?.slice(0, 40);
  ok(out.code.startsWith('E1:ox_?') && out.code.length === 43, '3 결과 문자열');
  ok(out.progress === '3 / 40', '3 진행');
  ok(!!out.stored, '3 이 브라우저에 저장');
  v.pause();
  out.overflowX = d.documentElement.scrollWidth - w.innerWidth; ok(out.overflowX <= 0, '4 가로 넘침');
  const minBtn = Math.min(...[...d.querySelectorAll('.btns button')].map(b => b.getBoundingClientRect().height)); out.minBtnH = minBtn; ok(minBtn >= 44, '4 단추 높이 44');
  out.external = [...performance.getEntriesByType('resource'), ...w.performance.getEntriesByType('resource')].map(e => e.name).filter(n => !n.startsWith(location.origin));
  ok(!out.external.length, '4 외부 요청');
  out.fails = fails; out.pass = !fails.length; return out;
})()
