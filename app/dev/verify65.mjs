// #65 새 2시점 경기 검증 확인(설계 docs/design/verify-65.md). 두 지도(A 단독, 통합)가 다른 곳만 묻는다. 사람은 선수 수를 세지 않는다.
// 질문 자료는 analysis/calib65/verify65.py가 만든 /app/dev/verify65-<경기>.json, 답은 결과 글의 truth65-json 줄로 나가고 judge65.py가 판정 3·4·8을 계산한다.
// 공 후보의 출처(A 단독·통합)는 자료의 src에만 있고 화면과 결과 글에는 쓰지 않는다(가·나로 가림).
import {toVideo, fmtSec} from '/app/sync_core.mjs';

const match = new URLSearchParams(location.search).get('match') ?? '';
const HALF_FRAME = 0.02;   // 25fps 격자 프레임 i는 (i+0.5)/25에 보이는 화면이다(검출 실행기와 같음)
const M = 3;               // 미니맵 여백(m)
const ZF = 0.125;          // 확대 창이 보이는 화면 비율(1920 기준 240×135 → 720×405, 3배)
const ONE_ZOOM = 0.2 * ZF; // 두 후보가 이보다 가까우면 확대 창 하나(둘 다 창 중심에서 10% 안)
const SEC_PER_Q = 30;      // 남은 시간 어림
const ANS = {
  p: [['new', '새 선수'], ['dup', '파란 링과 같은 선수'], ['no', '선수 아님']],
  b1: [['yes', '맞음'], ['no', '아님']],
  b2: [['ga', '가'], ['na', '나'], ['none', '둘 다 아님']],
};
const TEXT = {new: '새 선수', dup: '같은 선수', no: '선수 아님', yes: '맞음', ga: '가', na: '나', none: '둘 다 아님', both: '둘 다 맞음', unknown: '모르겠음'};
const $ = id => document.getElementById(id);
const A = $('vf-a'), B = $('vf-b'), NS = 'http://www.w3.org/2000/svg';
let doc, qs = [], va, vb, idx = 0, sel = null, zooms = [], replayTimer = null, state = {answers: {}, idx: 0}, KEY = '';
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* 저장 못 해도 결과 글은 남는다 */ } };
const msg = (t, cls = '') => { $('vf-msg').textContent = t; $('vf-msg').className = cls; };
const src = f => '/' + f.split('\\').join('/').split('/').map(encodeURIComponent).join('/');
const cur = () => qs[idx];
const answersOf = q => q.kind === 'p' ? ANS.p : q.cands.length === 1 ? ANS.b1 : q.allow_both ? [...ANS.b2, ['both', '둘 다 맞음']] : ANS.b2;
const nDone = () => qs.filter(q => state.answers[q.id]).length;
// 묻는 대상(노랑 y)과 견줄 대상(파랑 b). 세 곳(A 영상, B 영상, 미니맵)과 확대 창이 같은 글자를 쓴다
function marks(q) {
  if (q.kind === 'p') return [{m: 'y', n: q.id, X: q.X, Y: q.Y, pa: q.pa, pb: q.pb, raw: q.pa_raw}, ...(q.near ? [{m: 'b', n: '기존', ...q.near}] : [])];
  return q.cands.map((c, k) => ({m: k ? 'b' : 'y', n: q.cands.length === 1 ? q.id : k ? '나' : '가', ball: true, ...c}));
}
function pick(m) {
  sel = sel === m ? null : m;
  for (const e of document.querySelectorAll('[data-m]')) if (e.hasAttribute('aria-pressed')) e.setAttribute('aria-pressed', String(e.dataset.m === sel));
}

