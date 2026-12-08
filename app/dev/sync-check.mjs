// #23 두 시점 정렬 확인 화면. 자료: /app/auto/sync23-261206_01.json (python -m analysis.sync23 export)
import {toMatch, toVideo, coverage, fmtSec} from '/app/sync_core.mjs';

const DATA = '/app/auto/sync23-261206_01.json';
const KEY = 'lollolfc-sync23-check-v1';
// 재생 중: 이보다 벌어지면 A를 옮기고, 그 밑은 A 재생 속도로 따라잡는다(옮기면 HEVC 디코딩이 다시 늦어진다)
const HARD_S = 0.25, RATE_GAIN = 1, RATE_MAX = 0.1;
// 기준점 모드 시작 때 A를 자동 위치에서 미는 범위(초). 사람이 자동 결과를 보지 않고 맞추게 한다(리뷰 R1)
const REF_PUSH = [0.3, 1.0];
const $ = id => document.getElementById(id);
const A = $('sc-a'), B = $('sc-b');
let data, quarter, va, vb, manual = false, playUntil = null, refStart = null;
const state = (() => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } })();
state.scenes ??= {}; state.cuts ??= {}; state.added ??= []; state.refs ??= [];
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch { /* 저장 못 해도 결과 글은 남는다 */ } render(); };
const msg = (t, cls = '') => { $('sc-msg').textContent = t; $('sc-msg').className = cls; };
const src = f => '/' + f.split('\\').join('/').split('/').map(encodeURIComponent).join('/');
const segIndex = (v, seg) => v.segments.indexOf(seg) + 1;

function target() {   // B 시각 → A가 있어야 할 시각
  const m = toMatch(vb, B.currentTime);
  if (!m) return null;
  const r = toVideo(va, m.t);
  return {m, a: r ? r.s : null};
}

function follow(force = false) {
  if (manual && !force) return;
  const t = target();
  if (!t || t.a === null) { if (!A.paused) A.pause(); return; }
  if (force || Math.abs(A.currentTime - t.a) > HARD_S) { A.currentTime = t.a; A.playbackRate = 1; }
  if (!B.paused && A.paused) A.play().catch(() => {});
  if (B.paused && !A.paused) A.pause();
}

// 재생 중 매 화면마다: 남은 어긋남을 속도로 줄인다. 어긋남 50 ms → 5% 빠르게/느리게, 약 1초에 맞춰진다
function trim() {
  if (B.paused) { A.playbackRate = 1; return; }
  requestAnimationFrame(trim);
  if (manual || A.paused || A.seeking) return;
  const t = target();
  if (!t || t.a === null) return;
  const err = A.currentTime - t.a;
  A.playbackRate = 1 - Math.max(-RATE_MAX, Math.min(RATE_MAX, err * RATE_GAIN));
}

// 기준점 모드: A가 B를 따라가지 않고, 자동 위치에서 0.3–1초 밀린 채 시작한다. 기록 전에는 자동 offset을 보이지 않는다
function startRef() {
  B.pause(); A.pause(); playUntil = null;
  const t = target();
  if (!t || t.a === null) { msg('이 B 시각은 A가 덮지 않아 기준점을 찍을 수 없습니다.', 'sc-warn'); return; }
  const push = (REF_PUSH[0] + Math.random() * (REF_PUSH[1] - REF_PUSH[0])) * (Math.random() < 0.5 ? -1 : 1);
  manual = true;
  A.currentTime = Math.max(0, Math.min(A.duration || Infinity, t.a + push));
  refStart = {a: A.currentTime, b: B.currentTime};
  msg('기준점 모드: B를 1프레임씩 옮겨 짧은 사건에 멈추고, A를 옮겨 같은 순간으로 맞춘 뒤 기록하세요.', 'sc-unc');
  status();
}
const endRef = () => { refStart = null; };

