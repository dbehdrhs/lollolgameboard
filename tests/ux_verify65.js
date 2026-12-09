// #65 검증 확인 화면(app/dev/verify65.html?match=…) 수락 기준(docs/design/verify-65.md 5절 1–7·9).
// 앱 첫 화면 안 iframe으로 열어 질문 수(≤ 20), 숫자 입력칸 0, 질문마다 세 곳(A 영상·B 영상·미니맵)의 같은 글자 표시와 선택 연결,
// 확대 창 중심(10% 안)과 그림이 그려졌는지, 공 질문의 출처 글자 없음, 키만으로 끝까지 답한 누름 수(= 질문 수, 복사 1), 결과 글 truth65-json을 본다.
// 이 PC 저장(localStorage)은 점검 전 값으로 되돌린다.
// python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/ux_verify65.js --check-arg '{"match":"261206_01"}' --app-query dev=1 --widths 1440,480 --app-port 8792 --cdp-port 9242
// __CHECK_ARG__ = {"match":"261206_01"}
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const arg = __CHECK_ARG__;
  const out = {width: innerWidth, match: arg.match};
  const f = document.createElement('iframe');
  f.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;border:0;z-index:99999;background:#000';
  f.src = `/app/dev/verify65.html?match=${arg.match}`;
  document.body.append(f);
  await wait(() => f.contentWindow?.__verify65, 'page', 900);
  const w = f.contentWindow, T = w.__verify65, {A, B} = T, doc = f.contentDocument, qs = T.doc.questions;
  const before = w.localStorage.getItem(T.key);
  for (const k of Object.keys(T.state().answers)) delete T.state().answers[k];
  delete T.state().t0; delete T.state().t1;
  await wait(() => (A.readyState >= 2 || A.error) && (B.readyState >= 2 || B.error), 'videos', 1500);
  out.open = {A: {err: A.error?.code ?? null, w: A.videoWidth}, B: {err: B.error?.code ?? null, w: B.videoWidth}};
  out.questions = {n: qs.length, p: qs.filter(q => q.kind === 'p').length, b: qs.filter(q => q.kind === 'b').length, total: T.doc.total, atMost20: qs.length <= 20};
  out.numberInputs = doc.querySelectorAll('input[type=number],input:not([type]),input[type=text]').length;
  const lit = cv => { const d = cv.getContext('2d').getImageData(cv.width / 2 - 20, cv.height / 2 - 20, 40, 40).data; let s = 0; for (let i = 0; i < d.length; i += 4) s += d[i] + d[i + 1] + d[i + 2]; return s > 0; };
  const per = [];
  for (let i = 0; i < qs.length; i++) {
    const q = qs[i];
    T.show(i);
    await wait(() => !A.seeking && !B.seeking, 'seek ' + q.id);
    await sleep(250);
    const sel = (root, m) => [...doc.querySelectorAll(`${root} [data-m=${m}][aria-pressed]`)];
    const y = {a: sel('#vf-oa', 'y'), b: sel('#vf-ob', 'y'), map: sel('#vf-map', 'y')};
    const names = [...y.a.map(e => e.dataset.n), ...y.b.map(e => e.dataset.n), ...[...doc.querySelectorAll('#vf-map text[data-m=y]')].map(e => e.textContent)];
    // 세 곳 연결: 가능한 곳 하나를 누르면 같은 대상의 모든 표시가 선택된다
    const all = [...y.a, ...y.b, ...y.map, ...sel('.vf-zoom', 'y')];
    (y.b[0] ?? y.a[0] ?? y.map[0]).click();
    const linked = all.length >= 2 && all.every(e => e.getAttribute('aria-pressed') === 'true') && sel('body', 'b').every(e => e.getAttribute('aria-pressed') === 'false');
    y.map[0].dispatchEvent(new w.MouseEvent('click', {bubbles: true}));
    const unlinked = all.every(e => e.getAttribute('aria-pressed') === 'false');
    // 확대 창: 묻는 대상(공 질문은 두 후보 모두)이 창 중심에서 10% 안
    const zoom = [...doc.querySelectorAll('.vf-zoom')].map(z => {
      const ms = [...z.querySelectorAll('button.vf-mark')].filter(e => q.kind === 'b' || e.dataset.m === 'y');
      const near = ms.map(e => Math.max(Math.abs(parseFloat(e.style.left) - 50), Math.abs(parseFloat(e.style.top) - 50))).sort((a, b) => a - b);
      return {which: z.dataset.which, offPct: near.length ? +near[0].toFixed(1) : null, painted: lit(z.querySelector('canvas'))};
    });
    const text = doc.body.innerText;
    per.push({id: q.id, kind: q.kind, moment: q.moment, inA: y.a.length, edgeA: y.a.filter(e => e.dataset.edge).length, inB: y.b.length, inMap: y.map.length,
      sameName: new Set(names).size === 1, linked, unlinked, zoom, zoomOk: zoom.length > 0 && zoom.every(z => z.offPct !== null && z.offPct <= 10),
      ellipses: doc.querySelectorAll('.vf-ov polygon').length, r5: doc.querySelectorAll('#vf-map .r5').length,
      buttons: [...doc.querySelectorAll('#vf-ans button')].map(b => b.textContent), sourceWords: q.kind === 'b' ? (text.match(/A 단독|통합|v5/g) ?? []) : null});
  }
  out.per = per;
  out.linkAll = per.every(p => p.linked && p.unlinked && p.sameName && p.inMap >= 1 && p.inB + p.inA >= 1);
  out.zoomAll = per.every(p => p.zoomOk); out.paintedB = per.every(p => p.zoom.filter(z => z.which === 'b').every(z => z.painted)); out.paintedA = per.every(p => p.zoom.filter(z => z.which === 'a').every(z => z.painted));
  out.blind = per.filter(p => p.kind === 'b').every(p => p.sourceWords.length === 0);
  // 키만으로 끝까지: 질문마다 키 1 한 번
  T.show(0); await sleep(150);
  let presses = 0;
  const doneBefore = !doc.getElementById('vf-done').hidden;
  for (let i = 0; i < qs.length; i++) { doc.dispatchEvent(new w.KeyboardEvent('keydown', {key: '1', bubbles: true})); presses++; await sleep(60); }
  const answered = Object.keys(T.state().answers).length;
  doc.getElementById('vf-copy').click(); presses++;
  const rep = T.report(), json = JSON.parse(rep.split('truth65-json ')[1]);
  out.keys = {presses, limit: qs.length + 1, answered, doneBefore, doneAfter: !doc.getElementById('vf-done').hidden, focusOnCopy: doc.activeElement?.id === 'vf-copy',
    progress: doc.getElementById('vf-progress').textContent, primaryButtons: doc.querySelectorAll('#vf-done button.primary').length};
  out.report = {first: rep.split('\n')[0], lines: rep.split('\n').length, qid: json.qid, answers: json.answers, hasSource: /A 단독|통합|"src"/.test(rep)};
  // 0 = 모르겠음, 화살표 이동
  T.show(0); await sleep(100);
  doc.dispatchEvent(new w.KeyboardEvent('keydown', {key: '0', bubbles: true})); await sleep(60);
  doc.dispatchEvent(new w.KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true})); await sleep(60);
  out.other = {unknown: T.state().answers[qs[0].id], idxAfterArrow: T.state().idx};
  out.overflowX = doc.documentElement.scrollWidth > f.clientWidth;
  out.requests = w.performance.getEntriesByType('resource').map(e => decodeURIComponent(new URL(e.name).pathname)).filter(p => /\/app\/(auto|dev)\//.test(p));
  if (before === null) w.localStorage.removeItem(T.key); else w.localStorage.setItem(T.key, before);
  out.storageRestored = w.localStorage.getItem(T.key) === before;
  return out;
})();
