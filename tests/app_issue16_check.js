// #16 영상 기본 컨트롤: 처음부터 controls가 보이는지, 신뢰된 키(Space/←/→)가 한 번만 동작하는지,
// 기본 컨트롤 조작(직접 currentTime/playbackRate 변경, 재생 버튼 클릭)에 앱 시각·배속·재생 버튼이 따라가는지 본다.
// 단계형: {__input:[...]}를 돌려주면 러너가 CDP Input으로 실제 입력을 보내고 window.__checkContinue()를 부른다.
(async () => {
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const out = {width: innerWidth, steps: []};
  const ev = {play: 0, pause: 0, seeked: 0};
  for (const k of Object.keys(ev)) v.addEventListener(k, () => ev[k]++);
  const reset = () => { for (const k of Object.keys(ev)) ev[k] = 0; };
  const snap = () => ({t: +v.currentTime.toFixed(3), paused: v.paused, rate: v.playbackRate, ev: {...ev}, clock: $('clock').textContent,
    timeline: +Number($('timeline').getAttribute('aria-valuenow')).toFixed(3), playText: $('play').textContent, speed: $('speed').value, active: document.activeElement?.id || document.activeElement?.tagName});
  const SPACE = {kind: 'key', key: ' ', code: 'Space', vk: 32, text: ' ', wait: 800};
  const RIGHT = {kind: 'key', key: 'ArrowRight', code: 'ArrowRight', vk: 39, wait: 800};
  const LEFT = {kind: 'key', key: 'ArrowLeft', code: 'ArrowLeft', vk: 37, wait: 800};
  const seekApp = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(200); };

  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  const r = v.getBoundingClientRect();
  out.initial = {controlsAttr: v.hasAttribute('controls'), controls: v.controls, rect: [r.left, r.top, r.width, r.height].map(Math.round),
    loadingHidden: $('video-loading').hidden, mode: $('analysis-mode').getAttribute('aria-pressed')};
  // 화면 안으로 스크롤해 실제 클릭이 영상에 닿게 한다
  v.scrollIntoView({block: 'center'}); await sleep(200);

  const stages = [
    async () => { // 1) 영상에 초점 + Space 1회
      await seekApp(60); v.pause(); v.focus(); await sleep(100); reset();
      out.steps.push({name: 'before-space', ...snap()});
      return [SPACE];
    },
    async () => {
      out.steps.push({name: 'after-space', ...snap(), expect: 'play 1회, 재생 중, 버튼=일시정지'});
      v.pause(); await sleep(300); await seekApp(60); v.focus(); reset();
      out.steps.push({name: 'before-right', ...snap()});
      return [RIGHT];
    },
    async () => {
      out.steps.push({name: 'after-right', ...snap(), expect: '+10초 한 번(70)'});
      reset(); return [LEFT];
    },
    async () => {
      out.steps.push({name: 'after-left', ...snap(), expect: '−10초 한 번(60)'});
      // 기본 컨트롤 재생 버튼(왼쪽 아래)을 실제 클릭
      v.pause(); await sleep(200); reset();
      const b = v.getBoundingClientRect();
      out.steps.push({name: 'before-native-click', ...snap()});
      // 영상 가운데 클릭: 크롬 기본 컨트롤은 화면 클릭으로 재생/정지를 바꾼다(버튼 위치는 크롬 UI 의존이라 가운데를 쓴다)
      return [{kind: 'click', x: b.left + b.width / 2, y: b.top + b.height / 2, wait: 900}];
    },
    async () => {
      out.steps.push({name: 'after-native-click', ...snap(), expect: '클릭 1회로 재생 상태 1회 변경(정확한 버튼 위치는 크롬 UI 의존)'});
      // 클릭 뒤 초점이 기본 컨트롤 안(그림자 DOM 버튼)에 있을 때 Space 1회
      reset(); return [SPACE];
    },
    async () => {
      out.steps.push({name: 'after-space-on-native-button', ...snap(), expect: '재생 상태 1회만 변경'});
      v.pause(); await sleep(300);
      // 기본 컨트롤 탐색과 같은 효과: currentTime 직접 변경
      v.currentTime = 123.4; await wait(() => !v.seeking && Math.abs(v.currentTime - 123.4) < .06, 'native seek'); await sleep(400);
      out.steps.push({name: 'native-seek-123.4', ...snap(), boardStatus: $('board-status').textContent});
      // 기본 메뉴 배속과 같은 효과: playbackRate 직접 변경(목록에 있는 값, 없는 값)
      v.playbackRate = 1.5; await sleep(200); out.steps.push({name: 'native-rate-1.5', ...snap()});
      v.playbackRate = 1.75; await sleep(200); out.steps.push({name: 'native-rate-1.75', ...snap(), options: [...$('speed').options].map(o => o.value)});
      // 쿼터 전환 뒤에도 배속 유지
      const sel = $('quarter'), other = [...sel.options].find(o => o.value !== sel.value);
      if (other) { const src0 = v.currentSrc; sel.value = other.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== src0 && v.readyState >= 1, 'quarter', 600); await sleep(600);
        out.steps.push({name: 'after-quarter-change', ...snap(), quarter: sel.value}); }
      // 앱 배속 선택 → 영상
      $('speed').value = '0.5'; $('speed').dispatchEvent(new Event('change')); await sleep(200); out.steps.push({name: 'app-rate-0.5', ...snap()});
      $('speed').value = '1'; $('speed').dispatchEvent(new Event('change'));
      // 작전 구상 모드에서는 기본 컨트롤도 꺼진다
      // 작전은 위치가 있어야 만들 수 있다: 2D 보기에서 홈 선수 하나를 놓는다(점검 프로필 안에서만)
      if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
      $('number').value = '7'; $('add-home').click(); await sleep(100);
      const pr = $('pitch').getBoundingClientRect();
      $('pitch').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, clientX: pr.left + pr.width / 2, clientY: pr.top + pr.height / 2, pointerId: 1, button: 0}));
      await sleep(400);
      out.tacticPrep = {createDisabled: $('create-tactic').disabled, board: $('board-status').textContent};
      $('create-tactic').click(); await sleep(400);
      $('tactics-mode').click(); await sleep(300); out.tactics = {entered: $('tactics-mode').getAttribute('aria-pressed') === 'true', controls: v.controls};
      $('analysis-mode').click(); await sleep(300); out.backToAnalysis = {controls: v.controls};
      return null;
    },
  ];
  let i = 0;
  const next = async () => {
    const input = await stages[i++]();
    if (input) return {__input: input};
    document.querySelector('.video-panel')?.scrollIntoView();
    return out;
  };
  window.__checkContinue = next;
  return next();
})()