function el(tag, attrs = {}) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; }
const FULL = {x: 0, y: 0, w: 1, h: 1};
// 화면 비율 좌표 p를 보는 창(view) 안 %로. 확대 창에서는 창 밖 점을 그리지 않고, 전체 화면에서는 링이 잘리지 않게 안쪽으로 당긴다
function pos(p, view) {
  const x = (p[0] - view.x) / view.w * 100, y = (p[1] - view.y) / view.h * 100;
  if (view !== FULL) return x < 0 || x > 100 || y < 0 || y > 100 ? null : [x, y];
  return [Math.min(97, Math.max(3, x)), Math.min(95, Math.max(2, y))];
}
function put(layer, e, at) { e.style.left = at[0] + '%'; e.style.top = at[1] + '%'; layer.append(e); return e; }
function markButton(k, text, cls = '') {
  const e = document.createElement('button');
  e.type = 'button'; e.className = `vf-mark ${cls}`; e.dataset.m = k.m; e.dataset.n = text;
  e.setAttribute('aria-label', `${k.m === 'y' ? '노란' : '파란'} 링 ${k.n}`); e.setAttribute('aria-pressed', String(sel === k.m));
  e.addEventListener('click', () => pick(k.m));
  return e;
}
function overlay(layer, which, q, view) {
  layer.replaceChildren();
  for (const o of q.others) { const p = o[which === 'a' ? 3 : 4], at = p && pos(p, view); if (at) put(layer, Object.assign(document.createElement('span'), {className: `vf-ring team-${o[2]}`}), at); }
  const svg = el('svg', {viewBox: `${view.x} ${view.y} ${view.w} ${view.h}`, preserveAspectRatio: 'none'});
  layer.append(svg);
  for (const k of marks(q)) {
    const p = k[which === 'a' ? 'pa' : 'pb'], e5 = k[which === 'a' ? 'ea' : 'eb'], at = p && pos(p, view);
    if (e5) svg.append(el('polygon', {points: e5.map(v => v.join(',')).join(' '), stroke: `var(--vf-${k.m})`}));
    if (at) put(layer, markButton(k, k.n, k.ball ? 'ball' : ''), at);
    else if (view === FULL && which === 'a' && k.raw) {   // A 화면 밖인 점: 가장자리에 방향 화살표
      const [x, y] = k.raw, arrow = x < 0 ? '◀' : x > 1 ? '▶' : y > 1 ? '▼' : '▲';
      const e = put(layer, markButton(k, k.n, 'edge'), pos(k.raw, FULL)); e.textContent = `${arrow} ${k.n} A 화면 밖`; e.dataset.edge = '1'; e.dataset.side = x < 0.5 ? 'l' : 'r';   // 글자가 화면 밖으로 잘리지 않게 안쪽으로 편다
    }
  }
}
// 확대 창 중심: 선수 질문은 노란 링, 공 질문은 후보마다(가까우면 하나로)
function centers(q, which) {
  const ps = marks(q).filter(k => q.kind === 'b' || k.m === 'y').map(k => k[which === 'a' ? 'pa' : 'pb']).filter(Boolean);
  if (ps.length === 2 && Math.hypot(ps[0][0] - ps[1][0], ps[0][1] - ps[1][1]) <= ONE_ZOOM) return [[(ps[0][0] + ps[1][0]) / 2, (ps[0][1] + ps[1][1]) / 2]];
  return ps;
}
function buildZooms(q) {
  zooms = [];
  for (const [which, video] of [['a', A], ['b', B]]) {
    const box = $(`vf-zooms-${which}`), cs = centers(q, which);
    box.replaceChildren();
    if (!cs.length) { box.append(Object.assign(document.createElement('div'), {className: 'vf-none', textContent: `${which.toUpperCase()} 화면 밖`})); continue; }
    for (const [cx, cy] of cs) {
      const wrap = Object.assign(document.createElement('div'), {className: 'vf-vwrap vf-zoom'}), cv = Object.assign(document.createElement('canvas'), {width: 720, height: 405});
      const ov = Object.assign(document.createElement('div'), {className: 'vf-ov'});
      wrap.dataset.cx = cx; wrap.dataset.cy = cy; wrap.dataset.which = which;
      const cell = document.createElement('div');
      wrap.append(cv, ov); cell.append(wrap); box.append(cell);
      overlay(ov, which, q, {x: cx - ZF / 2, y: cy - ZF / 2, w: ZF, h: ZF});
      zooms.push({cv, video, cx, cy});
    }
  }
  paintZooms();
}
function paintZooms() {
  for (const {cv, video, cx, cy} of zooms) {
    const c = cv.getContext('2d'), w = video.videoWidth, h = video.videoHeight;
    c.fillStyle = '#000'; c.fillRect(0, 0, cv.width, cv.height);
    if (w && video.readyState >= 2) c.drawImage(video, (cx - ZF / 2) * w, (cy - ZF / 2) * h, ZF * w, ZF * h, 0, 0, cv.width, cv.height);
  }
}

