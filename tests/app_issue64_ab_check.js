// #64 미니맵 출처 'A 단독 / 통합'(release.json minimap-ab, 개발 패널). 세 가지로 돌린다.
// 1) 통합: --app-query dev=1&match=261206_01&src=ab --release dev --check-arg '{"mode":"ab","t":<B 보정된 경기 시각 초>}'
//    선택 칸이 보이고 '통합', 미니맵이 v5t2만 읽음(v5 경기장 파일 0), 점 출처 표시(via-a·via-b·via-ab 수), 상태 글 '통합'.
// 2) A 단독: --app-query dev=1&match=261206_01 --release dev --check-arg '{"mode":"a","t":…}' → v5i 요청 0, 출처 표시 0.
// 3) 라이브: --app-query match=261206_01&src=ab --release live --check-arg '{"mode":"live"}' → 선택 칸 숨김, v5i 요청 0.
// #65: src=ab는 채택한 v5t2를 읽는다. 옛 판은 src=i(v5i)·src=t(v5t). --check-arg에 "dir":"v5i"를 더하면 그 폴더 요청을 센다(기본 v5t2).
// #65 시야 표시: "view":"B"를 더하면 '크게 볼 시점 B'를 누른 뒤 두 카메라 시야 다각형(꼭짓점 수·흐림·대략)과 알림 글을 적는다.
// python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/app_issue64_ab_check.js … --widths 1440,480 --app-port 8792 --cdp-port 9242
// __CHECK_ARG__ = {"mode":"ab","t":200}
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const arg = __CHECK_ARG__;
  const $ = id => document.getElementById(id);
  const vis = el => !!el && getComputedStyle(el).display !== 'none' && !el.closest('[hidden],[data-feat-off]');
  const req = () => performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/app\/auto\//.test(p));
  const out = {width: innerWidth, search: location.search, mode: arg.mode};
  const dir = `/${arg.dir ?? 'v5t2'}/`;
  await wait(() => $('quarter').options.length > 0, 'quarter list', 900);
  const sel = $('minimap-src');
  out.select = {visible: vis(sel), value: sel?.value ?? null};
  if (arg.mode === 'live') {
    await sleep(2500);
    out.v5iRequests = req().filter(p => /\/v5(i|t[23]?|f)\//.test(p));
    return out;
  }
  const video = $('video');
  await wait(() => video.readyState >= 1, 'video', 1500);
  video.pause(); video.currentTime = arg.t;
  await wait(() => !video.seeking && Math.abs(video.currentTime - arg.t) < 0.05, 'seek');
  await wait(() => document.querySelectorAll('#pitch .field-marker.person').length > 0, 'markers', 600);
  await sleep(500);
  const mk = [...document.querySelectorAll('#pitch .field-marker')];
  out.markers = {person: mk.filter(e => e.classList.contains('person')).length, viaA: mk.filter(e => e.classList.contains('via-a')).length,
    viaB: mk.filter(e => e.classList.contains('via-b')).length, viaAB: mk.filter(e => e.classList.contains('via-ab')).length,
    ballVia: mk.filter(e => e.classList.contains('ball')).map(e => [...e.classList].find(c => c.startsWith('via-')) ?? null),
    sampleTitle: (mk.find(e => e.classList.contains('via-b')) ?? mk[0])?.title ?? null};
  // #68 시간 보간(src=f): 추정 선수(est)·추정 공(ball-est, 범위 원)이 그려지는지
  out.est = {person: mk.filter(e => e.classList.contains('person') && e.classList.contains('est')).length, viaT: mk.filter(e => e.classList.contains('via-t')).length,
    ball: mk.filter(e => e.classList.contains('ball-est')).length, ring: document.querySelectorAll('#pitch .ball-range').length, ballTitle: mk.find(e => e.classList.contains('ball-est'))?.title ?? null,
    personTitle: mk.find(e => e.classList.contains('via-t'))?.title ?? null};
  out.status = $('field-status')?.textContent ?? null;
  const r = req();
  out.requests = {dir: r.filter(p => p.includes(dir)).length, other: r.filter(p => /\/v5(i|t[23]?|f)\//.test(p) && !p.includes(dir)).length, v5field: r.filter(p => /\/v5\/field-/.test(p)).length, v5index: r.filter(p => p.endsWith('/v5/index.json')).length};
  const views = () => { const n = s => (document.querySelector(s)?.getAttribute('points') || '').split(' ').filter(Boolean).length, c = (s, k) => !!document.querySelector(s)?.classList.contains(k);
    return {a: n('#pitch .field-view:not(.field-view-b)'), b: n('#pitch .field-view-b'), aDim: c('#pitch .field-view:not(.field-view-b)', 'field-view-dim'), bDim: c('#pitch .field-view-b', 'field-view-dim'),
      bRough: c('#pitch .field-view-b', 'field-view-rough'), cams: document.querySelectorAll('#pitch .field-camera').length, fan: document.querySelector('#pitch .field-fan')?.getAttribute('points') ?? null, note: document.querySelector('#pitch .view-b-note')?.textContent ?? null}; };
  out.viewA = views();
  if (arg.view === 'B') {
    document.querySelector('#mv-panel button[data-view="B"]').click(); await sleep(300);
    out.viewB = views(); out.fanMoved = out.viewB.fan !== out.viewA.fan;
    out.markersAfter = document.querySelectorAll('#pitch .field-marker.person').length;
  }
  out.overflowX = document.documentElement.scrollWidth > innerWidth;
  return out;
})();
