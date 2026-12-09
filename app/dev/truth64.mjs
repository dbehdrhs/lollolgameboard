// #64 통합 미니맵 판정용 사람 정답. 순간 목록·규칙은 결과 전에 고정(docs/truth64-rules.md).
// 1단계(선수 수·공 위치)는 미니맵 결과를 읽지 않는다(경기장 치수만 field 파일 dims_assumed).
// 2단계(줄임)는 통합에만 있는 점(B만, 3순간 11개)만 판정한다. 두 지도의 차이가 이 점들뿐이라서다(docs/truth64-rules.md '2단계 줄임').
// 판정은 앱의 영상 위 선수 선택처럼 한다: 영상(A·B)의 번호 링을 눌러 고르고 판정 단추를 누른다(사용자 요청 #64 댓글 7546682085).
import {toVideo, fmtSec} from '/app/sync_core.mjs';

const MOMENTS = '/app/dev/truth64-moments.json';
const SYNC = '/app/auto/sync23-261206_01.json';
const DIMS = '/app/auto/261206_01/v5/field-q1-000000.json';
const KEY = 'lollolfc-truth64-v1';
// 2단계 자료(analysis/truth64/bonly.py): 순간별 B만 점과 나머지 점(팀 색). 2단계를 열 때만 받는다(1단계는 결과를 읽지 않음)
const BONLY = '/app/dev/truth64-bonly.json';
let bonly = null;
const LABEL = {new: '새 선수', dup: '이미 있는 점과 같은 선수', merge: '두 명 이상', no: '선수 아님'};
const M = 3;   // 그림 여백(m)
// 25fps 격자 프레임 i는 (i+0.5)/25에 보이는 화면이다(검출 실행기와 같음)
const HALF_FRAME = 0.02;
const $ = id => document.getElementById(id);
const A = $('tr-a'), B = $('tr-b'), NS = 'http://www.w3.org/2000/svg';
let moments = [], va, vb, dims, idx = 0, replayTimer = null;
const state = (() => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } })();
state.answers ??= {}; state.idx ??= 0; state.p2b ??= {}; state.step ??= 1;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* 저장 못 해도 결과 글은 남는다 */ } render(); };
const msg = (t, cls = '') => { $('tr-msg').textContent = t; $('tr-msg').className = cls; };
const src = f => '/' + f.split('\\').join('/').split('/').map(encodeURIComponent).join('/');
const cur = () => moments[idx];
const ans = () => (state.answers[cur().id] ??= {});
const done = a => !!a && (a.n !== undefined || a.nUnsure) && !!a.ball;
const bOf = id => bonly?.moments.find(x => x.id === id);
const p2b = () => (state.p2b[cur().id] ??= {});
const nB = () => bonly ? bonly.moments.reduce((a, x) => a + x.b.length, 0) : 0;
const nJudged = () => bonly ? bonly.moments.reduce((a, x) => a + x.b.filter(o => state.p2b[x.id]?.[o.key]).length, 0) : 0;
let selB = null;   // 고른 번호 점(key). 영상 위 링·지도 점·목록 어디서든 고른다(앱의 영상 위 선수 선택과 같은 흐름)
function pickB(key) { selB = selB === key ? null : key; render(); }
function labelB(v) { if (!selB) return; const lab = p2b(); if (lab[selB] === v) delete lab[selB]; else lab[selB] = v; const x = bOf(cur().id), next = x.b.find(o => !lab[o.key]); if (lab[selB] && next) selB = next.key; save(); }
// 영상 위 링: 발 위치(화면 비율)에 놓는다. 번호 점은 누를 수 있고, 나머지 점은 팀 색 작은 링(누를 수 없음)
function ring(layer, p, cls, text = '') {
  if (!p) return null;
  const e = document.createElement(text ? 'button' : 'span');
  // 가장자리 점은 링이 잘리지 않게 화면 안쪽으로 당긴다
  e.className = cls; e.style.left = Math.min(97, Math.max(3, p[0] * 100)) + '%'; e.style.top = Math.min(95, Math.max(2, p[1] * 100)) + '%';
  if (text) { e.type = 'button'; e.dataset.n = text; }
  layer.append(e); return e;
}
async function drawB() {
  if (!bonly) { bonly = await getJSON(BONLY).catch(e => (msg(String(e.message ?? e), 'tr-warn'), null)); if (!bonly) return; if (!bOf(cur().id)) return show(moments.findIndex(m => m.id === bonly.moments[0].id)); render(); return; }
  const x = bOf(cur().id), s = $('tr-bm'), lab = p2b(), oa = $('tr-oa'), ob = $('tr-ob');
  drawLines(s); oa.replaceChildren(); ob.replaceChildren();
  $('tr-bnone').hidden = !!x;
  const rows = $('tr-bpts'); rows.replaceChildren();
  if (!x) { $('tr-bbar').hidden = true; return; }
  if (selB && !x.b.some(o => o.key === selB)) selB = null;
  selB ??= (x.b.find(o => !lab[o.key]) ?? x.b[0]).key;
  const others = $('tr-others').checked;
  for (const [X, Y, t, pa, pb] of x.others) {
    const [cx, cy] = toSvg(X, Y); s.append(el('circle', {class: `pt team-${t}`, cx, cy, r: 1.0}));
    if (others) { ring(oa, pa, `tr-ring team-${t}`); ring(ob, pb, `tr-ring team-${t}`); }
  }
  x.b.forEach((o, k) => {
    const [cx, cy] = toSvg(o.X, o.Y), c = el('circle', {class: 'pt bpt', cx, cy, r: 1.5}), sel = o.key === selB;
    if (lab[o.key]) c.dataset.l = lab[o.key];
    if (sel) c.classList.add('sel');
    c.addEventListener('click', () => pickB(o.key));
    const tx = el('text', {class: 'bnum', x: cx, y: cy - 2}); tx.textContent = String(k + 1);
    s.append(c, tx);
    for (const [layer, p] of [[oa, o.pa], [ob, o.pb]]) {
      const r = ring(layer, p, `tr-ring bpt${sel ? ' sel' : ''}`, String(k + 1));
      if (!r) continue;
      if (lab[o.key]) r.dataset.l = lab[o.key];
      r.setAttribute('aria-label', `점 ${k + 1}${lab[o.key] ? ' ' + LABEL[lab[o.key]] : ''}`); r.setAttribute('aria-pressed', String(sel));
      r.addEventListener('click', () => pickB(o.key));
    }
    const row = Object.assign(document.createElement('button'), {type: 'button', className: `tr-brow${sel ? ' sel' : ''}`,
      textContent: `점 ${k + 1}: ${LABEL[lab[o.key]] ?? '미입력'}${o.pa ? '' : ' · A 화면 밖(B 영상에서 확인)'}${o.pb ? '' : ' · B 화면 밖'}`});
    if (lab[o.key]) row.dataset.l = lab[o.key];
    row.addEventListener('click', () => pickB(o.key));
    rows.append(row);
  });
  const k = x.b.findIndex(o => o.key === selB);
  $('tr-bbar').hidden = false;
  $('tr-bsel').textContent = k < 0 ? '영상의 노란 번호 링을 누르세요' : `점 ${k + 1} 판정`;
  for (const b of document.querySelectorAll('#tr-bbar button[data-v]')) { b.disabled = k < 0; b.setAttribute('aria-pressed', String(k >= 0 && lab[selB] === b.dataset.v)); }
}
function setStep(n) { state.step = n; if (n === 2 && bonly && !bOf(cur().id)) return show(moments.findIndex(m => m.id === bonly.moments[0].id)); save(); }

