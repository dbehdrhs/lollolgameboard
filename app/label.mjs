// 채점 화면 컨트롤러. 정답은 POST /api/labels로 서버 파일(analysis/work/labels)에만 저장한다(localStorage 안 씀).
import * as C from './label_core.mjs';

const $ = id => document.getElementById(id);
const NS = 'http://www.w3.org/2000/svg';
const ui = {
  rater: $('lb-rater'), pass: $('lb-pass'), frame: $('lb-frame'), progress: $('lb-progress'), notice: $('lb-notice'),
  title: $('lb-title'), sub: $('lb-sub'), img: $('lb-img'), svg: $('lb-svg'), stage: $('lb-stage'), note: $('lb-note'),
  skip: $('lb-skip'), problems: $('lb-problems'), save: $('lb-save'), msg: $('lb-msg'), savedState: $('lb-saved-state'),
  ballDetRow: $('ball-det-row'), ballDetText: $('ball-det-text'), ballText: $('ball-text'), personText: $('person-text'),
  video: $('lb-video'), videoBox: $('lb-video-box'), zoomVal: $('zoom-val'),
};
let holdout = null, saved = [], list = [], idx = 0, cur = null, state = null, tool = 'judge', brush = 'correct', zoom = 1, drag = null, sel = -1, videos = [];

const pass = () => Number(ui.pass.value);
const key = f => `${f.quarter}:${f.frame}`;
const savedFor = f => saved.find(r => r.pass === pass() && r.quarter === f.quarter && r.frame === f.frame);
const pad = n => String(n).padStart(6, '0');

function notice(text, error = false) { ui.notice.textContent = text; ui.notice.classList.toggle('error', error); }
function msg(text, cls = '') { ui.msg.textContent = text; ui.msg.className = cls; }

async function getJSON(url) {
  const r = await fetch(url, {cache: 'no-store'});
  if (!r.ok) throw new Error(`${url} → ${r.status}`);
  return r.json();
}

async function refreshStatus() {
  saved = (await getJSON('/api/labels/status')).saved;
  const mine = saved.filter(r => r.pass === pass());
  const done = mine.filter(r => r.status === 'done').length, skip = mine.filter(r => r.status === 'skip').length;
  ui.progress.textContent = `저장 ${mine.length}/${list.length} (완료 ${done} · 못 채움 ${skip})`;
  renderFrameList();
}

function renderFrameList() {
  const keep = ui.frame.value;
  ui.frame.replaceChildren(...list.map((f, k) => {
    const s = savedFor(f);
    const o = new Option(`${s ? (s.status === 'skip' ? '△' : '✓') : '·'} ${f.quarter}Q ${C.fmtTime(f.time_s)} · ${C.SCENE_KO[f.scene] || f.scene} · #${f.frame}`, String(k));
    return o;
  }));
  ui.frame.value = keep || String(idx);
}

async function openFrame(k) {
  if (!list.length) return;
  idx = (k + list.length) % list.length; cur = list[idx]; ui.frame.value = String(idx); sel = -1;
  const id = `q${cur.quarter}_${pad(cur.frame)}`;
  ui.title.textContent = `${cur.quarter}Q ${C.fmtTime(cur.time_s)} (프레임 ${cur.frame})`;
  ui.sub.textContent = `장면: ${C.SCENE_KO[cur.scene] || cur.scene}${cur.second_rater ? ' · 두 번째 판정 대상' : ''}`;
  msg('');
  const det = await getJSON(`/labels/det/${id}.json`);
  const s = savedFor(cur);
  let prev = null;
  if (s) prev = await getJSON(`/labels/${pass() === 2 ? 'second/' : ''}${id}.json`).catch(() => null);
  state = C.initialState(det, prev);
  ui.savedState.textContent = prev ? `저장됨 · ${prev.rater} · ${prev.saved_at} · ${prev.revision}번째` : '아직 저장 안 함';
  ui.note.value = state.note; ui.skip.checked = state.status === 'skip';
  ui.img.src = `/labels/frames/q${cur.quarter}_f${pad(cur.frame)}.jpg`;
  if (ui.videoBox.open) seekVideo();
  render();
}

function el(name, attrs) { const e = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; }

