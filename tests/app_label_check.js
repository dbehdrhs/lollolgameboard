// 채점 화면(app/dev/label.html)을 실제 앱 서버에서 확인한다: 같은 출처 iframe으로 열어 판정자 dev-test로 1프레임 판정·저장.
// #36 후속(PM 12-02 01:22Z): 실제 정답 폴더에 절대 쓰지 않는다. 반드시 appcheck --labels-test(시험 정답 폴더)로 돌린다.
// 시작 전에 /api/labels/status의 test_folder가 true인지 확인하고, 아니면 아무것도 저장하지 않고 멈춘다.
(async () => {
  const ARG = __CHECK_ARG__ || {};
  { const st = await fetch('/api/labels/status', {cache: 'no-store'}).then(r => r.ok ? r.json() : null).catch(() => null);
    if (!st || st.test_folder !== true) return {aborted: true, reason: '시험 정답 폴더가 아님(appcheck --labels-test로 실행). 실제 정답에 쓰지 않으려고 멈춤', status: st ? {test_folder: st.test_folder, saved: (st.saved || []).length} : null}; }
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const out = {};
  const old = document.getElementById('lb-check'); if (old) old.remove();
  const fr = Object.assign(document.createElement('iframe'), {id: 'lb-check', src: '/app/dev/label.html'});
  fr.style.cssText = `position:fixed;inset:0;width:${ARG.width || innerWidth}px;height:${innerHeight}px;z-index:99999;background:#10191e;border:0`;
  document.body.append(fr);
  await wait(() => fr.contentDocument?.getElementById('lb-svg'), 'page');
  const d = fr.contentDocument, $ = id => d.getElementById(id), W = fr.contentWindow;
  out.headerLink = !!document.querySelector('a[href="/app/dev/label.html"]');
  await wait(() => $('lb-img').complete && $('lb-img').naturalWidth > 0 && $('lb-svg').children.length > 0, 'frame');
  out.notice = $('lb-notice').textContent.slice(0, 60);
  out.progressBefore = $('lb-progress').textContent;
  out.title = $('lb-title').textContent;
  out.rects = $('lb-svg').querySelectorAll('rect').length;
  out.ballDet = !!$('lb-svg').querySelector('.ball-det');
  out.saveDisabledNoRater = $('lb-save').disabled;
  $('lb-rater').value = 'dev-test'; $('lb-rater').dispatchEvent(new W.Event('change'));
  out.problemsBefore = [...$('lb-problems').children].map(li => li.textContent);
  // 공: 자동 공이 있으면 맞음, 없으면 공 없음
  if (out.ballDet) d.querySelector('[data-balldet="correct"]').click(); else d.querySelector('[data-ball="absent"]').click();
  // 첫 박스를 '틀림'으로 클릭
  const svg = $('lb-svg'), R = svg.getBoundingClientRect();
  const toClient = (x, y) => [R.left + x / 1280 * R.width, R.top + y / 720 * R.height];
  const fire = (type, x, y) => { const [cx, cy] = toClient(x, y); svg.dispatchEvent(new W.PointerEvent(type, {clientX: cx, clientY: cy, button: 0, bubbles: true, pointerId: 1})); };
  const r0 = svg.querySelector('rect'), bx = +r0.getAttribute('x') + (+r0.getAttribute('width')) / 2, by = +r0.getAttribute('y') + (+r0.getAttribute('height')) / 2;
  $('brush-wrong').click(); fire('pointerdown', bx, by); await sleep(50);
  out.firstBoxClass = svg.querySelector('rect').getAttribute('class');
  $('fill-correct').click();
  // 빠진 선수 박스 하나 추가(끌어 그리기)
  $('tool-add').click(); fire('pointerdown', 20, 600); fire('pointermove', 40, 650); fire('pointerup', 45, 660); await sleep(50);
  out.addedRects = svg.querySelectorAll('rect.v-added').length;
  $('lb-note').value = 'dev-test 자기 확인(지울 파일)'; $('lb-note').dispatchEvent(new W.Event('input'));
  out.problemsAfter = [...$('lb-problems').children].map(li => li.textContent);
  out.saveEnabled = !$('lb-save').disabled;
  const t0 = $('lb-title').textContent;
  $('lb-save').click();
  await wait(() => $('lb-title').textContent !== t0, 'advance', 300).catch(() => {});
  out.afterSaveTitle = $('lb-title').textContent;
  out.msg = $('lb-msg').textContent;
  out.progressAfter = $('lb-progress').textContent;
  const st = await (await fetch('/api/labels/status', {cache: 'no-store'})).json();
  out.savedRows = st.saved;
  out.localStorageKeys = Object.keys(W.localStorage).filter(k => k.startsWith('lb'));
  out.layout = {docW: d.documentElement.scrollWidth, viewW: W.innerWidth};
  if (ARG.keep) return out;
  return out;
})()