// 경기장 좌표(X = 오른쪽 골라인에서 하프라인 쪽, Y = 카메라 쪽 +) → 그림 좌표(A 화면 방향)
const toSvg = (X, Y) => [doc.dims.length - X + M, Y + doc.dims.width / 2 + M];
function drawMap(q) {
  const s = $('vf-map'), d = doc.dims, L = d.length, W = d.width;
  s.setAttribute('viewBox', `0 0 ${L + 2 * M} ${W + 2 * M}`); s.replaceChildren();
  const rect = (x0, y0, x1, y1) => { const [a, b] = toSvg(x0, y0), [c, e] = toSvg(x1, y1); s.append(el('rect', {class: 'ln', x: Math.min(a, c), y: Math.min(b, e), width: Math.abs(c - a), height: Math.abs(e - b)})); };
  rect(0, -W / 2, L, W / 2);
  const [hx, hy] = toSvg(L / 2, 0);
  s.append(el('line', {class: 'ln', x1: hx, y1: M, x2: hx, y2: W + M}), el('circle', {class: 'ln', cx: hx, cy: hy, r: d.circle_r}));
  for (const g of [0, L]) {
    const dir = g === 0 ? 1 : -1;
    rect(g, -d.box_width / 2, g + dir * d.box_depth, d.box_width / 2); rect(g, -d.goal_area_width / 2, g + dir * d.goal_area_depth, d.goal_area_width / 2); rect(g, -d.goal_width / 2, g - dir * 1.5, d.goal_width / 2);
  }
  for (const [X, Y, t] of q.others) { const [cx, cy] = toSvg(X, Y); s.append(el('circle', {class: `pt team-${t}`, cx, cy, r: 1})); }
  for (const k of marks(q)) {
    const [cx, cy] = toSvg(k.X, k.Y);
    if (k.ball) s.append(el('circle', {class: 'r5', 'data-m': k.m, cx, cy, r: 5}));
    const c = el('circle', {class: 'mk', 'data-m': k.m, cx, cy, r: 1.6, role: 'button', tabindex: 0, 'aria-label': `${k.m === 'y' ? '노란' : '파란'} 점 ${k.n}`, 'aria-pressed': String(sel === k.m)});
    c.addEventListener('click', () => pick(k.m));
    const t = el('text', {'data-m': k.m, x: cx, y: cy - 2.4}); t.textContent = k.n;
    s.append(c, t);
  }
}

function seekBoth(t) {
  const rb = toVideo(vb, t);
  A.currentTime = t + HALF_FRAME;
  if (rb) B.currentTime = rb.s + HALF_FRAME;
}
function replay() {
  const t = cur().match_t;
  clearTimeout(replayTimer);
  seekBoth(Math.max(0, t - 2));
  Promise.all([A.play(), B.play()]).catch(() => {});
  replayTimer = setTimeout(() => { A.pause(); B.pause(); seekBoth(t); }, 4000);
}
function show(i) {
  idx = Math.max(0, Math.min(qs.length - 1, i)); state.idx = idx; sel = null;
  clearTimeout(replayTimer); A.pause(); B.pause();
  seekBoth(cur().match_t);
  save(); render();
}
function answer(v) {
  const now = Date.now();
  state.answers[cur().id] = v; state.t0 ??= now; state.t1 = now;
  save();
  // 다음 안 답한 질문으로(뒤에 없으면 앞에서 찾는다). 다 답했으면 결과를 연다
  const next = [...qs.keys()].map(k => (idx + 1 + k) % qs.length).find(k => !state.answers[qs[k].id]);
  if (next === undefined) { render(); $('vf-copy').focus(); } else show(next);
}