function render() {
  const g = [];
  state.persons.forEach((p, k) => {
    const [x0, y0, x1, y1] = p.bbox;
    const r = el('rect', {x: x0, y: y0, width: x1 - x0, height: y1 - y0, class: `v-${p.verdict ?? 'none'}${k === sel ? ' sel' : ''}`, 'data-k': k});
    const t = el('title', {}); t.textContent = `${p.verdict ? C.VERDICT_KO[p.verdict] : '미판정'}${p.score != null ? ` · 점수 ${p.score}` : ''}`; r.append(t);
    g.push(r);
  });
  if (state.ballDet) {
    const [x0, y0, x1, y1] = state.ballDet.bbox, r = Math.max(9, (x1 - x0) / 2 + 5, (y1 - y0) / 2 + 5);
    g.push(el('circle', {cx: state.ballDet.xy[0], cy: state.ballDet.xy[1], r, class: 'ball-det'}));
  }
  if (state.ball.state === 'visible' && state.ball.xy) {
    const [x, y] = state.ball.xy;
    g.push(el('path', {d: `M${x - 7} ${y - 7}L${x + 7} ${y + 7}M${x - 7} ${y + 7}L${x + 7} ${y - 7}`, class: 'ball-truth'}));
  }
  if (drag?.rect) g.push(el('rect', {x: drag.rect[0], y: drag.rect[1], width: drag.rect[2] - drag.rect[0], height: drag.rect[3] - drag.rect[1], class: 'drag'}));
  ui.svg.replaceChildren(...g);
  ui.svg.classList.toggle('hide-ok', $('hide-ok').checked);
  // 옆 패널
  ui.ballDetRow.hidden = !state.ballDet;
  if (state.ballDet) ui.ballDetText.textContent = `자동 공(주황 원, 점수 ${state.ballDet.score}): ${state.ball.det_verdict ? C.VERDICT_KO[state.ball.det_verdict] : '미판정'}`;
  for (const b of ui.ballDetRow.querySelectorAll('button')) b.setAttribute('aria-pressed', String(state.ball.det_verdict === b.dataset.balldet));
  for (const b of document.querySelectorAll('[data-ball]')) b.setAttribute('aria-pressed', String(state.ball.state === b.dataset.ball));
  ui.ballText.textContent = state.ball.state ? `${C.BALL_KO[state.ball.state]}${state.ball.xy ? ` (${state.ball.xy.join(', ')})` : ''}` : (state.ballDet ? '' : '자동 공 검출 없음 — 공이 보이면 위치를 찍고, 없으면 "공 없음"');
  const c = C.counts(state);
  ui.personText.textContent = `자동 박스 ${state.persons.filter(p => p.det !== null).length}개 · 맞음 ${c.correct} · 틀림 ${c.wrong} · 불확실 ${c.uncertain} · 미판정 ${c.none} · 추가 ${c.added}`;
  const probs = C.problems(state);
  ui.problems.replaceChildren(...probs.map(p => Object.assign(document.createElement('li'), {textContent: p})));
  ui.save.disabled = !ui.rater.value || !!probs.length;
  if (!ui.rater.value) msg('먼저 판정자를 고르세요.', 'error');
}

function svgPoint(ev) {
  const r = ui.svg.getBoundingClientRect();
  return [(ev.clientX - r.left) / r.width * C.W, (ev.clientY - r.top) / r.height * C.H];
}

ui.svg.addEventListener('pointerdown', ev => {
  if (!state || ev.button !== 0) return;
  const [x, y] = svgPoint(ev);
  if (tool === 'ball') { C.setBallXY(state, x, y); render(); return; }
  const hit = C.hitBox(state.persons, x, y);
  if (tool === 'judge') {
    if (hit >= 0) { sel = hit; if (state.persons[hit].verdict === 'added') { render(); return; } C.setPersonVerdict(state, hit, brush); render(); }
    return;
  }
  if (tool === 'add') {
    if (hit >= 0 && state.persons[hit].verdict === 'added') { C.removeAdded(state, hit); sel = -1; render(); return; }
    drag = {a: [x, y], rect: null}; try { ui.svg.setPointerCapture(ev.pointerId); } catch {}
  }
});
ui.svg.addEventListener('pointermove', ev => { if (drag) { drag.rect = C.normRect(drag.a, svgPoint(ev)); render(); } });
ui.svg.addEventListener('pointerup', ev => {
  if (!drag) return;
  const rect = C.normRect(drag.a, svgPoint(ev)); drag = null;
  if (C.addBox(state, rect)) sel = state.persons.length - 1;
  render();
});

function setTool(t) {
  tool = t;
  for (const [id, v] of [['tool-judge', 'judge'], ['tool-ball', 'ball'], ['tool-add', 'add']]) $(id).setAttribute('aria-pressed', String(t === v));
}
function setBrush(b) {
  brush = b;
  for (const v of C.VERDICTS) $(`brush-${v}`).setAttribute('aria-pressed', String(v === b));
  setTool('judge');
}
function setZoom(z) { zoom = Math.min(4, Math.max(1, z)); ui.stage.style.setProperty('--zoom', zoom); ui.zoomVal.textContent = `${zoom}×`; }

