// #23 메인 화면 여러 경기·시점(release.json multi-view). 두 가지로 돌린다.
// 1) 경기 모드: python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/app_issue23_main_check.js --check-arg '{"mode":"match"}' --app-query match=261206_01 --release dev --widths 1440 --app-port 8792 --cdp-port 9242
//    경기 이름·영상 목록·원스FC 분석 자료 요청 0(#64부터 이 경기 자료가 있으면 app/auto/<id>/만 읽음), 작은 화면이 경기 시각(기준 시각 − 구간 offset)을 따라가는지(멈춤·재생 중), 덮지 않는 시각, 크게 볼 시점 바꾸기, 위치 저장 키.
//    마지막 상태(B를 크게, 314.6초)가 화면 캡처로 남는다.
// 2) 기본·라이브: --check-arg '{"mode":"plain"}' 에 --release live(같은 주소 match=…도 무시) 또는 --release dev(주소 없음)
//    원스FC 그대로인지(경기 이름, 1–4Q, 시점 화면 없음), 경기 고르기 칸이 라이브에서 숨는지.
// __CHECK_ARG__ = {"mode":"match"}
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const arg = __CHECK_ARG__;
  const $ = id => document.getElementById(id);
  const out = {width: innerWidth, search: location.search, mode: arg.mode};
  const vis = el => !!el && getComputedStyle(el).display !== 'none' && !el.closest('[hidden],[data-feat-off]');
  const autoRequests = () => performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/app\/auto(-v5)?\//.test(p));
  await wait(() => $('quarter').options.length > 0, 'quarter list', 900);
  out.header = document.querySelector('.app-header p').firstChild.nodeValue.trim();
  out.quarters = [...$('quarter').options].map(o => o.textContent);
  out.multiView = !!window.__multiView;
  out.boardNote = vis($('mv-board-note'));
  out.panel = vis($('mv-panel'));
  if (arg.mode !== 'match') {
    await sleep(1500);
    out.matchPick = {visible: vis($('match')), options: [...$('match').options].map(o => [o.value, o.textContent])};
    out.multiRequests = autoRequests().filter(p => /matches\.json|sync23-|auto\/none/.test(p));
    return out;
  }
  out.matchPick = {visible: vis($('match')), options: [...$('match').options].map(o => [o.value, o.textContent]), value: $('match').value};
  const M = window.__multiView, video = $('video'), side = M.side;
  await wait(() => video.readyState >= 2 && side.readyState >= 2, 'videos', 1500);
  out.open = {main: decodeURIComponent(new URL(video.currentSrc).pathname), side: decodeURIComponent(new URL(side.currentSrc).pathname), mainErr: video.error?.code ?? null, sideErr: side.error?.code ?? null};
  const seek = async t => {
    video.currentTime = t;
    await wait(() => !video.seeking && Math.abs(video.currentTime - t) < 0.05, 'main ' + t);
    await sleep(500); await wait(() => !side.seeking, 'side follow'); await sleep(300);
  };
  out.seek = [];
  for (const t of [5, 30, 314.6, 700, 1000, 1300]) {   // 5 = B 시작 전(덮지 않음), 314.6 = B 300초(장면 1)
    await seek(t);
    const s = M.state();
    out.seek.push({t, side: +side.currentTime.toFixed(3), want: s.want === null ? null : +s.want.toFixed(3), err_ms: s.want === null ? null : Math.round((side.currentTime - s.want) * 1000),
      gap: s.gap, sidePaused: side.paused, cov: s.cov, seg: s.seg, src: s.src});
  }
  // 재생 중 약 3초 동안 250 ms마다 작은 화면 − 목표
  await seek(314.6);
  await video.play();
  await sleep(800);
  const errs = [];
  for (let i = 0; i < 13; i++) { const s = M.state(); if (s.want !== null) errs.push(Math.round((side.currentTime - s.want) * 1000)); await sleep(250); }
  video.pause();
  out.playing = {n: errs.length, max_abs_ms: Math.max(...errs.map(Math.abs)), last: errs.slice(-4)};
  // 크게 볼 시점 바꾸기: 자리만 바뀌고 메인 video(기준 시각)는 그대로
  await seek(314.6);
  const before = video.currentTime;
  document.querySelector('#mv-panel button[data-view="B"]').click();
  await sleep(500);
  const rs = el => { const r = el.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; };
  out.overflowX = document.documentElement.scrollWidth > innerWidth;
  out.swap = {swapped: M.state().swapped, big: M.state().big, mainTime: +video.currentTime.toFixed(3), mainTimeBefore: +before.toFixed(3), sideRect: rs(side), mainRect: rs(video),
    pressed: [...document.querySelectorAll('#mv-panel button')].map(b => [b.dataset.view, b.getAttribute('aria-pressed')])};
  // 위치 저장(쿼터·시각)은 이 경기 키에만, 원스FC 키는 그대로
  const wons = localStorage.getItem('lollolfc-local-mvp-v1:pos');
  await sleep(2500);
  out.storage = {keys: Object.keys(localStorage).filter(k => k.startsWith('lollolfc-local-mvp-v1')),
    matchPos: JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1:match:261206_01:pos') || 'null'), wonsPosUnchanged: localStorage.getItem('lollolfc-local-mvp-v1:pos') === wons};
  out.requests = autoRequests();
  out.wonsDataRequests = out.requests.filter(p => !p.includes('/auto/none/') && !p.includes('/auto/261206_01/') && !/matches\.json|sync23-/.test(p));
  return out;
})();
