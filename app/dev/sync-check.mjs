// #23 두 시점 정렬 확인 화면. 자료: /app/auto/sync23-261206_01.json (python -m analysis.sync23 export)
import {toMatch, toVideo, coverage, fmtSec} from '/app/sync_core.mjs';

const DATA = '/app/auto/sync23-261206_01.json';
const KEY = 'lollolfc-sync23-check-v1';
const RESYNC_S = 0.1;      // A가 목표 시각과 이보다 벌어지면 다시 맞춘다
const $ = id => document.getElementById(id);
const A = $('sc-a'), B = $('sc-b');
let data, quarter, va, vb, manual = false, playUntil = null;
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
  if (force || Math.abs(A.currentTime - t.a) > RESYNC_S) A.currentTime = t.a;
  if (!B.paused && A.paused) A.play().catch(() => {});
  if (B.paused && !A.paused) A.pause();
}

function status() {
  $('sc-b-time').textContent = `B ${fmtSec(B.currentTime, 2)}`;
  $('sc-a-time').textContent = `A ${fmtSec(A.currentTime, 2)}`;
  const t = target();
  if (!t) { $('sc-match').textContent = '—'; $('sc-seg').textContent = '—'; $('sc-cov').textContent = '—'; return; }
  const {seg, t: mt} = t.m, k = segIndex(vb, seg);
  $('sc-match').textContent = fmtSec(mt, 2);
  $('sc-seg').innerHTML = '';
  const s = document.createElement('span');
  s.className = seg.status === 'auto' ? 'sc-ok' : 'sc-unc';
  s.textContent = `${k}/${vb.segments.length} · offset ${seg.offset?.toFixed(3) ?? '—'}초 · ${seg.status === 'auto' ? '자동' : seg.status === 'manual' ? '사람 기준점' : '불확실'}`;
  $('sc-seg').append(s);
  const c = coverage(quarter, mt);
  $('sc-cov').textContent = `${c.n}/${c.N}` + (c.missing.length ? ` (${c.missing.map(x => `${x.id} ${x.why === 'gap' ? '덮지 않음' : '불확실'}`).join(', ')})` : '');
  $('sc-manual').hidden = !manual;
  if (playUntil !== null && B.currentTime >= playUntil) { B.pause(); playUntil = null; }
}

function step(video, fps, dir) {
  video.pause(); if (video === B) { A.pause(); manual = false; }
  video.currentTime = Math.max(0, video.currentTime + dir / fps);
  if (video === A) manual = true;
}

async function show(t, len) {
  manual = false;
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
  for (const r of state.refs) row(rt, [fmtSec(r.edt_s, 2), fmtSec(r.ref_s, 2), r.offset.toFixed(3), r.auto?.toFixed(3) ?? '—', r.auto === null ? '—' : `${((r.offset - r.auto) * 1000).toFixed(0)} ms`]);
  $('sc-out').value = report();
}

function report() {
  const lines = ['#23 두 시점 정렬 사용자 확인 (app/dev/sync-check.html)', ''];
  data.scenes.forEach((s, k) => lines.push(`- 장면 ${k + 1} B ${fmtSec(s.edt_s)}: ${({same: '같은 순간', diff: '어긋남', unsure: '모르겠음'})[state.scenes[k]] ?? '미판정'}`));
  lines.push('', '컷:');
  for (const c of data.cuts) lines.push(`- B ${fmtSec(c.t, 2)}: ${({yes: '컷 맞음', no: '컷 아님'})[state.cuts[c.t.toFixed(2)]] ?? '미판정'}`);
  for (const t of state.added) lines.push(`- B ${fmtSec(t, 2)}: 놓친 컷(사람 추가)`);
  if (state.refs.length) {
    lines.push('', '기준점(사람 offset − 자동 offset):');
    for (const r of state.refs) lines.push(`- B ${fmtSec(r.edt_s, 2)} ↔ A ${fmtSec(r.ref_s, 2)}: ${r.auto === null ? '자동 없음' : `${((r.offset - r.auto) * 1000).toFixed(0)} ms`}`);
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
  for (const ev of ['seeked', 'play', 'pause']) B.addEventListener(ev, () => { if (ev !== 'pause') manual = false; follow(ev !== 'play'); });
  B.addEventListener('timeupdate', () => { follow(); status(); });
  A.addEventListener('timeupdate', status); A.addEventListener('seeked', status);
  $('sc-play').addEventListener('click', () => { playUntil = null; B.paused ? B.play() : B.pause(); });
  $('sc-b-prev').addEventListener('click', () => step(B, vb.fps, -1)); $('sc-b-next').addEventListener('click', () => step(B, vb.fps, 1));
  $('sc-a-prev').addEventListener('click', () => step(A, va.fps, -1)); $('sc-a-next').addEventListener('click', () => step(A, va.fps, 1));
  $('sc-mark').addEventListener('click', () => {
    const m = toMatch(vb, B.currentTime);
    state.refs.push({edt_s: +B.currentTime.toFixed(4), ref_s: +A.currentTime.toFixed(4), offset: +(A.currentTime - B.currentTime).toFixed(4),
      seg: m ? segIndex(vb, m.seg) : null, auto: m && typeof m.seg.offset === 'number' ? m.seg.offset : null});
    save();
  });
  $('sc-addcut').addEventListener('click', () => { state.added.push(+B.currentTime.toFixed(2)); save(); });
  $('sc-clear').addEventListener('click', () => { if (confirm('기준점을 모두 지울까요?')) { state.refs = []; save(); } });
  $('sc-copy').addEventListener('click', () => navigator.clipboard?.writeText($('sc-out').value).then(() => msg('복사했습니다.', 'sc-ok'), () => msg('복사하지 못했습니다. 글을 직접 선택해 복사하세요.', 'sc-warn')));
  render(); status();
  msg(`${data.source}`);
  window.__sync23 = {A, B, data, quarter, target, report};   // 점검 스크립트용
}

init();