function seekBoth(t) {
  const rb = toVideo(vb, t);
  A.currentTime = t + HALF_FRAME;
  if (rb) B.currentTime = rb.s + HALF_FRAME;
}

function show(i) {
  idx = Math.max(0, Math.min(moments.length - 1, i));
  state.idx = idx;
  clearTimeout(replayTimer); A.pause(); B.pause();
  seekBoth(cur().match_t);
  save();
}

function replay() {
  const t = cur().match_t;
  clearTimeout(replayTimer);
  seekBoth(Math.max(0, t - 2));
  Promise.all([A.play(), B.play()]).catch(() => {});
  replayTimer = setTimeout(() => { A.pause(); B.pause(); seekBoth(t); }, 4000);
}

function el(tag, attrs) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; }

// 경기장 좌표(X = 오른쪽 골라인에서 하프라인 쪽, Y = 카메라 쪽 +) ↔ 그림 좌표(A 화면 방향)
const toSvg = (X, Y) => [dims.length - X + M, Y + dims.width / 2 + M];
const fromSvg = (x, y) => [dims.length - (x - M), y - M - dims.width / 2];

function drawPitch() {
  const s = $('tr-pitch');
  drawLines(s);
  const a = state.answers[cur().id];
  if (a?.ball?.kind === 'pos') { const [bx, by] = toSvg(a.ball.X, a.ball.Y); s.append(el('circle', {class: 'ball', cx: bx, cy: by, r: 0.9})); }
}

