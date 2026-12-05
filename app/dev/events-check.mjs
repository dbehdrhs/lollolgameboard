// #39 사용자 확인 페이지(docs/research/events-39.md 3절). 항목은 analysis/events.py check-items가 만든 /app/auto-v5/events-check-items.json.
// 판정은 이 브라우저에만 저장하고, 결과 문자열(E1:…)을 사용자가 GitHub 댓글로 옮긴다. 외부 요청 없음.
// #42: ?set=r42면 events-check-items-r42.json(analysis/events42.py), 결과 머리는 항목 파일의 prefix, 재생은 항목의 play 구간(보호 구간을 자름).
import {claimText, resultString, secText} from '../events_core.mjs';

const $ = id => document.getElementById(id), video = $('video');
const SET = new URLSearchParams(location.search).get('set') === 'r42' ? 'r42' : 'e1';
const KEY = `lollolfc-events-check-${SET}`, FILE = SET === 'r42' ? 'events-check-items-r42.json' : 'events-check-items.json';
let prefix = 'E1';
let items = [], marks = [], videos = [], stopAt = null, cur = -1;

const load = () => { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch { return null; } };
const save = () => { try { localStorage.setItem(KEY, JSON.stringify({n: items.length, marks})); } catch {} };

function render() {
  const n = marks.filter(Boolean).length;
  $('progress').textContent = `${n} / ${items.length}`;
  $('code').value = resultString(marks, prefix);
  for (const card of document.querySelectorAll('.card')) {
    const i = +card.dataset.k;
    card.classList.toggle('cur', i === cur);
    for (const b of card.querySelectorAll('[data-m]')) b.setAttribute('aria-pressed', String(marks[i] === b.dataset.m));
  }
}
function play(i) {
  const it = items[i], v = videos.find(x => x.quarter === it.quarter);
  if (!v) { $('err').textContent = `${it.quarter}Q 영상이 없습니다.`; return; }
  cur = i; render();
  const src = '/video/' + encodeURIComponent(v.name);
  const t0 = it.t == null ? 60 : it.play ? it.play[0] : Math.max(0, it.t - 3);
  stopAt = it.t == null ? null : it.play ? it.play[1] : it.t + 3;
  const go = () => { video.currentTime = t0; video.play().catch(() => {}); };
  if (!video.src.endsWith(encodeURIComponent(v.name))) { video.src = src; video.addEventListener('loadedmetadata', go, {once: true}); } else go();
  $('now').textContent = `${i + 1}번 · ${it.quarter}Q ${it.t == null ? '쿼터 전체' : secText(it.t)} · ${claimText(it)}`;
}
video.addEventListener('timeupdate', () => { if (stopAt != null && video.currentTime >= stopAt) { video.pause(); stopAt = null; } });

function build() {
  const list = $('list'); list.replaceChildren();
  items.forEach((it, i) => {
    const c = document.createElement('section'); c.className = 'card'; c.dataset.k = i;
    const h = document.createElement('h2'); h.textContent = `${i + 1}. ${it.quarter}Q ${it.t == null ? '(쿼터 전체)' : secText(it.t)}`;
    const p = document.createElement('p'); p.className = 'claim'; p.textContent = claimText(it);
    const btns = document.createElement('div'); btns.className = 'btns';
    const pl = document.createElement('button'); pl.type = 'button'; pl.textContent = it.t == null ? '쿼터 처음 재생' : '장면 재생'; pl.onclick = () => play(i);
    btns.append(pl);
    for (const [m, label] of [['o', '맞음'], ['x', '아님'], ['?', '모르겠음']]) {
      const b = document.createElement('button'); b.type = 'button'; b.dataset.m = m; b.textContent = label;
      b.onclick = () => { marks[i] = marks[i] === m ? '' : m; save(); render(); };
      btns.append(b);
    }
    c.append(h, p, btns); list.append(c);
  });
}
$('copy').onclick = async () => { try {
  await navigator.clipboard.writeText($('code').value);
  $('copied').textContent = '복사했습니다';
} catch {
  $('code').select();
  $('copied').textContent = '선택했습니다. Ctrl+C로 복사하세요';
} };

(async () => {
  try {
    videos = await (await fetch('/api/videos')).json();
    const doc = await (await fetch('/app/auto-v5/' + FILE, {cache: 'no-store'})).json();
    items = doc.items;
    if (doc.prefix) prefix = doc.prefix;
    if (doc.title) { document.title = doc.title; document.querySelector('h1').firstChild.textContent = doc.title + ' '; $('code-label').textContent = `결과 문자열 (GitHub 댓글에 붙여 넣기, ${prefix}:)`; }
    const saved = load();
    marks = saved && saved.n === items.length ? saved.marks : items.map(() => '');
    build(); render();
  } catch (e) { $('err').textContent = `항목을 불러오지 못했습니다. ${SET === 'r42' ? 'python3 -m analysis.events42 check-items' : 'python3 -m analysis.events check-items'}를 먼저 실행하세요. ` + e.message; }
})();
