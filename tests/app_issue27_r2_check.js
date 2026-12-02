// #27 2회차(버튼 정리) 수락 확인: 기본 화면 조작 수, 모드별 패널, 3D 카메라는 3D일 때만, 파일 메뉴, 접은 묶음, 구간 해제 표시, 작전 만들기 흐름, 단축키.
// __CHECK_ARG__ = {q: 1, t: 30}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(600);
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const ctl = () => [...document.querySelectorAll('button, select, input, a[href], summary, [role=button]')].filter(el => el.id !== 'video' && !el.closest('#tokens') && vis(el));   // 판 위 선수·공 토큰은 기록 내용이라 조작 수에서 뺀다
  const out = {width: innerWidth};
  out.defaultVisible = ctl().length; out.defaultIds = ctl().map(el => el.id || el.tagName.toLowerCase() + ':' + el.textContent.trim().slice(0, 12));
  out.defaultFolds = Object.fromEntries(['file-menu', 'fine-seek', 'board-legend', 'layer-panel', 'field-settings', 'manual-panel', 'scene-panel'].map(id => [id, $(id) ? ($(id).open ? 'open' : 'closed') : 'missing']));
  out.removed = Object.fromEntries(['example', 'camera-x', 'camera-y', 'camera-width', 'camera-height', 'camera-record', 'camera-toggle', 'camera-mask'].map(id => [id, !$(id)]));
  out.panels = {analysis: {scene: vis($('scene-panel').querySelector('summary')), tactic: vis($('create-tactic')), view3d: vis($('view-top'))}};
  // 파일 메뉴: 열면 네 항목이 보임
  $('file-menu').open = true; await sleep(100);
  out.fileMenu = ['export', 'import-trigger', 'youtube-url', 'youtube-download'].map(id => vis($(id))).concat(vis(document.querySelector('.file-menu-body a')));
  $('file-menu').open = false;
  // 구간 해제: 구간이 없을 때 숨김, A를 정하면 보임, 해제하면 다시 숨김
  $('time-input').value = ARG.t; $('seek').click(); await sleep(400);
  out.abClear = {empty: vis($('ab-clear'))};
  document.body.dispatchEvent(new KeyboardEvent('keydown', {key: '[', bubbles: true, cancelable: true})); await sleep(150);   // #33: A 지정 버튼 대신 [ 키
  out.abClear.afterA = vis($('ab-clear'));
  $('ab-clear').click(); await sleep(150); out.abClear.afterClear = vis($('ab-clear'));
  // 단축키(세부 이동이 접혀 있어도): → 10초, Space 재생
  const t0 = v.currentTime; document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', code: 'ArrowRight', bubbles: true})); await sleep(500);
  out.keyRight = +(v.currentTime - t0).toFixed(2);
  // 3D 보기일 때만 3D 카메라
  $('view-3d').click(); await sleep(250); out.panels.view3dOn = vis($('view-top')); $('view-2d').click(); await sleep(250); out.panels.view3dOff = vis($('view-top'));
  // 작전 구상 모드: 작전이 없어도 들어가고, 작전 패널만 보임. 분석 배치가 있으면 그 모드에서 작전을 만든다
  const stages = [
    async () => {
      $('number').value = '9'; $('add-home').click(); await sleep(100);
      $('pitch').scrollIntoView({block: 'center'}); await sleep(200);
      const pr = $('pitch').getBoundingClientRect();
      return [{kind: 'click', x: pr.left + pr.width * 0.5, y: pr.top + pr.height * 0.5, wait: 600}];
    },
    async () => {
      out.placed = document.querySelectorAll('#tokens .token').length;
      $('tactics-mode').click(); await sleep(300);
      out.panels.tactics = {mode: document.body.dataset.mode, scene: vis($('scene-panel').querySelector('summary')), tacticPanel: vis($('create-tactic')), createEnabled: !$('create-tactic').disabled, notice: $('notice').textContent.slice(0, 60)};
      $('create-tactic').click(); await sleep(400);
      out.panels.afterCreate = {mode: document.body.dataset.mode, tactics: $('tactic-select').options.length - 1, tokens: document.querySelectorAll('#tokens .token').length, drawEnabled: !$('draw-arrow').disabled};
      $('analysis-mode').click(); await sleep(300);
      out.panels.backToAnalysis = {scene: vis($('scene-panel').querySelector('summary')), tacticPanel: vis($('create-tactic'))};
      out.overflowX = document.documentElement.scrollWidth - innerWidth;
      return null;
    },
  ];
  let i = 0;
  window.__checkContinue = async () => { try { const input = await stages[i++](); return input ? {__input: input} : out; } catch (e) { out.error = String(e); return out; } };
  return window.__checkContinue();
})()