function drawLines(s) {
  const L = dims.length, W = dims.width;
  s.setAttribute('viewBox', `0 0 ${L + 2 * M} ${W + 2 * M}`);
  s.replaceChildren();
  const rect = (x0, y0, x1, y1) => { const [a, b] = toSvg(x0, y0), [c, d] = toSvg(x1, y1); s.append(el('rect', {class: 'ln', x: Math.min(a, c), y: Math.min(b, d), width: Math.abs(c - a), height: Math.abs(d - b)})); };
  rect(0, -W / 2, L, W / 2);
  const [hx] = toSvg(L / 2, 0);
  s.append(el('line', {class: 'ln', x1: hx, y1: M, x2: hx, y2: W + M}));
  const [cx, cy] = toSvg(L / 2, 0);
  s.append(el('circle', {class: 'ln', cx, cy, r: dims.circle_r}));
  for (const g of [0, L]) {
    const dir = g === 0 ? 1 : -1;
    rect(g, -dims.box_width / 2, g + dir * dims.box_depth, dims.box_width / 2);
    rect(g, -dims.goal_area_width / 2, g + dir * dims.goal_area_depth, dims.goal_area_width / 2);
    rect(g, -dims.goal_width / 2, g - dir * 1.5, dims.goal_width / 2);
  }
}

function clickPitch(ev) {
  const s = $('tr-pitch'), p = s.createSVGPoint();
  p.x = ev.clientX; p.y = ev.clientY;
  const q = p.matrixTransform(s.getScreenCTM().inverse());
  const [X, Y] = fromSvg(q.x, q.y);
  ans().ball = {kind: 'pos', X: +X.toFixed(1), Y: +Y.toFixed(1)};
  save();
}

function ballText(b) {
  if (!b) return '미입력';
  if (b.kind === 'hidden') return '안 보임';
  if (b.kind === 'out') return '경기장 밖';
  return `X ${b.X} m, Y ${b.Y} m`;
}

function render() {
  if (!moments.length) return;
  const m = cur(), a = state.answers[m.id] ?? {};
  $('tr-title').textContent = `${m.id} (B 구간 ${m.b_seg})`;
  $('tr-time').textContent = fmtSec(m.match_t, 2);
  $('tr-progress').textContent = state.step === 2
    ? (bonly ? `2단계 판정 ${nJudged()}/${nB()}점` : '')
    : `${moments.filter(x => done(state.answers[x.id])).length}/${moments.length} 완료`;
  const list = $('tr-list');
  if (list.children.length !== moments.length) {
    list.replaceChildren(...moments.map((x, i) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = x.id; b.addEventListener('click', () => show(i)); return b; }));
  }
  [...list.children].forEach((b, i) => {
    const x = state.step === 2 ? bOf(moments[i].id) : null;
    b.hidden = state.step === 2 && !x;
    b.dataset.done = String(x ? x.b.every(o => state.p2b[x.id]?.[o.key]) : done(state.answers[moments[i].id]));
    b.setAttribute('aria-current', String(i === idx));
  });
  const n = $('tr-n');
  if (document.activeElement !== n) n.value = a.n ?? '';
  $('tr-n-unsure').checked = !!a.nUnsure;
  for (const r of document.querySelectorAll('input[name=tr-ball]')) r.checked = a.ball?.kind === r.value;
  $('tr-ball-text').textContent = ballText(a.ball);
  drawPitch();
  $('tr-p1').hidden = state.step === 2; $('tr-p2').hidden = state.step !== 2;
  $('tr-step1').setAttribute('aria-pressed', String(state.step !== 2)); $('tr-step2').setAttribute('aria-pressed', String(state.step === 2));
  if (state.step === 2) drawB(); else { $('tr-oa').replaceChildren(); $('tr-ob').replaceChildren(); $('tr-bbar').hidden = true; }
  $('tr-out').value = report();
}

function report() {
  const lines = ['#64 미니맵 정답 1단계(선수 수·공 위치) 사용자 확인 (app/dev/truth64.html)', ''];
  const out = {};
  for (const m of moments) {
    const a = state.answers[m.id] ?? {};
    lines.push(`- ${m.id} ${fmtSec(m.match_t, 2)}: 선수 ${a.nUnsure ? '모르겠음' : a.n ?? '미입력'} · 공 ${ballText(a.ball)}`);
    out[m.id] = {n: a.nUnsure ? null : a.n ?? null, ball: a.ball ?? null};
  }
  lines.push('', 'truth64-json ' + JSON.stringify(out));
  const p = Object.fromEntries(Object.entries(state.p2b).filter(([, v]) => Object.keys(v).length));
  if (Object.keys(p).length) {
    lines.push('', `2단계(통합에만 있는 점) 판정: ${Object.values(p).reduce((a, v) => a + Object.keys(v).length, 0)}점`);
    for (const [id, v] of Object.entries(p)) lines.push(`- ${id}: ` + (bOf(id)?.b ?? []).map((o, k) => `점 ${k + 1} ${LABEL[v[o.key]] ?? '미입력'}`).join(' · '));
    lines.push('truth64-p2b-json ' + JSON.stringify(p));
  }
  return lines.join('\n');
}

