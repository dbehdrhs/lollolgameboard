// #64 다른 경기(26.12.26) 작전판: 경기 모드에서 경기장 좌표 선수·공이 영상 시각을 따라 움직이는지, B를 크게 봐도 기준(A) 시각을 쓰는지.
// python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/app_issue64_board_check.js --check-arg '{"times":[60,150,200]}' --app-query match=261206_01 --release dev --widths 1440,480 --app-port 8792 --cdp-port 9242
// 마지막 상태(B를 크게, 마지막 시각)가 화면 캡처로 남는다.
// __CHECK_ARG__ = {"times":[60,150,200]}
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const arg = __CHECK_ARG__;
  const $ = id => document.getElementById(id);
  const out = {width: innerWidth, search: location.search};
  const vis = el => !!el && getComputedStyle(el).display !== 'none' && !el.closest('[hidden],[data-feat-off]');
  await wait(() => $('quarter').options.length > 0, 'quarter list', 900);
  out.header = document.querySelector('.app-header p').firstChild.nodeValue.trim();
  out.boardNote = vis($('mv-board-note'));
  const video = $('video');
  await wait(() => video.readyState >= 2, 'video', 1500);
  const markers = () => {
    const ps = [...document.querySelectorAll('.field-layer .field-marker.person')], bs = [...document.querySelectorAll('.field-layer .field-marker.ball')];
    return {persons: ps.length, balls: bs.length, teams: ps.reduce((m, e) => { const t = [...e.classList].find(c => c.startsWith('team-') && c !== 'team-manual'); m[t] = (m[t] || 0) + 1; return m; }, {}),
      pos: ps.slice(0, 40).map(e => [e.dataset.key, parseFloat(e.style.left).toFixed(2), parseFloat(e.style.top).toFixed(2)])};
  };
  const seek = async t => {
    video.currentTime = t;
    await wait(() => !video.seeking && Math.abs(video.currentTime - t) < 0.05, 'seek ' + t);
    await sleep(1200);
  };
  out.at = [];
  for (const t of arg.times) {
    await seek(t);
    const m = markers();
    out.at.push({t, frame: Math.floor(t * 25), status: $('field-status')?.textContent?.slice(0, 160), ...m, pos: undefined, pos0: m.pos.slice(0, 3)});
  }
  // 움직임: 같은 추적 key의 위치가 1초 뒤 바뀌는가(재생)
  const t0 = arg.times[arg.times.length - 1];
  await seek(t0);
  const a = markers();
  await video.play(); await sleep(1500); video.pause(); await sleep(800);
  const b = markers();
  const pa = new Map(a.pos.map(p => [p[0], p])), moved = b.pos.filter(p => pa.has(p[0]) && (pa.get(p[0])[1] !== p[1] || pa.get(p[0])[2] !== p[2]));
  out.play = {tBefore: t0, tAfter: +video.currentTime.toFixed(2), sameKeys: b.pos.filter(p => pa.has(p[0])).length, moved: moved.length};
  // B를 크게: 메인 video(기준 A) 시각과 작전판 프레임은 그대로
  const before = {t: video.currentTime, status: $('field-status')?.textContent, m: markers()};
  document.querySelector('#mv-panel button[data-view="B"]')?.click();
  await sleep(1500);
  const after = {t: video.currentTime, status: $('field-status')?.textContent, m: markers()};
  out.swap = {swapped: window.__multiView?.state().swapped, mainTimeSame: before.t === after.t, statusSame: before.status === after.status,
    samePositions: JSON.stringify(before.m.pos) === JSON.stringify(after.m.pos), persons: after.m.persons};
  out.overflowX = document.documentElement.scrollWidth > innerWidth;
  const req = performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/app\/auto(-v5)?\//.test(p));
  out.requests = {match: req.filter(p => p.includes('/auto/261206_01/')).length, wons: req.filter(p => /\/app\/auto(-v5)?\/(auto-q|field-q|teams-q|index\.json|players|balltrack|events|speed|tracklinks)/.test(p)), other: req.filter(p => !p.includes('/auto/261206_01/') && !/matches\.json|sync23-/.test(p))};
  return out;
})();
