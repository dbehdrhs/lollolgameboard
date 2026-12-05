// #53 5판 앱 반영 확인(docs/research/track-relink-53.md 11.1–11.3). 실험 칸 '추적 잇기'를 켜고 끄며 본다.
// 1Q: 지시 하나(ARG.a 추적, ARG.t0부터 8초)가 ARG.a가 끝난 뒤 같은 묶음 ARG.b로 자동으로 넘어가는지, 빈 ◆를 누르면 끊기는지, 실행취소·칸 끄기.
// 3Q: 묶음 번호(ARG.num)가 원래 번호 없던 추적 ARG.numKey에 '28≈'처럼 붙는지(칸 끄면 없음).
// 6판: 같은 묶음이지만 확신 팀이 다른 추적 ARG.outKey(ARG.outT초)에는 안 붙는지. 새 임시 프로필(브라우저 저장소)에만 쓴다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue53_check.js --check-arg '<JSON>' --widths 1440 --out <dir>
(async () => {
  const ARG = __CHECK_ARG__;
  const {$, sleep, makeWait, fails, ok} = __CHECK_LIB__;
  const v = $('video'), FPS = 25;
  const wait = makeWait(600, true);
  const txt = e => (e ? e.textContent : '').replace(/\s+/g, ' ').trim();
  const out = {};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  const po = window.__playerOverlay, co = window.__coach;
  ok(!!po && !!co, 'overlay api');
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(400); };
  const project = () => JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1')).project;
  const notes = q => project().quarters[q].notes || [];
  const fetched = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => /tracklinks-q\d/.test(n)).map(n => n.split('/').pop());
  const box = $('feat-track-relink');
  out.box = {exists: !!box, checked: box?.checked, inExp: !!box?.closest('.exp-group')};
  ok(out.box.exists && !out.box.checked && out.box.inExp, '실험 묶음에 추적 잇기 칸(기본 꺼짐)');
  const setFeat = async on => { if (box.checked !== on) { box.click(); await sleep(300); } };

  // ---- 1Q 지시 자동 따라가기 ----
  po.data(1); await wait(() => po.data(1), 'players', 900);
  ok(!po.data(1).next && fetched().length === 0, '꺼져 있으면 묶음 자료를 받지 않음');
  await seek(ARG.t0);
  $('coach-draw').click(); await sleep(400);
  const sel = document.querySelector('.coach-bar select'); sel.value = '8'; sel.dispatchEvent(new Event('change')); await sleep(100);
  await wait(() => document.querySelector(`.pl-hit[data-key="${ARG.a}"]`), 'hit ' + ARG.a);
  document.querySelector(`.pl-hit[data-key="${ARG.a}"]`).click(); await sleep(250);
  document.querySelector('.coach-bar [data-act=done]').click(); await sleep(400);
  const n = notes(1).at(-1);
  ok(n && n.follow.length === 1 && n.follow[0].key === ARG.a, '지시 그리기(선수 강조)');
  const tB = +(ARG.bStart + 0.4).toFixed(2);
  await seek(tB);
  out.off = {rings: co.geometry().rings.map(r => r.key), lost: co.geometry().lost.length};
  ok(out.off.rings.length === 0 && out.off.lost === 1, '꺼져 있으면 지금처럼 추적 끊김');

  await setFeat(true);
  await wait(() => po.data(1)?.next, 'tracklinks', 900);
  await seek(tB);
  const g = co.geometry();
  out.on = {rings: g.rings.map(r => r.key), lost: g.lost.length, marks: g.attachMarks, summary: txt($('coach-summary')), fetched: fetched(),
    stored: notes(1).at(-1).follow, autoBtn: !!document.querySelector(`.coach-lost-hit[data-auto="${ARG.b}"]`),
    hollow: document.querySelectorAll('.coach-svg .coach-attach.auto').length};
  ok(out.on.rings[0] === ARG.b && out.on.lost === 0, '켜면 같은 묶음 다음 추적으로 넘어감');
  ok(out.on.marks.some(m => m.auto && m.key === ARG.b) && out.on.hollow === 1 && out.on.autoBtn, '자동 이음 빈 ◆와 누를 자리');
  ok(/자동 이음 1회/.test(out.on.summary), '요약 줄에 자동 이음 수');
  ok(out.on.stored.length === 1, '자동 이음은 지시에 저장하지 않음');
  const gap = +((ARG.aEnd + ARG.bStart) / 2).toFixed(2);
  await seek(gap);
  out.gap = {rings: co.geometry().rings.length, lost: co.geometry().lost.length};
  ok(out.gap.rings === 0 && out.gap.lost === 1, '사이 공백은 추적 끊김');

  // 빈 ◆ 누르기 → 끊김, 실행취소 → 다시 자동
  await seek(tB);
  document.querySelector(`.coach-lost-hit[data-auto="${ARG.b}"]`).click(); await sleep(400);
  out.cut = {autoSkip: notes(1).at(-1).autoSkip, rings: co.geometry().rings.length, lost: co.geometry().lost.length, notice: txt($('notice')).slice(0, 40)};
  ok(JSON.stringify(out.cut.autoSkip) === JSON.stringify([ARG.b]) && out.cut.rings === 0 && out.cut.lost === 1, '빈 ◆를 누르면 그 자동 이음을 끊음');
  $('undo').click(); await sleep(400); await seek(tB);
  out.undo = {autoSkip: notes(1).at(-1).autoSkip || null, ring: co.geometry().rings[0]?.key};
  ok(out.undo.autoSkip === null && out.undo.ring === ARG.b, '실행취소로 자동 이음이 돌아옴');
  // 저장 형식: autoSkip이 다시 불러온 뒤에도 남는지
  document.querySelector(`.coach-lost-hit[data-auto="${ARG.b}"]`).click(); await sleep(300);
  window.confirm = () => true;
  const dt = new DataTransfer(); dt.items.add(new File([JSON.stringify(project())], 'p.json', {type: 'application/json'})); $('import').files = dt.files; $('import').dispatchEvent(new Event('change')); await sleep(900);
  await seek(tB);
  out.reload = {autoSkip: notes(1).at(-1).autoSkip, lost: co.geometry().lost.length};
  ok(JSON.stringify(out.reload.autoSkip) === JSON.stringify([ARG.b]) && out.reload.lost === 1, '끊은 자동 이음이 다시 불러온 뒤에도 남음');
  await setFeat(false);

  // ---- 3Q 묶음 번호 ----
  const qs = $('quarter'), opt = [...qs.options].find(o => o.textContent.trim().startsWith(ARG.numQ + 'Q'));
  const s0 = v.currentSrc; qs.value = opt.value; qs.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(400);
  if (!$('player-overlay').checked) { $('player-overlay').click(); await sleep(300); }
  po.data(ARG.numQ); await wait(() => po.data(ARG.numQ), 'players q', 900);
  // 1440 화면은 영상 너비가 900 px 아래라 배지를 숨긴다(#44). 추적을 골라 전체 이름표(번호·포지션)로 본다
  const cap = async (key = ARG.numKey) => { po.select(key); await sleep(400); return document.querySelector(`.pl-cap[data-key="${key}"]`)?.textContent || null; };
  const isNum = c => !!c && c.startsWith(`${ARG.num}≈`);
  await seek(ARG.numT);
  out.numOff = await cap();
  await setFeat(true); await wait(() => po.data(ARG.numQ)?.next, 'tracklinks q', 900); await seek(ARG.numT);
  out.numOn = await cap();
  ok(out.numOff !== null && !isNum(out.numOff) && isNum(out.numOn), `묶음 번호 이름표(${out.numOff} → ${out.numOn})`);
  if (ARG.outKey) {
    await seek(ARG.outT);
    out.outOn = await cap(ARG.outKey);
    ok(out.outOn !== null && !isNum(out.outOn), `다른 확신 팀 추적에는 묶음 번호 없음(${ARG.outKey}: ${out.outOn})`);
  }
  await setFeat(false); await seek(ARG.numT);
  out.numOff2 = await cap();
  ok(!isNum(out.numOff2), '칸 끄면 묶음 번호 없음');
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
