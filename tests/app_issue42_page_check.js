// #42 사용자 확인 페이지(/app/dev/events-check.html?set=r42) 점검: 같은 출처 iframe으로 열어 항목 수·결과 머리 R42·재생 구간(play[0])·저장 키·기본(E1) 페이지와 저장 분리.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue42_page_check.js --check-arg '{"n":25}' --widths 1440 --out <dir>
(async () => {
  const ARG = __CHECK_ARG__;
  const {sleep, makeWait, fails, ok} = __CHECK_LIB__;
  const wait = makeWait(600, true);
  document.body.innerHTML = ''; document.body.style.margin = '0';
  const f = document.createElement('iframe'); f.style.cssText = `border:0;width:${innerWidth}px;height:${innerHeight}px`; f.src = '/app/dev/events-check.html?set=r42'; document.body.append(f);
  await wait(() => f.contentDocument?.querySelectorAll('.card').length > 0, 'cards');
  const d = f.contentDocument, w = f.contentWindow, $ = id => d.getElementById(id), v = $('video');
  const cards = [...d.querySelectorAll('.card')];
  const doc = JSON.parse(await (await fetch('/app/auto-v5/events-check-items-r42.json', {cache: 'no-store'})).text());
  const items = doc.items;
  const out = {cards: cards.length, code0: $('code').value, title: d.title, label: $('code-label').textContent,
    types: items.reduce((a, it) => (a[it.type] = (a[it.type] || 0) + 1, a), {})};
  ok(out.cards === ARG.n && items.length === ARG.n, '1 항목 수');
  ok(new RegExp(`^R42:_{${ARG.n}}$`).test(out.code0), '1 결과 머리 R42');
  ok(/#42/.test(out.title) && /R42:/.test(out.label), '1 제목·결과 안내');
  ok(!out.types.shot, '1 슛 없음');
  // 2. 재생은 항목의 play 구간 시작에서
  cards[0].querySelector('.btns button').click();
  await wait(() => v.readyState >= 2 && Math.abs(v.currentTime - items[0].play[0]) < 0.6, 'play', 900);
  out.play = {target: items[0].play, t: +v.currentTime.toFixed(2), quarterSrc: decodeURIComponent(v.currentSrc).includes(items[0].quarter + 'Q')};
  ok(out.play.quarterSrc, '2 장면 재생(쿼터 영상, play 시작)');
  v.pause();
  // 3. 판정 → R42 문자열, 저장 키는 r42(E1과 섞이지 않음)
  cards[0].querySelector('[data-m=o]').click(); cards[1].querySelector('[data-m=x]').click(); cards[2].querySelector('[data-m="?"]').click();
  await sleep(100);
  out.code = $('code').value;
  out.storedR42 = !!w.localStorage.getItem('lollolfc-events-check-r42');
  out.storedE1 = w.localStorage.getItem('lollolfc-events-check-e1');
  ok(out.code.startsWith('R42:ox?') && out.code.length === 4 + ARG.n, '3 결과 문자열');
  ok(out.storedR42 && out.storedE1 === null, '3 저장 키 분리');
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