function render() {
  const q = cur(), a = state.answers[q.id], n = qs.length, done = nDone();
  $('vf-progress').textContent = done === n ? `${n}개 중 ${n}개 답함` : `${done} / ${n} · 남은 약 ${Math.ceil((n - done) * SEC_PER_Q / 60)}분`;
  const list = $('vf-list');
  if (list.children.length !== n) list.replaceChildren(...qs.map((x, i) => { const b = Object.assign(document.createElement('button'), {type: 'button', textContent: x.id, title: x.moment}); b.addEventListener('click', () => show(i)); return b; }));
  [...list.children].forEach((b, i) => { b.dataset.done = String(!!state.answers[qs[i].id]); b.setAttribute('aria-current', String(i === idx)); });
  $('vf-qtitle').textContent = `${q.id} · ${q.moment}`; $('vf-qtime').textContent = fmtSec(q.match_t, 2);
  const ball = q.kind === 'b';
  $('vf-why').textContent = !ball ? `B 영상에만 보인 사람${q.pa ? '' : '(A 화면 밖, B 확대 창으로 확인)'}` : q.cands.length === 1 ? '공 후보 하나' : '공 후보 둘';
  $('vf-ask').textContent = !ball ? '노란 링 사람은 누구인가?' : q.cands.length === 1 ? '공이 노란 링에서 5 m 안(점선 안)에 있는가?' : '공은 어느 쪽 5 m 안(점선 안)에 있는가?';
  $('vf-help').textContent = !ball ? '새 선수: 다른 링이 가리키지 않는 선수 · 같은 선수: 파란 링(가장 가까운 기존 점)과 같은 사람 · 선수 아님: 심판, 벤치, 관중, 빈 곳' : '공이 안 보이면 다시 보기로 움직임을 확인하세요. 그래도 모르면 모르겠음.';
  $('vf-legend-ball').hidden = !ball;
  $('vf-ans').replaceChildren(...answersOf(q).map(([v, text], k) => {
    const b = document.createElement('button'); b.type = 'button'; b.dataset.v = v; b.setAttribute('aria-pressed', String(a === v));
    b.append(Object.assign(document.createElement('kbd'), {textContent: String(k + 1)}), text);
    b.addEventListener('click', () => answer(v)); return b;
  }));
  $('vf-unknown').setAttribute('aria-pressed', String(a === 'unknown'));
  overlay($('vf-oa'), 'a', q, FULL); overlay($('vf-ob'), 'b', q, FULL);
  buildZooms(q); drawMap(q);
  $('vf-done').hidden = done !== n;
  $('vf-sum').textContent = `${n}개 중 ${done}개 답함`;
  $('vf-out').value = report();
}

function report() {
  const unknown = qs.filter(q => state.answers[q.id] === 'unknown').length, sec = state.t0 ? Math.round((state.t1 - state.t0) / 1000) : 0;
  const lines = [`#65 검증 확인 결과 (app/dev/verify65.html?match=${match}, 질문 ${doc.qid})`, ''];
  for (const q of qs) lines.push(`- ${q.id} ${q.moment} ${fmtSec(q.match_t, 2)}: ${TEXT[state.answers[q.id]] ?? '미입력'}`);
  lines.push('', `답 ${nDone()}/${qs.length} · 모르겠음 ${unknown} · 걸린 시간 ${fmtSec(sec, 0)}`,
    'truth65-json ' + JSON.stringify({match, qid: doc.qid, answers: state.answers, elapsed_s: sec}));
  return lines.join('\n');
}