function status() {
  $('sc-b-time').textContent = `B ${fmtSec(B.currentTime, 2)}`;
  $('sc-a-time').textContent = `A ${fmtSec(A.currentTime, 2)}`;
  const t = target();
  if (!t) { $('sc-match').textContent = '—'; $('sc-seg').textContent = '—'; $('sc-cov').textContent = '—'; return; }
  const {seg, t: mt} = t.m, k = segIndex(vb, seg);
  // 경기 시각 = A의 자동 목표 시각이라, 기준점 모드에서는 숨긴다(리뷰 R1 재검)
  $('sc-match').textContent = refStart ? '— (기준점 모드)' : fmtSec(mt, 2);
  $('sc-seg').innerHTML = '';
  const s = document.createElement('span');
  s.className = seg.status === 'auto' ? 'sc-ok' : 'sc-unc';
  const off = refStart ? '' : ` · offset ${seg.offset?.toFixed(3) ?? '—'}초`;   // 기준점 모드에서는 숨긴다
  s.textContent = `${k}/${vb.segments.length}${off} · ${seg.status === 'auto' ? '자동' : seg.status === 'manual' ? '사람 기준점' : '불확실'}`;
  $('sc-seg').append(s);
  const c = coverage(quarter, mt);
  $('sc-cov').textContent = `${c.n}/${c.N}` + (c.missing.length ? ` (${c.missing.map(x => `${x.id} ${x.why === 'gap' ? '덮지 않음' : '불확실'}`).join(', ')})` : '');
  $('sc-manual').hidden = !manual || refStart !== null;
  $('sc-refmode').hidden = refStart === null;
  $('sc-mark').disabled = refStart === null;
  if (playUntil !== null && B.currentTime >= playUntil) { B.pause(); playUntil = null; }
}

function step(video, fps, n) {
  video.pause(); if (video === B) { A.pause(); if (!refStart) manual = false; }
  video.currentTime = Math.max(0, video.currentTime + n / fps);
  if (video === A) manual = true;
}

async function show(t, len) {
  manual = false; endRef();
  B.pause(); A.pause();
  B.currentTime = t;
  await new Promise(r => B.addEventListener('seeked', r, {once: true}));
  follow(true);
  if (len) { playUntil = t + len; B.play().catch(() => {}); }
}

function radio(name, value, cur, onchange) {
  const fs = document.createElement('fieldset');
  for (const [v, label] of value) {
    const l = document.createElement('label'), i = document.createElement('input');
    i.type = 'radio'; i.name = name; i.value = v; i.checked = cur === v;
    i.addEventListener('change', () => onchange(v));
    l.append(i, ' ', label); fs.append(l);
  }
  return fs;
}

function row(tbody, cells) {
  const tr = document.createElement('tr');
  for (const c of cells) { const td = document.createElement('td'); td.append(c); tr.append(td); }
  tbody.append(tr);
}

function button(text, fn) { const b = document.createElement('button'); b.type = 'button'; b.textContent = text; b.addEventListener('click', fn); return b; }

function render() {
  const sc = $('sc-scenes'); sc.innerHTML = '';
  data.scenes.forEach((s, k) => row(sc, [button(`장면 ${k + 1} 보기`, () => show(s.edt_s, 4)), fmtSec(s.edt_s),
    radio(`scene${k}`, [['same', '같은 순간'], ['diff', '어긋남'], ['unsure', '모르겠음']], state.scenes[k], v => { state.scenes[k] = v; save(); })]));
  const ct = $('sc-cuts'); ct.innerHTML = '';
  const cuts = [...data.cuts.map(c => ({...c, key: c.t.toFixed(2)})), ...state.added.map(t => ({t, kind: 'added', key: 'add' + t.toFixed(2)}))].sort((x, y) => x.t - y.t);
  for (const c of cuts) row(ct, [button(fmtSec(c.t, 2), () => show(Math.max(0, c.t - 2), 4)),
    c.kind === 'video' ? '화면 차이' : c.kind === 'audio_step' ? '소리(화면 컷 없음)' : '사람 추가',
    c.kind === 'added' ? button('지우기', () => { state.added = state.added.filter(t => t !== c.t); save(); })
      : radio(`cut${c.key}`, [['yes', '컷 맞음'], ['no', '컷 아님']], state.cuts[c.key], v => { state.cuts[c.key] = v; save(); })]);
  const rt = $('sc-refs'); rt.innerHTML = '';
  for (const r of state.refs) row(rt, [fmtSec(r.edt_s, 2), fmtSec(r.ref_s, 2), r.offset.toFixed(3), movedText(r)]);
  $('sc-out').value = report();
}

const movedText = r => r.a_frames === undefined ? '—' : `A ${r.a_frames}프레임, B ${r.b_frames}프레임`;

