// #23 두 시점 확인 화면(app/dev/sync-check.html): 앱 첫 화면 안 iframe으로 열어 두 영상이 열리는지,
// B를 옮기면 A가 경기 시각(B + 구간 offset)으로 따라가는지, 대표 장면 재생 중 어긋남, 기준점 모드(자동 위치에서 밀린 시작·자동 offset 숨김·옮긴 프레임),
// B 끝(A가 덮지 않음)의 시점 표시를 본다.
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
  // 리뷰 R2: 대표 장면 4초 재생 중 250 ms마다 A − 목표(멈춘 뒤가 아니라 재생 중에 잰다)
  out.playing = [];
  for (const s of S.data.scenes) {
    await S.show(s.edt_s, 4);
    await wait(() => !B.paused, 'play ' + s.edt_s);
    const errs = [];
    for (let i = 0; i < 15 && !B.paused; i++) {
      await sleep(250);
      const g = S.target();
      if (!B.paused && !A.paused && g && g.a !== null) errs.push(Math.round((A.currentTime - g.a) * 1000));
    }
    await wait(() => B.paused, 'scene end ' + s.edt_s, 100);
    const late = errs.slice(4);   // 시작 1초 뒤부터
    out.playing.push({b: s.edt_s, n: errs.length, errs, max_abs_after1s: Math.max(...late.map(Math.abs)), over40_after1s: late.filter(e => Math.abs(e) > 40).length});
  }
  // 리뷰 R1: 기준점 모드는 자동 위치에서 0.3–1초 밀린 채 시작하고, 기록 전에는 자동 offset을 보이지 않는다
  await seekB(500);
  const refs0 = S.state().refs.length;
  out.ref = {markDisabledBefore: doc.getElementById('sc-mark').disabled};
  doc.getElementById('sc-refstart').click();
  await wait(() => !A.seeking, 'A push'); await sleep(200);
  const g0 = S.target();
  out.ref.push_ms = Math.round((A.currentTime - g0.a) * 1000);
  out.ref.segText = txt('sc-seg');
  out.ref.headers = [...doc.querySelectorAll('#sc-refs')[0].closest('table').querySelectorAll('th')].map(x => x.textContent);
  doc.getElementById('sc-b-next').click(); await sleep(400);
  out.ref.aStillPushed = Math.abs(A.currentTime - S.target().a) > 0.25;
  // 화면 글자에 A의 자동 목표 시각(경기 시각)이 없어야 한다
  const want = S.target().a.toFixed(2), shown = doc.body.innerText;
  out.ref.targetShown = shown.includes(want + '초') || shown.includes(want);
  out.ref.matchText = txt('sc-match');
  doc.getElementById('sc-a-next').click(); await sleep(400);
  doc.getElementById('sc-mark').click(); await sleep(100);
  const r = S.state().refs.at(-1);
  out.ref.recorded = S.state().refs.length - refs0;
  out.ref.frames = {a: r.a_frames, b: r.b_frames};
  out.ref.reportLine = doc.getElementById('sc-out').value.split('\n').filter(l => l.includes('↔')).at(-1);
  S.state().refs.splice(refs0);   // 점검 기록은 남기지 않는다
  await seekB(B.duration - 0.5);
  out.end = {cov: txt('sc-cov'), aPaused: A.paused, want: S.target().a};
  out.cuts = doc.querySelectorAll('#sc-cuts tr').length;
  out.scenes = doc.querySelectorAll('#sc-scenes tr').length;
  out.report = doc.getElementById('sc-out').value.split('\n').slice(0, 6);
  out.msg = txt('sc-msg');
  out.scroll = {w: doc.documentElement.scrollWidth, inner: w.innerWidth};
  return out;
})()
