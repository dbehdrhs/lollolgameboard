// (#33 이후) A·B 지정 버튼은 없어졌다. 이 점검은 #21 당시 화면 기준 기록이다. 지금 화면의 A–B 확인은 tests/app_issue33_check.js.
// #21 A–B 구간 반복 실제 앱 확인(점검 프로필 안에서만). 1Q 150–165초(2분 30초–2분 45초)를 1×로 연속 3회 돌며
// 매회 A 복귀 직전 위치(B 넘김 정도), 복귀 시각, 타임라인 값, 작전판 상태·말 위치를 기록한다.
// 이어서 Space 단축키 일시정지·재개, 0.5×·2× 배속, 반복 끄면 B 통과, B=영상 끝, B ≤ A 거절, 쿼터 전환 해제를 본다.
// 단계형: {__input:[...]}를 돌려주면 러너가 CDP Input으로 신뢰된 키를 보내고 window.__checkContinue()를 부른다.
(async () => {
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const out = {width: innerWidth, rvfc: typeof v.requestVideoFrameCallback === 'function', wraps: [], checks: {}};
  const seekApp = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(250); };
  const status = () => $('ab-status').textContent;
  const tokens = () => [...document.querySelectorAll('#pitch .token')].map(t => (t.textContent || '') + '@' + t.style.left + ',' + t.style.top).sort().join(' ');
  const snap = () => ({t: +v.currentTime.toFixed(3), paused: v.paused, rate: v.playbackRate, clock: $('clock').textContent, timeline: +Number($('timeline').getAttribute('aria-valuenow')).toFixed(3),
    board: $('board-status').textContent, status: status(), toggle: {pressed: $('ab-toggle').getAttribute('aria-pressed'), disabled: $('ab-toggle').disabled}});
  // 프레임마다 마지막으로 보인 위치를 기록해 A로 돌아가기 직전 위치(B를 얼마나 넘었는지)를 잰다
  let lastMedia = 0; const track = (_, m) => { lastMedia = m.mediaTime; v.requestVideoFrameCallback(track); };
  if (out.rvfc) v.requestVideoFrameCallback(track); else { const raf = () => { lastMedia = v.currentTime; requestAnimationFrame(raf); }; raf(); }
  let wrapLog = null;
  v.addEventListener('seeking', () => { if (wrapLog) wrapLog.push({before: +lastMedia.toFixed(3), to: +v.currentTime.toFixed(3), pausedAtSeek: v.paused, boardBefore: $('board-status').textContent, tokensBefore: tokens()}); });
  v.addEventListener('seeked', () => { if (wrapLog && wrapLog.length) { const w = wrapLog[wrapLog.length - 1]; if (w.after) return; setTimeout(() => { w.after = {...snap(), tokens: tokens()}; }, 120); } });
  // A로 돌아가는 횟수를 n번 기다린다
  const waitWraps = async (n, label, ms) => { const log = wrapLog = []; const t0 = performance.now(); await wait(() => log.filter(w => w.after).length >= n, label, Math.ceil(ms / 30)); wrapLog = null; return {log, ms: Math.round(performance.now() - t0)}; };

  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  const fps = 25, frame = 1 / fps;
  out.initial = snap();
  out.checks.noBDisabled = (() => { return $('ab-toggle').disabled; })();
  document.querySelector('.video-panel').scrollIntoView({block: 'start'});

  const stages = [
    async () => {
      // 1) 1Q 150–165초를 A·B로 지정하고 1×로 연속 3회 반복
      if ($('quarter').value !== $('quarter').options[0].value) { const src0 = v.currentSrc; $('quarter').value = $('quarter').options[0].value; $('quarter').dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 2, 'q1'); }
      await seekApp(150); $('ab-set-a').click(); out.afterA = snap(); out.checks.toggleDisabledWithoutB = $('ab-toggle').disabled;
      await seekApp(165); $('ab-set-b').click(); out.afterB = snap();
      $('ab-toggle').click(); out.afterToggle = snap();
      // 작전판 확인용 수동 기록(점검 프로필 안에서만): A(150초)에는 가운데, 164초에는 왼쪽에 홈 7번
      if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
      const place = async (t, fx) => { await seekApp(t); $('number').value = '7'; $('add-home').click(); await sleep(100); const pr = $('pitch').getBoundingClientRect();
        $('pitch').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, clientX: pr.left + pr.width * fx, clientY: pr.top + pr.height / 2, pointerId: 1, button: 0})); await sleep(300); };
      await place(150, .5); await place(164, .25);
      await seekApp(164.5); out.boardNearB = {...snap(), tokens: tokens()};
      await seekApp(150); out.boardAtA = {...snap(), tokens: tokens()};
      $('speed').value = '1'; $('speed').dispatchEvent(new Event('change'));
      await v.play();
      const r = await waitWraps(3, '3 wraps at 1x', 60000);
      out.loop1x = r; out.wraps = r.log;
      // 2) Space(신뢰된 키)로 일시정지: 초점은 영상 밖(body)
      document.activeElement?.blur(); await sleep(1500);
      return [{kind: 'key', key: ' ', code: 'Space', vk: 32, text: ' ', wait: 1500}];
    },
    async () => {
      out.spacePause = {...snap(), note: 'Space 1회 → 일시정지, 구간·반복 유지'};
      await sleep(800); out.spacePauseStill = snap();
      return [{kind: 'key', key: ' ', code: 'Space', vk: 32, text: ' ', wait: 300}];
    },
    async () => {
      out.spaceResume = snap();
      const r = await waitWraps(1, 'wrap after resume', 25000); out.afterResume = r;
      // 3) 배속 0.5×·2×: 짧은 구간(150–153초)으로 각각 2회
      v.pause(); await seekApp(153); $('ab-set-b').click(); out.shortRange = status();
      for (const rate of ['0.5', '2']) {
        $('speed').value = rate; $('speed').dispatchEvent(new Event('change')); await seekApp(150); await v.play();
        const rr = await waitWraps(2, 'wraps at ' + rate, 30000); out['rate' + rate] = {rate: v.playbackRate, ...rr};
      }
      $('speed').value = '1'; $('speed').dispatchEvent(new Event('change'));
      // 4) 반복 끄면 현재 위치부터 계속 재생하고 B를 지나간다
      await wait(() => v.currentTime > 151 && v.currentTime < 152.5, 'mid range', 400);
      const offAt = v.currentTime; $('ab-toggle').click(); out.offClick = snap();
      { const log = wrapLog = []; await wait(() => v.currentTime > 154.5, 'pass B', 400); wrapLog = null; out.loopOff = {offAt: +offAt.toFixed(3), passed: snap(), seeksAfterOff: log.length}; }
      v.pause();
      // 5) B ≤ A 거절, A를 B 이후로 다시 지정하면 B 해제
      $('ab-toggle').click(); out.reOn = snap();
      await seekApp(149); $('ab-set-b').click(); out.rejectB = {...snap(), notice: $('notice').textContent};
      await seekApp(150); $('ab-set-b').click(); out.rejectBEqual = {...snap(), notice: $('notice').textContent};
      await seekApp(160); $('ab-set-a').click(); out.aPastB = {...snap(), notice: $('notice').textContent};
      $('ab-toggle').click(); out.toggleWithoutB = snap();
      // 6) B = 영상 끝: 끝에 닿으면 A로 돌아가 이어 재생
      const d = v.duration; $('ab-clear').click(); out.cleared = snap();
      await seekApp(d - 2.5); $('ab-set-a').click(); v.currentTime = d; await wait(() => !v.seeking && v.currentTime >= d - .05, 'to end'); await sleep(200);
      $('ab-set-b').click(); $('ab-toggle').click(); out.endRange = {...snap(), duration: d};
      v.currentTime = d - 2.5; await wait(() => !v.seeking, 'back'); await v.play();
      const re = await waitWraps(2, 'wraps at end', 30000); out.endLoop = re; out.endAfter = snap();
      v.pause();
      // 7) 쿼터 전환 시 구간 해제
      const sel = $('quarter'), other = [...sel.options].find(o => o.value !== sel.value), src0 = v.currentSrc;
      sel.value = other.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 1, 'quarter'); await sleep(600);
      out.afterQuarter = {...snap(), quarter: sel.value};
      // 8) 작전 구상 모드에서는 구간 버튼이 비활성(1Q로 돌아가 150초 배치로 작전을 만든다)
      { const s1 = v.currentSrc; sel.value = sel.options[0].value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s1 && v.readyState >= 2, 'q1 back'); await sleep(400); }
      await seekApp(150); $('ab-set-a').click(); await seekApp(152); $('ab-set-b').click(); $('ab-toggle').click();
      await seekApp(150); out.tacticPrep = {createDisabled: $('create-tactic').disabled, board: $('board-status').textContent};
      $('create-tactic').click(); await sleep(400); if ($('tactics-mode').getAttribute('aria-pressed') !== 'true') { $('tactics-mode').click(); await sleep(300); }
      const btn = () => Object.fromEntries(['ab-set-a', 'ab-set-b', 'ab-toggle', 'ab-clear'].map(id => [id, $(id).disabled]));
      out.tactics = {entered: $('tactics-mode').getAttribute('aria-pressed') === 'true', buttons: btn(), status: status(), paused: v.paused};
      $('analysis-mode').click(); await sleep(300); out.backToAnalysis = {buttons: btn(), status: status()};
      document.querySelector('.video-panel').scrollIntoView({block: 'start'});
      return null;
    },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { const input = await stages[i++](); return input ? {__input: input} : out; } catch (e) { out.error = String(e); return out; } };
  return window.__checkContinue();
})()
