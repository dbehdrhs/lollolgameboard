// #64 통합 미니맵 판정용 사람 정답(1단계: 선수 수·공 위치). 순간 목록은 결과 전에 고정(docs/truth64-rules.md).
// 미니맵 결과를 읽지 않는다. 경기장 치수만 A 보정 자료(field 파일 dims_assumed)에서 가져온다.
import {toVideo, fmtSec} from '/app/sync_core.mjs';

const MOMENTS = '/app/dev/truth64-moments.json';
const SYNC = '/app/auto/sync23-261206_01.json';
const DIMS = '/app/auto/261206_01/v5/field-q1-000000.json';
const KEY = 'lollolfc-truth64-v1';
const M = 3;   // 그림 여백(m)
// 25fps 격자 프레임 i는 (i+0.5)/25에 보이는 화면이다(검출 실행기와 같음)
const HALF_FRAME = 0.02;
const $ = id => document.getElementById(id);
const A = $('tr-a'), B = $('tr-b'), NS = 'http://www.w3.org/2000/svg';
let moments = [], va, vb, dims, idx = 0, replayTimer = null;
const state = (() => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } })();
state.answers ??= {}; state.idx ??= 0;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* 저장 못 해도 결과 글은 남는다 */ } render(); };
const msg = (t, cls = '') => { $('tr-msg').textContent = t; $('tr-msg').className = cls; };
const src = f => '/' + f.split('\\').join('/').split('/').map(encodeURIComponent).join('/');
const cur = () => moments[idx];
const ans = () => (state.answers[cur().id] ??= {});
const done = a => !!a && (a.n !== undefined || a.nUnsure) && !!a.ball;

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
  const s = $('tr-pitch'), L = dims.length, W = dims.width;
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
  const a = state.answers[cur().id];
  if (a?.ball?.kind === 'pos') { const [bx, by] = toSvg(a.ball.X, a.ball.Y); s.append(el('circle', {class: 'ball', cx: bx, cy: by, r: 0.9})); }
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
  $('tr-progress').textContent = `${moments.filter(x => done(state.answers[x.id])).length}/${moments.length} 완료`;
  const list = $('tr-list');
  if (list.children.length !== moments.length) {
    list.replaceChildren(...moments.map((x, i) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = x.id; b.addEventListener('click', () => show(i)); return b; }));
  }
  [...list.children].forEach((b, i) => { b.dataset.done = String(done(state.answers[moments[i].id])); b.setAttribute('aria-current', String(i === idx)); });
  const n = $('tr-n');
  if (document.activeElement !== n) n.value = a.n ?? '';
  $('tr-n-unsure').checked = !!a.nUnsure;
  for (const r of document.querySelectorAll('input[name=tr-ball]')) r.checked = a.ball?.kind === r.value;
  $('tr-ball-text').textContent = ballText(a.ball);
  drawPitch();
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
  $('tr-copy').addEventListener('click', () => navigator.clipboard?.writeText($('tr-out').value).then(() => msg('복사했습니다.', 'tr-ok'), () => msg('복사하지 못했습니다. 글을 직접 선택해 복사하세요.', 'tr-warn')));
  idx = Math.min(state.idx, moments.length - 1);
  render();
  msg(`순간 ${moments.length}개. 영상이 멈춘 화면이 그 순간입니다. '앞뒤 2초 다시 보기'로 움직임을 볼 수 있습니다.`);
  window.__truth64 = {A, B, moments: () => moments, state: () => state, show, report, clickAt: (X, Y) => { ans().ball = {kind: 'pos', X, Y}; save(); }};   // 점검 스크립트용
}

init();