function report() {
  const lines = ['#23 두 시점 정렬 사용자 확인 (app/dev/sync-check.html)', ''];
  data.scenes.forEach((s, k) => lines.push(`- 장면 ${k + 1} B ${fmtSec(s.edt_s)}: ${({same: '같은 순간', diff: '어긋남', unsure: '모르겠음'})[state.scenes[k]] ?? '미판정'}`));
  lines.push('', '컷:');
  for (const c of data.cuts) lines.push(`- B ${fmtSec(c.t, 2)}: ${({yes: '컷 맞음', no: '컷 아님'})[state.cuts[c.t.toFixed(2)]] ?? '미판정'}`);
  for (const t of state.added) lines.push(`- B ${fmtSec(t, 2)}: 놓친 컷(사람 추가)`);
  if (state.refs.length) {
    lines.push('', '기준점(사람 offset − 자동 offset, 시작 뒤 옮긴 프레임 수):');
    for (const r of state.refs) lines.push(`- 구간 ${r.seg ?? '—'} B ${fmtSec(r.edt_s, 2)} ↔ A ${fmtSec(r.ref_s, 2)}: ${r.auto === null ? '자동 없음' : `${((r.offset - r.auto) * 1000).toFixed(0)} ms`} (옮김 ${movedText(r)})`);
  }
  return lines.join('\n');
}

async function init() {
  try {
    const r = await fetch(DATA, {cache: 'no-store'});
    if (!r.ok) throw Error(`${DATA} 없음(python -m analysis.sync23 export)`);
    data = await r.json();
  } catch (e) { msg(String(e.message ?? e), 'sc-warn'); return; }
  quarter = data.quarter;
  va = quarter.videos.find(v => v.id === quarter.ref);
  vb = quarter.videos.find(v => v.id !== quarter.ref);
  $('sc-a-name').textContent = va.file; $('sc-b-name').textContent = vb.file;
  A.src = src(va.file); B.src = src(vb.file);
  A.addEventListener('error', () => msg(`A 영상을 열 수 없습니다(${A.error?.code}). 이 브라우저가 HEVC(.MOV)를 재생하지 못하면 Chrome·Edge 최신판에서 열어 주세요.`, 'sc-warn'));
  B.addEventListener('error', () => msg(`B 영상을 열 수 없습니다(${B.error?.code}).`, 'sc-warn'));
  // 재생 중에는 RESYNC_S까지 벌어져도 두지만(끊김 방지), 멈추거나 옮기면 판정 화면이므로 A를 정확히 다시 맞춘다
  for (const ev of ['seeked', 'play', 'pause']) B.addEventListener(ev, () => {
    if (refStart && ev === 'seeked') return;           // 기준점 모드의 B 프레임 이동: A는 그대로
    if (ev === 'play') endRef();
    if (ev !== 'pause') manual = false;
    follow(ev !== 'play');
    if (ev === 'play') requestAnimationFrame(trim);
  });
  B.addEventListener('timeupdate', () => { follow(); status(); });
  A.addEventListener('timeupdate', status); A.addEventListener('seeked', status);
  $('sc-play').addEventListener('click', () => { playUntil = null; B.paused ? B.play() : B.pause(); });
  for (const [id, n] of [['sc-b-prev', -1], ['sc-b-next', 1]]) $(id).addEventListener('click', () => step(B, vb.fps, n));
  for (const [id, n] of [['sc-a-prev10', -10], ['sc-a-prev', -1], ['sc-a-next', 1], ['sc-a-next10', 10]]) $(id).addEventListener('click', () => step(A, va.fps, n));
  $('sc-refstart').addEventListener('click', startRef);
  $('sc-mark').addEventListener('click', () => {
    if (!refStart) return;
    const m = toMatch(vb, B.currentTime);
    state.refs.push({edt_s: +B.currentTime.toFixed(4), ref_s: +A.currentTime.toFixed(4), offset: +(A.currentTime - B.currentTime).toFixed(4),
      seg: m ? segIndex(vb, m.seg) : null, auto: m && typeof m.seg.offset === 'number' ? m.seg.offset : null,
      a_frames: Math.round((A.currentTime - refStart.a) * va.fps), b_frames: Math.round((B.currentTime - refStart.b) * vb.fps)});
    endRef(); msg('기준점을 기록했습니다. 자동 offset과의 차이는 결과 글에 있습니다.', 'sc-ok');
    save();
  });
  $('sc-addcut').addEventListener('click', () => { state.added.push(+B.currentTime.toFixed(2)); save(); });
  $('sc-clear').addEventListener('click', () => { if (confirm('기준점을 모두 지울까요?')) { state.refs = []; save(); } });
  $('sc-copy').addEventListener('click', () => navigator.clipboard?.writeText($('sc-out').value).then(() => msg('복사했습니다.', 'sc-ok'), () => msg('복사하지 못했습니다. 글을 직접 선택해 복사하세요.', 'sc-warn')));
  render(); status();
  msg(`${data.source}`);
  window.__sync23 = {A, B, data, quarter, target, report, show, startRef, state: () => state, refStart: () => refStart};   // 점검 스크립트용
}

init();
