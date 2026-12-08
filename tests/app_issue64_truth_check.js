// #64 정답 확인 화면(app/dev/truth64.html): 앱 첫 화면 안 iframe으로 열어 두 영상이 열리는지, 순간을 고르면 A·B가 같은 경기 시각 프레임에 멈추는지,
// 그림 클릭이 경기장 좌표로 바뀌는지, 결과 글, 1단계에서 미니맵 결과 자료를 읽지 않는지(치수 파일 하나만), 가로 넘침.
// 2단계: 지도 두 개에 점이 그려지는지, 점 판정이 결과 글(truth64-p2-json)에 들어가는지, 그때 v5·v5i 경기장 파일만 받는지,
// 두 지도가 같은 순간은 한 번 판정이 양쪽에 들어가는지(same 1), 진행 표시 'k/30', 점 팀 색(team1 분홍).
// 이 PC 저장(localStorage)은 점검 전 값으로 되돌린다.
// python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/app_issue64_truth_check.js --widths 1440,480 --app-port 8792 --cdp-port 9242
// __CHECK_ARG__ = {}
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const out = {width: innerWidth};
  const KEY = 'lollolfc-truth64-v1', before = localStorage.getItem(KEY);
  localStorage.removeItem(KEY);
  const f = document.createElement('iframe');
  f.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;border:0;z-index:99999;background:#000';
  f.src = '/app/dev/truth64.html';
  document.body.append(f);
  await wait(() => f.contentWindow?.__truth64, 'page', 900);
  const w = f.contentWindow, T = w.__truth64, {A, B} = T, doc = f.contentDocument;
  await wait(() => (A.readyState >= 2 || A.error) && (B.readyState >= 2 || B.error), 'videos', 1500);
  out.open = {A: {err: A.error?.code ?? null, w: A.videoWidth, dur: +A.duration.toFixed(2)}, B: {err: B.error?.code ?? null, w: B.videoWidth, dur: +B.duration.toFixed(2)}};
  const ms = T.moments();
  out.n = ms.length;
  out.seek = [];
  for (const i of [0, 15, 29]) {
    T.show(i);
    await wait(() => !A.seeking && !B.seeking && Math.abs(A.currentTime - ms[i].match_t - 0.02) < 0.01, 'seek ' + i);
    await sleep(300);
    out.seek.push({id: ms[i].id, match_t: ms[i].match_t, a: +A.currentTime.toFixed(3), b: +B.currentTime.toFixed(3), b_want: +(ms[i].b_t + 0.02).toFixed(3),
      title: doc.getElementById('tr-title').textContent});
  }
  // 그림 클릭: 경기장 (X 20, Y 5)의 화면 위치를 눌러 되돌아오는 좌표
  const svg = doc.getElementById('tr-pitch'), vb = svg.viewBox.baseVal, r = svg.getBoundingClientRect();
  const dimsL = vb.width - 6, dimsW = vb.height - 6;
  const sx = dimsL - 20 + 3, sy = 5 + dimsW / 2 + 3;
  svg.dispatchEvent(new w.MouseEvent('click', {bubbles: true, clientX: r.left + sx / vb.width * r.width, clientY: r.top + sy / vb.height * r.height}));
  await sleep(200);
  const a = T.state().answers[ms[29].id];
  out.click = {ball: a?.ball, ballText: doc.getElementById('tr-ball-text').textContent, ballDrawn: !!svg.querySelector('.ball')};
  doc.getElementById('tr-n').value = '14'; doc.getElementById('tr-n').dispatchEvent(new w.Event('input'));
  await sleep(100);
  out.progress = doc.getElementById('tr-progress').textContent;
  const rep = T.report();
  out.report = {lines: rep.split('\n').length, m30: rep.split('\n').find(l => l.startsWith('- M30')), json: JSON.parse(rep.split('truth64-json ')[1]).M30};
  out.overflowX = doc.documentElement.scrollWidth > f.clientWidth;
  const req = w.performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/app\/(auto|dev)\//.test(p));
  out.requests = {all: req, results: req.filter(p => /\/auto\/261206_01\//.test(p) && !p.endsWith('/v5/field-q1-000000.json'))};
  // 2단계(가린 비교): 단계를 바꿀 때만 v5·v5i를 받는다. 점을 하나 판정하고 결과 글에 2단계 줄이 붙는지
  T.show(0);
  T.setStep(2);
  await wait(() => doc.querySelectorAll('#tr-m1 .pt').length && doc.querySelectorAll('#tr-m2 .pt').length, 'maps', 900);
  const m1 = doc.querySelectorAll('#tr-m1 .pt').length, m2 = doc.querySelectorAll('#tr-m2 .pt').length;
  // 점 팀 색(team1 = 분홍 = 롤롤FC): 지도 1 점의 팀 class 수와 첫 점의 채움 색
  await wait(() => doc.querySelector('#tr-m1 .pt[class*=team-]'), 'team class', 300);
  const teams = [...doc.querySelectorAll('#tr-m1 .pt')].reduce((a, e) => { const t = [...e.classList].find(c => c.startsWith('team-')); a[t] = (a[t] ?? 0) + 1; return a; }, {});
  const pink = doc.querySelector('#tr-m1 .pt.team-team1'); const pinkFill = pink ? w.getComputedStyle(pink).fill : null;
  doc.querySelector('#tr-m1 .pt').dispatchEvent(new w.MouseEvent('click', {bubbles: true}));
  await sleep(200);
  const rep2 = T.report(), p2 = JSON.parse(rep2.split('truth64-p2-json ')[1]);
  const req2 = w.performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/auto\/261206_01\/v5i?\/field-/.test(p));
  out.phase2 = {m1, m2, teams, pinkFill, labelled: p2[ms[0].id], order0: T.order(0), order1: T.order(1), mapHidden1: doc.getElementById('tr-p1').hidden, mapLabels: doc.getElementById('tr-m1-n').textContent,
    fieldRequests: req2, p1RequestsBeforeStep2: out.requests.results.length};
  // 두 지도가 같은 순간(M02, B 불확실): '같음' 안내, 지도 2에서 고른 판정이 지도 1에도 같게 들어가는지, 2단계 진행 표시
  const sameNote1 = !doc.getElementById('tr-same').hidden;
  T.show(1);
  await wait(() => !doc.getElementById('tr-same').hidden, 'same note', 300);
  doc.querySelectorAll('#tr-m2 .pt')[1].dispatchEvent(new w.MouseEvent('click', {bubbles: true}));
  await sleep(200);
  const p2s = JSON.parse(T.report().split('truth64-p2-json ')[1])[ms[1].id];
  out.sameMoment = {id: ms[1].id, noteOnM01: sameNote1, note: !doc.getElementById('tr-same').hidden, same: p2s.same ?? null,
    m1: p2s.m1, m2: p2s.m2, mirrored: JSON.stringify(p2s.m1) === JSON.stringify(p2s.m2), progress: doc.getElementById('tr-progress').textContent};
  T.setStep(1);
  if (before === null) localStorage.removeItem(KEY); else localStorage.setItem(KEY, before);
  out.storageRestored = localStorage.getItem(KEY) === before;
  return out;
})();
