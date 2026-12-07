// #23 두 시점 확인 화면(app/dev/sync-check.html): 앱 첫 화면 안 iframe으로 열어 두 영상이 열리는지,
// B를 옮기면 A가 경기 시각(B + 구간 offset)으로 따라가는지, 재생 중 어긋남, B 끝(A가 덮지 않음)의 시점 표시를 본다.
// __CHECK_ARG__ = {}  (사용 예: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue23_check.js --widths 1440 --app-port 8792 --cdp-port 9242)
(async () => {
  const {sleep, wait} = __CHECK_LIB__;
  const out = {width: innerWidth};
  const f = document.createElement('iframe');
  f.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;border:0;z-index:99999;background:#000';
  f.src = '/app/dev/sync-check.html';
  document.body.append(f);
  await wait(() => f.contentWindow?.__sync23, 'page', 900);
  const w = f.contentWindow, S = w.__sync23, {A, B} = S;
  await wait(() => (A.readyState >= 2 || A.error) && (B.readyState >= 2 || B.error), 'videos', 1500);
  out.open = {A: {err: A.error?.code ?? null, w: A.videoWidth, h: A.videoHeight, dur: +A.duration.toFixed(2)}, B: {err: B.error?.code ?? null, w: B.videoWidth, h: B.videoHeight, dur: +B.duration.toFixed(2)}};
  const doc = f.contentDocument, txt = id => doc.getElementById(id).textContent;
  const seekB = async t => { B.currentTime = t; await wait(() => !B.seeking && Math.abs(B.currentTime - t) < 0.05, 'B ' + t); await sleep(400); await wait(() => !A.seeking, 'A follow'); await sleep(200); };
  out.seek = [];
  for (const t of [...S.data.scenes.map(s => s.edt_s), 10, 650, 1110]) {
    await seekB(t);
    const g = S.target();
    out.seek.push({b: t, a: +A.currentTime.toFixed(3), want: g.a === null ? null : +g.a.toFixed(3), err_ms: g.a === null ? null : Math.round((A.currentTime - g.a) * 1000), seg: txt('sc-seg'), cov: txt('sc-cov')});
  }
  await seekB(300); B.play(); await sleep(3000);
  const g = S.target(); B.pause(); await sleep(300);
  out.playing = {b: +B.currentTime.toFixed(2), a: +A.currentTime.toFixed(3), want: +g.a.toFixed(3), err_ms: Math.round((A.currentTime - g.a) * 1000), aPaused: A.paused};
  await seekB(B.duration - 0.5);
  out.end = {cov: txt('sc-cov'), aPaused: A.paused, want: S.target().a};
  out.cuts = doc.querySelectorAll('#sc-cuts tr').length;
  out.scenes = doc.querySelectorAll('#sc-scenes tr').length;
  out.report = doc.getElementById('sc-out').value.split('\n').slice(0, 6);
  out.msg = txt('sc-msg');
  out.scroll = {w: doc.documentElement.scrollWidth, inner: w.innerWidth};
  return out;
})()
