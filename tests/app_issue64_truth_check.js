// #64 정답 확인 화면(app/dev/truth64.html): 앱 첫 화면 안 iframe으로 열어 두 영상이 열리는지, 순간을 고르면 A·B가 같은 경기 시각 프레임에 멈추는지,
// 그림 클릭이 경기장 좌표로 바뀌는지, 결과 글, 1단계에서 미니맵 결과 자료를 읽지 않는지(치수 파일 하나만), 가로 넘침.
// 2단계(줄임): 통합에만 있는 점(3순간 11개)만 판정. 영상 위 번호 링을 눌러 고르고 판정 단추(앱의 선수 선택처럼), 팀 색(team1 분홍), 판정이 결과 글(truth64-p2b-json)에 들어가는지, 그때 bonly 파일만 받는지.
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
  // 2단계(줄임): 단계를 바꿀 때만 truth64-bonly.json을 받는다. 판정할 점이 있는 순간(M05)으로 옮겨 가는지, 영상 위 번호 링(A·B)·팀 색 링,
  // 링을 눌러 고르고 판정 단추를 누르면 결과 글(truth64-p2b-json)에 들어가고 다음 번호로 넘어가는지
  T.show(0);
  T.setStep(2);
  await wait(() => doc.querySelectorAll('#tr-bm .bpt').length && doc.querySelectorAll('#tr-ob button.bpt').length, 'b points', 900);
  const cur = T.state().idx, bpts = doc.querySelectorAll('#tr-bm .bpt').length;
  const rings = {a: doc.querySelectorAll('#tr-oa button.bpt').length, b: doc.querySelectorAll('#tr-ob button.bpt').length,
    othersA: doc.querySelectorAll('#tr-oa span.tr-ring').length, othersB: doc.querySelectorAll('#tr-ob span.tr-ring').length};
  const vbox = doc.getElementById('tr-b').getBoundingClientRect(), r3 = doc.querySelectorAll('#tr-ob button.bpt')[2], rr = r3.getBoundingClientRect();
  rings.insideVideo = rr.left >= vbox.left && rr.right <= vbox.right && rr.top >= vbox.top && rr.bottom <= vbox.bottom;
  rings.hit = doc.elementFromPoint(rr.left + rr.width / 2, rr.top + rr.height / 2) === r3;
  const teams = [...doc.querySelectorAll('#tr-bm .pt:not(.bpt)')].reduce((a, e) => { const t = [...e.classList].find(c => c.startsWith('team-')); a[t] = (a[t] ?? 0) + 1; return a; }, {});
  const pink = doc.querySelector('#tr-bm .pt.team-team1'); const pinkFill = pink ? w.getComputedStyle(pink).fill : null;
  const sel0 = doc.getElementById('tr-bsel').textContent;
  r3.click(); await sleep(150);
  const sel3 = doc.getElementById('tr-bsel').textContent;
  doc.querySelector('#tr-bbar button[data-v=new]').click(); await sleep(200);
  const selNext = doc.getElementById('tr-bsel').textContent;
  const rep2 = T.report(), p2b = JSON.parse(rep2.split('truth64-p2b-json ')[1]);
  const visibleMoments = [...doc.querySelectorAll('#tr-list button')].filter(b => !b.hidden).map(b => b.textContent);
  T.show(ms.findIndex(m => m.id === 'M08'));
  await wait(() => doc.querySelectorAll('#tr-bm .bpt').length === 2, 'M08 points', 300);
  const m08 = {map: doc.querySelectorAll('#tr-bm .bpt').length, a: doc.querySelectorAll('#tr-oa button.bpt').length, b: doc.querySelectorAll('#tr-ob button.bpt').length};
  const req2 = w.performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/auto\/261206_01\/v5i?\/field-|truth64-bonly/.test(p));
  out.phase2 = {moment: ms[cur].id, bpts, rings, m08, teams, pinkFill, sel: [sel0, sel3, selNext], labelled: p2b, reportLine: rep2.split('\n').find(l => l.startsWith('- M05: ')),
    progress: doc.getElementById('tr-progress').textContent, visibleMoments, p1Hidden: doc.getElementById('tr-p1').hidden,
    requests: req2, p1RequestsBeforeStep2: out.requests.results.length, overflowX2: doc.documentElement.scrollWidth > f.clientWidth};
  T.setStep(1);
  await sleep(100);
  out.phase2.ringsAfterStep1 = doc.querySelectorAll('.tr-ov *').length;
  if (before === null) localStorage.removeItem(KEY); else localStorage.setItem(KEY, before);
  out.storageRestored = localStorage.getItem(KEY) === before;
  return out;
})();
