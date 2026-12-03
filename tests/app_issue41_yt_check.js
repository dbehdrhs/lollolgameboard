// #41 리뷰·PM(12-03): 링크 재생(#40) 중 파일 메뉴를 열면 재생기를 멈추고 감춘다(visibility, 자리 유지). 닫으면 다시 보이고 자동 재생하지 않는다.
// 어떤 폭에서도 메뉴가 '보이는' 재생기 앞에 그려지면 안 된다(YouTube RMF). --allow-youtube 필요. 재생기 위 9×9 격자 맨 위 요소를 센다.
// 메뉴를 summary 누르기로 여는 경우와 코드로 여는 경우, 안내를 펼친 경우, 메뉴가 열린 채 재생이 시작되는 경우를 본다. __CHECK_ARG__ = {}
(async () => {
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(50); } return false; };
  const yt = window.__yt, fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const out = {width: innerWidth, cw: document.documentElement.clientWidth};
  const external = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin));
  const holderShown = () => getComputedStyle(yt.holder).visibility !== 'hidden' && !yt.holder.hidden;
  const name = e => e ? (e.id ? '#' + e.id : (typeof e.className === 'string' && e.className ? '.' + e.className.split(' ')[0] : e.tagName)) : null;
  const grid = (n = 9) => {
    const ifr = yt.holder.querySelector('iframe'); if (!ifr) return {noIframe: true};
    const r = ifr.getBoundingClientRect(); const cov = {}; let hit = 0, tot = 0;
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const x = r.left + (i + .5) * r.width / n, y = r.top + (j + .5) * r.height / n;
      if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
      tot++; const e = document.elementFromPoint(x, y); if (e === ifr) hit++; else { const k = name(e?.closest('.file-menu-body') || e); cov[k] = (cov[k] || 0) + 1; }
    }
    return {tot, playerOnTop: hit, covered: cov, shown: holderShown()};
  };
  // 보이는 재생기 위에 다른 것이 그려지면 위반. 재생기가 감춰졌으면(visibility hidden) 위반 아님
  const fine = g => g.noIframe || !g.shown || g.playerOnTop === g.tot;
  await wait(() => v.readyState >= 2 && v.duration > 0); await sleep(800);
  const menu = $('file-menu'), sum = menu.querySelector('summary');
  menu.open = true; await sleep(100);
  $('yt-link').value = 'https://youtu.be/laD1_TPChw8?t=200'; $('yt-quarter').value = 'auto'; $('yt-play').click();
  out.ready = await wait(() => yt.active() && v.readyState === 4 && !v.seeking && yt.holder.querySelector('iframe'), 600); await sleep(1200);
  ok(out.ready, '0 링크 재생 준비');
  out.menuClosedAfterPlay = !menu.open; ok(out.menuClosedAfterPlay, '0 링크 재생을 누르면 메뉴 닫힘');
  for (const [label, scroll] of [['top', () => window.scrollTo(0, 0)], ['player', () => yt.holder.scrollIntoView({block: 'center'})]]) {
    scroll(); await sleep(200);
    const r = {closed: grid()};
    ok(r.closed.noIframe || r.closed.playerOnTop === r.closed.tot, `${label} 닫힘: 재생기가 맨 위(${r.closed.playerOnTop}/${r.closed.tot})`);
    // summary 누르기(사람이 여는 길): 누른 바로 그 순간부터 감춰져야 한다
    sum.click(); r.clickSync = {shown: holderShown(), open: menu.open}; await sleep(250);
    r.open = grid(); r.pausedOpen = v.paused;
    ok(!r.clickSync.shown, `${label} 메뉴를 누른 순간 재생기 감춤`);
    ok(!r.open.shown && fine(r.open) && r.pausedOpen, `${label} 메뉴 열림: 재생기 감춤·멈춤 ${JSON.stringify(r.open)}`);
    const help = $('vid-help'); help.open = true; await sleep(250); r.openHelp = grid(); help.open = false;
    ok(fine(r.openHelp), `${label} 안내 펼침: 보이는 재생기 앞에 메뉴 없음`);
    sum.click(); await sleep(300); r.reclosed = grid(); r.pausedAfter = v.paused;
    ok(r.reclosed.shown && r.reclosed.playerOnTop === r.reclosed.tot, `${label} 다시 닫으면 재생기 보임(${r.reclosed.playerOnTop}/${r.reclosed.tot})`);
    ok(r.pausedAfter, `${label} 닫아도 자동 재생 안 함`);
    // 코드로 열기(toggle 이벤트 길)
    menu.open = true; await sleep(250); r.codeOpen = grid(); ok(fine(r.codeOpen) && !r.codeOpen.shown, `${label} 코드로 열어도 감춤`);
    menu.open = false; await sleep(250);
    out[label] = r;
  }
  // 메뉴가 열린 채 재생이 시작되면(단축키 등) 메뉴를 닫아 재생기를 보인다
  menu.open = true; await sleep(250);
  v.play().catch(() => {}); await wait(() => !menu.open, 100); await sleep(400);
  out.playWhileOpen = {menuOpen: menu.open, grid: grid()};
  ok(!out.playWhileOpen.menuOpen && fine(out.playWhileOpen.grid), '재생이 시작되면 메뉴 닫힘·재생기 보임');
  v.pause(); await sleep(200);
  menu.open = false; $('yt-back')?.click(); await wait(() => !yt.active(), 200);
  out.afterBack = {cls: document.documentElement.classList.contains('yt-menu-open')}; ok(!out.afterBack.cls, '로컬 파일로 돌아가면 감춤 표시 없음');
  out.external = external().filter(n => !/youtube|ytimg|googlevideo|ggpht|doubleclick|gstatic|google/.test(n)); ok(!out.external.length, 'YouTube 밖 외부 요청 ' + out.external.join(','));
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