$('tool-judge').onclick = () => setTool('judge');
$('tool-ball').onclick = () => setTool('ball');
$('tool-add').onclick = () => setTool('add');
for (const v of C.VERDICTS) $(`brush-${v}`).onclick = () => setBrush(v);
$('zoom-in').onclick = () => setZoom(zoom + 1);
$('zoom-out').onclick = () => setZoom(zoom - 1);
$('hide-ok').onchange = () => render();
for (const b of ui.ballDetRow.querySelectorAll('button')) b.onclick = () => { C.setBallDetVerdict(state, b.dataset.balldet); render(); };
for (const b of document.querySelectorAll('[data-ball]')) b.onclick = () => {
  if (b.dataset.ball === 'visible') { setTool('ball'); if (!state.ball.xy) { state.ball.state = 'visible'; } else C.setBallState(state, 'visible'); }
  else C.setBallState(state, b.dataset.ball);
  render();
};
$('fill-correct').onclick = () => { C.fillRemaining(state, 'correct'); render(); };
$('fill-uncertain').onclick = () => { C.fillRemaining(state, 'uncertain'); render(); };
ui.note.oninput = () => { state.note = ui.note.value; render(); };
ui.skip.onchange = () => { state.status = ui.skip.checked ? 'skip' : 'done'; state.edits.push(`status=${state.status}`); render(); };
ui.rater.onchange = () => { try { sessionStorage.setItem('lb-rater', ui.rater.value); } catch {} render(); };
ui.pass.onchange = async () => { list = C.targets(holdout, pass()); idx = 0; await refreshStatus(); await openFrame(Math.max(0, C.nextUnsaved(list, saved, pass(), -1))); };
ui.frame.onchange = () => openFrame(Number(ui.frame.value));
$('lb-prev').onclick = () => openFrame(idx - 1);
$('lb-next').onclick = () => openFrame(idx + 1);
$('lb-next-todo').onclick = () => { const k = C.nextUnsaved(list, saved, pass(), idx); if (k < 0) notice('이 차례의 프레임을 모두 저장했습니다.'); else openFrame(k); };
ui.save.onclick = save;

async function save() {
  if (!state || ui.save.disabled) return;
  ui.save.disabled = true; msg('저장 중…');
  try {
    const body = C.toPayload(state, {quarter: cur.quarter, frame: cur.frame, rater: ui.rater.value, pass: pass()});
    const r = await fetch('/api/labels', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || r.status);
    await refreshStatus();
    const k = C.nextUnsaved(list, saved, pass(), idx);
    if (k < 0) notice('이 차례의 프레임을 모두 저장했습니다. 수고하셨습니다.'); else await openFrame(k);
    msg(`앞 프레임 저장됨: ${d.file} (${d.revision}번째)`, 'ok');
  } catch (e) { msg(`저장 실패: ${e.message}`, 'error'); ui.save.disabled = false; }
}

function seekVideo() {
  const v = videos.find(x => x.quarter === cur.quarter);
  if (!v) return;
  const src = `/video/${encodeURIComponent(v.name)}`;
  if (!ui.video.src.endsWith(src)) ui.video.src = src;
  const go = () => { ui.video.currentTime = (cur.frame + 0.5) / 25; };
  if (ui.video.readyState >= 1) go(); else ui.video.addEventListener('loadedmetadata', go, {once: true});
}
ui.videoBox.addEventListener('toggle', () => { if (ui.videoBox.open) seekVideo(); else ui.video.pause(); });

document.addEventListener('keydown', ev => {
  if (ev.target.closest('input,textarea,select') || ev.ctrlKey || ev.metaKey || ev.altKey || !state) return;
  const k = ev.key.toLowerCase();
  if (k === '1') setBrush('correct'); else if (k === '2') setBrush('wrong'); else if (k === '3') setBrush('uncertain');
  else if (k === 'j') setTool('judge'); else if (k === 'b') setTool('ball'); else if (k === 'a') setTool('add');
  else if (k === '0') { C.setBallState(state, 'absent'); render(); }
  else if (k === 'enter') save();
  else if (k === 'arrowleft') openFrame(idx - 1); else if (k === 'arrowright') openFrame(idx + 1);
  else return;
  ev.preventDefault();
});

(async () => {
  try {
    const st = await getJSON('/api/labels/status');
    if (!st.holdout) { notice('채점 프레임 목록(analysis/work/labels/holdout.json)이 아직 없습니다. dev에게 알려 주세요.', true); return; }
    holdout = await getJSON(`/labels/${st.holdout}`);
    videos = await getJSON('/api/videos').catch(() => []);
    try { ui.rater.value = sessionStorage.getItem('lb-rater') || ''; } catch {}
    list = C.targets(holdout, pass());
    notice(`채점 프레임 ${holdout.frames.length}장(holdout ${holdout.version}). 판정자를 고르고 프레임마다 공과 선수 박스를 판정한 뒤 저장하세요. 저장하면 다음 미저장 프레임으로 넘어갑니다.`);
    await refreshStatus();
    await openFrame(Math.max(0, C.nextUnsaved(list, saved, pass(), -1)));
  } catch (e) { notice(`불러오기 실패: ${e.message}`, true); }
})();