async function getJSON(url) { const r = await fetch(url, {cache: 'no-store'}); if (!r.ok) throw Error(`${url} → ${r.status}`); return r.json(); }

async function init() {
  try {
    const [md, sd, fd] = await Promise.all([getJSON(MOMENTS), getJSON(SYNC), getJSON(DIMS)]);
    moments = md.moments; dims = fd.dims_assumed;
    va = sd.quarter.videos.find(v => v.id === 'A'); vb = sd.quarter.videos.find(v => v.id === 'B');
  } catch (e) { msg(String(e.message ?? e), 'tr-warn'); return; }
  $('tr-a-name').textContent = va.file; $('tr-b-name').textContent = vb.file;
  A.src = src(va.file); B.src = src(vb.file);
  A.addEventListener('error', () => msg(`A 영상을 열 수 없습니다(${A.error?.code}). HEVC(.MOV)를 재생하는 Chrome·Edge 최신판에서 열어 주세요.`, 'tr-warn'));
  B.addEventListener('error', () => msg(`B 영상을 열 수 없습니다(${B.error?.code}).`, 'tr-warn'));
  A.addEventListener('loadedmetadata', () => seekBoth(cur().match_t), {once: true});
  B.addEventListener('loadedmetadata', () => seekBoth(cur().match_t), {once: true});
  // 2단계에서는 판정할 점이 있는 순간 사이만 오간다
  const step = d => { if (state.step !== 2 || !bonly) return show(idx + d); let i = idx + d; while (i >= 0 && i < moments.length && !bOf(moments[i].id)) i += d; if (i >= 0 && i < moments.length) show(i); };
  $('tr-prev').addEventListener('click', () => step(-1));
  $('tr-next').addEventListener('click', () => step(1));
  $('tr-replay').addEventListener('click', replay);
  // 링은 멈춘 순간의 위치라서 다시 보기로 영상이 움직이는 동안은 숨긴다
  A.addEventListener('play', () => document.body.classList.add('tr-playing')); A.addEventListener('pause', () => document.body.classList.remove('tr-playing'));
  $('tr-n').addEventListener('input', e => { const v = e.target.value === '' ? undefined : Math.max(0, Math.min(30, Math.round(+e.target.value))); ans().n = v; if (v !== undefined) ans().nUnsure = false; save(); });
  $('tr-n-unsure').addEventListener('change', e => { ans().nUnsure = e.target.checked; if (e.target.checked) delete ans().n; save(); });
  for (const r of document.querySelectorAll('input[name=tr-ball]')) r.addEventListener('change', () => {
    if (r.value === 'pos') { msg('경기장 그림에서 공 위치를 누르세요.'); return; }
    ans().ball = {kind: r.value}; save();
  });
  $('tr-pitch').addEventListener('click', clickPitch);
  for (const b of document.querySelectorAll('#tr-bbar button[data-v]')) b.addEventListener('click', () => labelB(b.dataset.v));
  $('tr-others').addEventListener('change', () => render());
  $('tr-step1').addEventListener('click', () => setStep(1)); $('tr-step2').addEventListener('click', () => setStep(2));
  $('tr-copy').addEventListener('click', () => navigator.clipboard?.writeText($('tr-out').value).then(() => msg('복사했습니다.', 'tr-ok'), () => msg('복사하지 못했습니다. 글을 직접 선택해 복사하세요.', 'tr-warn')));
  idx = Math.min(state.idx, moments.length - 1);
  render();
  msg(`순간 ${moments.length}개. 영상이 멈춘 화면이 그 순간입니다. '앞뒤 2초 다시 보기'로 움직임을 볼 수 있습니다.`);
  window.__truth64 = {A, B, moments: () => moments, state: () => state, show, report, setStep, bonly: () => bonly, pickB, labelB, clickAt: (X, Y) => { ans().ball = {kind: 'pos', X, Y}; save(); }};   // 점검 스크립트용
}

init();
