// 사람 판정 도구 화면 로직. 출처·점수·표시 플래그는 항목 목록에 없으며 화면에도 나오지 않는다.
import * as C from './judge_core.mjs';

const $ = id => document.getElementById(id);
const video = $('video'), frameCtx = $('frame').getContext('2d'), zoomCtx = $('zoom').getContext('2d');
const S = {bundle: null, items: null, sha: null, doc: null, idx: 0, frame: null, shown: null, zoom: true, boxes: true, playing: false, pendingNote: {}};

function setStatus(text, cls = '') { $('status').textContent = text; $('status').className = cls; }
const storeKey = b => `lollolfc-judge-${b}`;
function readLocal(b) { try { return JSON.parse(localStorage.getItem(storeKey(b)) || 'null'); } catch { return null; } }
function writeLocal(doc) { try { localStorage.setItem(storeKey(doc.bundle), JSON.stringify(doc)); return true; } catch { return false; } }

async function sha256(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function loadBundle(bundle) {
  S.playing = false; video.pause();
  setStatus('불러오는 중');
  const text = await (await fetch(`./items/items-public-${bundle}.json`, {cache: 'no-store'})).text();
  S.items = JSON.parse(text); S.sha = await sha256(text); S.bundle = bundle;
  let server = null;
  try { const r = await (await fetch(`/api/judgments?bundle=${bundle}`, {cache: 'no-store'})).json(); server = r.ok ? r.doc : null; } catch { server = null; }
  const local = readLocal(bundle);
  const usable = d => d && d.items_file_sha256 === S.sha ? d : null;
  S.doc = C.mergeDocs(usable(local), usable(server)) || C.emptyDoc(S.items, S.sha);
  for (const b of document.querySelectorAll('[data-bundle]')) b.setAttribute('aria-pressed', String(b.dataset.bundle === bundle));
  const first = C.nextUnjudged(S.items, S.doc, -1);
  await openItem(first < 0 ? 0 : first);
  setStatus(server ? '이전 판정을 불러왔습니다' : '새로 시작합니다', 'ok');
}

function item() { return S.items.items[S.idx]; }

async function ensureVideo(path) {
  const want = '/video/' + encodeURIComponent(path.replace(/^video\//, ''));
  if (video.getAttribute('src') === want) return;
  video.setAttribute('src', want); S.shown = null;
  await new Promise((ok, fail) => { video.onloadeddata = ok; video.onerror = () => fail(new Error('영상을 열 수 없습니다')); });
}

async function showFrame(index) {
  const it = item();
  S.frame = C.clampFrame(it.frame_index, index);
  if (S.shown !== S.frame) {
    const presented = new Promise(r => video.requestVideoFrameCallback((now, meta) => r(meta)));
    video.currentTime = C.frameTime(S.frame);
    await new Promise(r => video.addEventListener('seeked', r, {once: true}));
    const meta = await Promise.race([presented, new Promise(r => setTimeout(() => r(null), 1500))]);
    const pts = meta ? Math.round(meta.mediaTime * C.TIMESCALE) : null;
    S.ptsOk = pts === S.frame * C.FRAME_TICKS; S.shown = S.frame;
  }
  draw();
}

function draw() {
  const it = item();
  frameCtx.drawImage(video, 0, 0, 1280, 720);
  for (const b of S.boxes ? C.boxesFor(it, S.frame) : []) {
    const [x0, y0, x1, y1] = b.bbox;
    frameCtx.lineWidth = 3; frameCtx.strokeStyle = b.color; frameCtx.setLineDash(b.dashed ? [6, 4] : []);
    const pad = b.circle ? 6 : 2;
    frameCtx.strokeRect(x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad);
    if (b.circle) { frameCtx.beginPath(); frameCtx.arc((x0 + x1) / 2, (y0 + y1) / 2, Math.max(x1 - x0, y1 - y0) + 14, 0, 2 * Math.PI); frameCtx.stroke(); }
    frameCtx.setLineDash([]); frameCtx.fillStyle = b.color; frameCtx.font = 'bold 16px sans-serif';
    frameCtx.fillText(b.label, x0, Math.max(16, y0 - pad - 6));
  }
  zoomCtx.fillStyle = '#000'; zoomCtx.fillRect(0, 0, 320, 240);
  if (S.zoom) {
    const [cx, cy] = C.focusCenter(it, S.frame);
    zoomCtx.imageSmoothingEnabled = false;
    zoomCtx.drawImage($('frame'), cx - 40, cy - 30, 80, 60, 0, 0, 320, 240);
  }
  const off = S.frame - it.frame_index;
  $('frameInfo').textContent = `${it.quarter}Q · 프레임 ${S.frame} (${(S.frame / 25).toFixed(2)}초)${off ? ` · 기준에서 ${off > 0 ? '+' : ''}${off}` : ' · 기준 프레임'} · `;
  $('toggleBoxes').textContent = S.boxes ? '박스 숨기기' : '박스 보이기';
  $('pts').textContent = S.ptsOk ? '화면 프레임 확인됨' : '화면 프레임 미확인(다시 누르거나 기준으로)';
  $('pts').className = S.ptsOk ? 'ok' : 'bad';
}

function renderPanel() {
  const it = item(), j = S.doc.judgments[it.id] || {};
  const p = C.progress(S.doc, S.items);
  $('progress').textContent = `${S.items.bundle_name} · 판정 ${p.done}/${p.total}`;
  $('itemNo').textContent = `${S.idx + 1} / ${S.items.items.length}`;
  $('question').textContent = it.bundle === 'B'
    ? '빨간 박스(끊기기 전)와 파란 박스(이어진 후)가 같은 사람입니까?'
    : '노란 표시 안의 물체가 경기에 쓰이고 있는 공입니까?';
  $('choices').replaceChildren(...S.items.choices.map((c, k) => {
    const b = document.createElement('button');
    b.innerHTML = `<kbd>${k + 1}</kbd>${C.CHOICE_LABELS[c]}`; b.setAttribute('aria-pressed', String(j.choice === c));
    b.onclick = () => judge({choice: c}); return b;
  }));
  const hasState = !!S.items.ball_state;
  $('stateBox').hidden = !(hasState && j.choice === 'ball');
  if (hasState) $('states').replaceChildren(...Object.entries(C.STATE_KEYS).map(([key, st]) => {
    const b = document.createElement('button');
    b.innerHTML = `<kbd>${key.toUpperCase()}</kbd>${C.STATE_LABELS[st]}`; b.setAttribute('aria-pressed', String(j.ball_state === st));
    b.onclick = () => judge({choice: 'ball', ball_state: st}); return b;
  }));
  if (document.activeElement !== $('note')) $('note').value = j.note ?? S.pendingNote[it.id] ?? '';
  $('jumpBefore').hidden = $('jumpAfter').hidden = it.bundle !== 'B';
}

async function openItem(i) {
  S.idx = (i + S.items.items.length) % S.items.items.length;
  const it = item();
  renderPanel();
  await ensureVideo(it.video_path);
  await showFrame(it.frame_index);
}

async function persist() {
  const localOk = writeLocal(S.doc);
  try {
    const r = await fetch('/api/judgments', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(S.doc)});
    const res = await r.json();
    if (!res.ok) throw new Error(res.error);
    setStatus(`저장됨 ${new Date().toLocaleTimeString('ko-KR')} · ${res.file}`, 'ok');
  } catch (e) {
    setStatus(`서버 저장 실패${localOk ? '(이 브라우저에는 저장됨)' : ''} — '내보내기'로 파일을 받아 두세요: ${e.message}`, 'bad');
  }
}

async function judge(change) {
  const it = item();
  const note = $('note').value;
  const before = S.doc;
  S.doc = C.applyJudgment(S.doc, it.id, {...change, note});
  if (S.doc === before) { S.pendingNote[it.id] = note; return; }
  renderPanel();
  await persist();
}

function exportDoc() {
  const blob = new Blob([JSON.stringify(S.doc, null, 1)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = `${S.doc.bundle_name}-${S.doc.session_date}.json`; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}

async function playAround() {
  const it = item();
  if (S.playing) { S.playing = false; video.pause(); return; }
  S.playing = true;
  const start = it.frame_index - C.MAX_OFFSET, end = it.frame_index + C.MAX_OFFSET;
  video.currentTime = C.frameTime(start);
  await new Promise(r => video.addEventListener('seeked', r, {once: true}));
  const tick = (now, meta) => {
    if (!S.playing) return;
    const f = Math.round(meta.mediaTime * 25);
    S.frame = C.clampFrame(it.frame_index, f); S.shown = null; S.ptsOk = true; draw();
    if (f >= end) { S.playing = false; video.pause(); showFrame(it.frame_index); return; }
    video.requestVideoFrameCallback(tick);
  };
  video.requestVideoFrameCallback(tick);
  video.play().catch(e => { S.playing = false; setStatus('재생 실패: ' + e.message, 'bad'); });
}

// 버튼
for (const b of document.querySelectorAll('[data-bundle]')) b.onclick = () => loadBundle(b.dataset.bundle);
$('prevItem').onclick = () => openItem(S.idx - 1);
$('nextItem').onclick = () => { const n = C.nextUnjudged(S.items, S.doc, S.idx); openItem(n < 0 ? S.idx + 1 : n); };
for (const [id, d] of [['fm5', -5], ['fm1', -1], ['fp1', 1], ['fp5', 5]]) $(id).onclick = () => showFrame(S.frame + d);
$('fbase').onclick = () => showFrame(item().frame_index);
$('jumpBefore').onclick = () => showFrame(item().before.frame_index);
$('jumpAfter').onclick = () => showFrame(item().after.frame_index);
$('play').onclick = playAround;
$('export').onclick = exportDoc;
function toggleBoxes() { S.boxes = !S.boxes; draw(); }
$('toggleBoxes').onclick = toggleBoxes;
$('note').addEventListener('change', () => { if (S.doc.judgments[item().id]) judge({}); else S.pendingNote[item().id] = $('note').value; });

// 키보드(메모 입력 중에는 가로채지 않는다)
document.addEventListener('keydown', e => {
  const t = e.target;
  if ((t && typeof t.closest === 'function' && t.closest('textarea,input,select')) || e.ctrlKey || e.altKey || e.metaKey || !S.items) return;
  const k = e.key.toLowerCase();
  const choice = {'1': 0, '2': 1, '3': 2}[e.key];
  if (choice !== undefined) { e.preventDefault(); judge({choice: S.items.choices[choice]}); return; }
  if (S.items.ball_state && C.STATE_KEYS[k]) { e.preventDefault(); judge({choice: 'ball', ball_state: C.STATE_KEYS[k]}); return; }
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); showFrame(S.frame + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 5 : 1)); return; }
  if (e.key === 'Home') { e.preventDefault(); showFrame(item().frame_index); return; }
  if (k === 'n' || e.key === 'Enter') { e.preventDefault(); $('nextItem').click(); return; }
  if (k === 'p') { e.preventDefault(); openItem(S.idx - 1); return; }
  if (k === 'z') { e.preventDefault(); S.zoom = !S.zoom; draw(); return; }
  if (k === 'b') { e.preventDefault(); toggleBoxes(); return; }
  if (e.key === ' ') { e.preventDefault(); playAround(); }
});

window.judgeTool = S;   // 시험용 상태 확인(판정 대행 아님)
loadBundle(new URLSearchParams(location.search).get('bundle') || 'A').catch(e => setStatus('불러오기 실패: ' + e.message, 'bad'));
