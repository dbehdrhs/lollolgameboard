// #64 통합 미니맵 판정용 사람 정답. 순간 목록·규칙은 결과 전에 고정(docs/truth64-rules.md).
// 1단계(선수 수·공 위치)는 미니맵 결과를 읽지 않는다(경기장 치수만 field 파일 dims_assumed).
// 2단계(가린 비교)는 단계를 바꿀 때만 A 단독(v5)·통합(v5i) 점을 받아 순간마다 섞은 '지도 1·2'로 보인다.
import {toVideo, fmtSec} from '/app/sync_core.mjs';
import {teamOf} from '/app/auto_overlay.mjs';

const MOMENTS = '/app/dev/truth64-moments.json';
const SYNC = '/app/auto/sync23-261206_01.json';
const DIMS = '/app/auto/261206_01/v5/field-q1-000000.json';
const KEY = 'lollolfc-truth64-v1';
// 2단계(가린 비교) 자료: A 단독 = v5, 통합 = v5i. 2단계를 열 때만 받는다(1단계는 결과를 읽지 않음)
const MAPS = {a: '/app/auto/261206_01/v5/', ab: '/app/auto/261206_01/v5i/'};
// 점 팀 색(앱 작전판과 같은 자동 색 분류: team1 = 분홍 = 롤롤FC). 사람이 점마다 어느 선수인지 영상과 맞춰 보게 한다
const TEAMS = '/app/auto/261206_01/teams-q1.json';
let teamsDoc;
const LABEL = {ok: '맞음', dup: '중복', merge: '합침', no: '선수 아님'};
const M = 3;   // 그림 여백(m)
// 25fps 격자 프레임 i는 (i+0.5)/25에 보이는 화면이다(검출 실행기와 같음)
const HALF_FRAME = 0.02;
const $ = id => document.getElementById(id);
const A = $('tr-a'), B = $('tr-b'), NS = 'http://www.w3.org/2000/svg';
let moments = [], va, vb, dims, idx = 0, replayTimer = null;
const state = (() => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } })();
state.answers ??= {}; state.idx ??= 0; state.p2 ??= {}; state.step ??= 1;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* 저장 못 해도 결과 글은 남는다 */ } render(); };
const msg = (t, cls = '') => { $('tr-msg').textContent = t; $('tr-msg').className = cls; };
const src = f => '/' + f.split('\\').join('/').split('/').map(encodeURIComponent).join('/');
const cur = () => moments[idx];
const ans = () => (state.answers[cur().id] ??= {});
const done = a => !!a && (a.n !== undefined || a.nUnsure) && !!a.ball;
// 순간마다 지도 1이 통합인지(1) A 단독인지(0): seed 64 + 순번으로 정한다(analysis/truth64/score.py가 같은 식으로 되푼다)
function order(i) { let t = (64 * 1000 + i + 0x6D2B79F5) >>> 0; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) % 2; }
const docs = new Map();   // 'a|000000' → 경기장 자료
async function framePoints(kind, frame) {
  const k = `${kind}|${String(Math.floor(frame / 1500) * 1500).padStart(6, '0')}`;
  if (!docs.has(k)) docs.set(k, getJSON(`${MAPS[kind]}field-q1-${k.split('|')[1]}.json`).catch(() => null));
  teamsDoc ??= getJSON(TEAMS).catch(() => null);
  const [d, td] = await Promise.all([docs.get(k), teamsDoc]), f = d?.frames.find(x => x.i === frame);
  const team = o => String(o.key).startsWith('B:') ? 'unknown' : teamOf({k: 'p', id: o.id}, {doc: {data_version: 'auto-board-v4'}, seg: {coord_seg: +String(o.key).split(':')[0]}, teamsDoc: td, frame})?.team ?? 'unknown';
  return f ? f.o.filter(o => o.k === 'p').sort((p, q) => String(p.key).localeCompare(String(q.key))).map(o => [o.X, o.Y, team(o)]) : null;
}
const p2 = () => (state.p2[cur().id] ??= {m1: {}, m2: {}});
// 두 지도 점이 같은 순간(B 불확실 → 통합 = A 단독)은 한 번만 판정해 양쪽에 같게 넣는다. 따로 판정하면 판정 흔들림이 방식 차이로 셈된다
const p2done = x => !!x && x.n1 != null && x.n2 != null && Object.keys(x.m1).length >= x.n1 && Object.keys(x.m2).length >= x.n2;
async function drawMaps() {
  const m = cur(), i = idx, o = order(i), kinds = o ? ['ab', 'a'] : ['a', 'ab'];
  const P = await Promise.all(kinds.map(k => framePoints(k, m.frame)));
  if (cur() !== m) return;
  const x = p2(), same = !!P[0] && JSON.stringify(P[0]) === JSON.stringify(P[1]);
  if (same) { x.same = 1; x.m2 = x.m1; } else delete x.same;
  $('tr-same').hidden = !same;
  for (const n of [1, 2]) {
    const s = $('tr-m' + n), pts = P[n - 1];
    drawLines(s); const lab = x['m' + n];
    (pts || []).forEach(([X, Y, t], k) => { const [x, y] = toSvg(X, Y); const c = el('circle', {class: `pt team-${t}`, cx: x, cy: y, r: 1.1, 'data-k': k}); if (lab[k]) c.dataset.l = lab[k]; s.append(c); });
    const cnt = Object.values(lab).reduce((a, l) => (a[l] = (a[l] ?? 0) + 1, a), {});
    $(`tr-m${n}-n`).textContent = pts ? `점 ${pts.length} · 판정 ${Object.keys(lab).length}${Object.keys(cnt).length ? ' (' + Object.entries(cnt).map(([l, c]) => `${LABEL[l]} ${c}`).join(', ') + ')' : ''}` : '자료 없음';
    p2()['n' + n] = pts ? pts.length : null;
  }
}
function clickMap(n, ev) {
  const k = ev.target?.dataset?.k; if (k === undefined) return;
  const l = document.querySelector('input[name=tr-l]:checked')?.value ?? 'ok', x = p2(), lab = x['m' + n];
  if (lab[k] === l) delete lab[k]; else lab[k] = l;
  if (x.same) x.m1 = x.m2 = lab;
  save();
}
function setStep(n) { state.step = n; save(); }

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
    ? `2단계 판정 끝난 순간 ${moments.filter(x => p2done(state.p2[x.id])).length}/${moments.length}`
    : `${moments.filter(x => done(state.answers[x.id])).length}/${moments.length} 완료`;
  const list = $('tr-list');
  if (list.children.length !== moments.length) {
    list.replaceChildren(...moments.map((x, i) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = x.id; b.addEventListener('click', () => show(i)); return b; }));
  }
  [...list.children].forEach((b, i) => { b.dataset.done = String(state.step === 2 ? p2done(state.p2[moments[i].id]) : done(state.answers[moments[i].id])); b.setAttribute('aria-current', String(i === idx)); });
  const n = $('tr-n');
  if (document.activeElement !== n) n.value = a.n ?? '';
  $('tr-n-unsure').checked = !!a.nUnsure;
  for (const r of document.querySelectorAll('input[name=tr-ball]')) r.checked = a.ball?.kind === r.value;
  $('tr-ball-text').textContent = ballText(a.ball);
  drawPitch();
  $('tr-p1').hidden = state.step === 2; $('tr-p2').hidden = state.step !== 2;
  $('tr-step1').setAttribute('aria-pressed', String(state.step !== 2)); $('tr-step2').setAttribute('aria-pressed', String(state.step === 2));
  if (state.step === 2) drawMaps();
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
  const p = {};
  moments.forEach((m, i) => { const x = state.p2[m.id]; if (x && (Object.keys(x.m1).length || Object.keys(x.m2).length)) p[m.id] = {o: order(i), n1: x.n1 ?? null, n2: x.n2 ?? null, m1: x.m1, m2: x.m2, ...(x.same ? {same: 1} : {})}; });
  if (Object.keys(p).length) {
    lines.push('', `2단계 점 판정: 순간 ${Object.keys(p).length}개`, 'truth64-p2-json ' + JSON.stringify(p));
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
  $('tr-prev').addEventListener('click', () => show(idx - 1));
  $('tr-next').addEventListener('click', () => show(idx + 1));
  $('tr-replay').addEventListener('click', replay);
  $('tr-n').addEventListener('input', e => { const v = e.target.value === '' ? undefined : Math.max(0, Math.min(30, Math.round(+e.target.value))); ans().n = v; if (v !== undefined) ans().nUnsure = false; save(); });
  $('tr-n-unsure').addEventListener('change', e => { ans().nUnsure = e.target.checked; if (e.target.checked) delete ans().n; save(); });
  for (const r of document.querySelectorAll('input[name=tr-ball]')) r.addEventListener('change', () => {
    if (r.value === 'pos') { msg('경기장 그림에서 공 위치를 누르세요.'); return; }
    ans().ball = {kind: r.value}; save();
  });
  $('tr-pitch').addEventListener('click', clickPitch);
  $('tr-m1').addEventListener('click', e => clickMap(1, e)); $('tr-m2').addEventListener('click', e => clickMap(2, e));
  $('tr-step1').addEventListener('click', () => setStep(1)); $('tr-step2').addEventListener('click', () => setStep(2));
  $('tr-copy').addEventListener('click', () => navigator.clipboard?.writeText($('tr-out').value).then(() => msg('복사했습니다.', 'tr-ok'), () => msg('복사하지 못했습니다. 글을 직접 선택해 복사하세요.', 'tr-warn')));
  idx = Math.min(state.idx, moments.length - 1);
  render();
  msg(`순간 ${moments.length}개. 영상이 멈춘 화면이 그 순간입니다. '앞뒤 2초 다시 보기'로 움직임을 볼 수 있습니다.`);
  window.__truth64 = {A, B, moments: () => moments, state: () => state, show, report, order, setStep, clickMapPoint: (n, k, l) => { p2()['m' + n][k] = l; save(); }, clickAt: (X, Y) => { ans().ball = {kind: 'pos', X, Y}; save(); }};   // 점검 스크립트용
}

init();