function onKey(ev) {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || /^(TEXTAREA|INPUT|SELECT)$/.test(ev.target.tagName)) return;
  const k = ev.key, as = answersOf(cur());
  if (k >= '1' && k <= String(as.length)) answer(as[+k - 1][0]);
  else if (k === '0') answer('unknown');
  else if (k === 'r' || k === 'R') replay();
  else if (k === 'ArrowLeft') show(idx - 1);
  else if (k === 'ArrowRight') show(idx + 1);
  else return;
  ev.preventDefault();
}

async function getJSON(url) { const r = await fetch(url, {cache: 'no-store'}); if (!r.ok) throw Error(`${url} → ${r.status}`); return r.json(); }

async function init() {
  $('vf-match').textContent = match || '경기 없음'; $('vf-back').href = `/?dev=1${match ? '&match=' + encodeURIComponent(match) : ''}`;
  if (!/^[\w-]+$/.test(match)) { msg('주소에 ?match=<경기 id>가 필요합니다.', 'vf-warn'); return; }
  try {
    doc = await getJSON(`/app/dev/verify65-${match}.json`);
    const sd = await getJSON(doc.sync);
    va = sd.quarter.videos.find(v => v.id === 'A'); vb = sd.quarter.videos.find(v => v.id === 'B');
  } catch (e) { msg(`질문 자료를 열 수 없습니다(${e.message ?? e}). analysis/calib65/verify65.py로 먼저 만드세요.`, 'vf-warn'); return; }
  if (doc.app_match) $('vf-back').href = `/?dev=1&match=${encodeURIComponent(doc.app_match)}`;
  qs = doc.questions;
  if (!qs.length) { msg('두 방식의 결과가 다른 곳이 없습니다. 물을 것이 없습니다.'); return; }
  KEY = `lollolfc-verify65-${match}-${doc.qid}`;
  try { state = {...state, ...JSON.parse(localStorage.getItem(KEY))}; } catch { /* 저장된 답이 없으면 새로 시작 */ }
  $('vf-a-name').textContent = va.file; $('vf-b-name').textContent = vb.file;
  A.src = src(va.file); B.src = src(vb.file);
  A.addEventListener('error', () => msg(`A 영상을 열 수 없습니다(${A.error?.code}). HEVC(.MOV)를 재생하는 Chrome·Edge 최신판에서 열어 주세요.`, 'vf-warn'));
  B.addEventListener('error', () => msg(`B 영상을 열 수 없습니다(${B.error?.code}).`, 'vf-warn'));
  for (const v of [A, B]) {
    v.addEventListener('loadedmetadata', () => seekBoth(cur().match_t), {once: true});
    v.addEventListener('seeked', paintZooms); v.addEventListener('loadeddata', paintZooms);
  }
  // 링은 멈춘 순간의 위치라서 다시 보기로 영상이 움직이는 동안은 숨긴다. 확대 창은 재생 중에도 따라 그린다
  const loop = () => { if (!A.paused) { paintZooms(); requestAnimationFrame(loop); } };
  A.addEventListener('play', () => { document.body.classList.add('vf-playing'); loop(); });
  A.addEventListener('pause', () => document.body.classList.remove('vf-playing'));
  $('vf-unknown').addEventListener('click', () => answer('unknown'));
  $('vf-replay').addEventListener('click', replay);
  $('vf-prev').addEventListener('click', () => show(idx - 1)); $('vf-next').addEventListener('click', () => show(idx + 1));
  $('vf-copy').addEventListener('click', () => navigator.clipboard?.writeText($('vf-out').value).then(() => msg('복사했습니다.', 'vf-ok'), () => msg('복사하지 못했습니다. 글을 직접 선택해 복사하세요.', 'vf-warn')));
  document.addEventListener('keydown', onKey);
  idx = Math.min(state.idx ?? 0, qs.length - 1);
  render();
  window.__verify65 = {A, B, doc, state: () => state, show, answer, pick, report, zooms: () => zooms, key: KEY};   // 점검 스크립트용
}

init();
