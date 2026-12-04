// #45 사용자 확인 페이지(docs/research/far-tile-detect-45.md 0.4-5): 먼 타일 검출로 새로 생긴 공 관측 무작위 40개(seed 4545).
// 항목은 python3 -m analysis.ball_far45 pick40 → /app/auto-v5/far-check-items.json(생성 자료). 판정은 이 브라우저에만 두고 결과 문자열(F1:…)을 사용자가 옮긴다. 외부 요청 없음.
const $ = id => document.getElementById(id), video = $('video'), zoom = $('zoom'), ctx = zoom.getContext('2d');
const KEY = 'lollolfc-far-check-f1', ZW = 160, ZH = 90;   // 영상 px 160×90 → 640×360(4배)
let items = [], marks = [], videos = [], cur = -1, stopAt = null;
const load = () => { try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch { return null; } };
const save = () => { try { localStorage.setItem(KEY, JSON.stringify({n: items.length, marks})); } catch {} };
const secText = t => `${t.toFixed(1)}초(${Math.floor(t / 60)}분 ${(t % 60).toFixed(1)}초)`;
export const resultString = ms => 'F1:' + ms.map(m => m || '_').join('');

function render() {
  $('progress').textContent = `${marks.filter(Boolean).length} / ${items.length}`;
  $('code').value = resultString(marks);
  for (const card of document.querySelectorAll('.card')) {
    const i = +card.dataset.k; card.classList.toggle('cur', i === cur);
    for (const b of card.querySelectorAll('[data-m]')) b.setAttribute('aria-pressed', String(marks[i] === b.dataset.m));
  }
}
function drawMark() {
  const it = items[cur]; if (!it) return;
  const r = video.getBoundingClientRect(), k = Math.min(r.width / 1280, r.height / 720), ox = (r.width - 1280 * k) / 2, oy = (r.height - 720 * k) / 2;
  const m = $('mark'), d = Math.max(14, it.size * k * 2.2);
  Object.assign(m.style, {left: `${ox + it.px[0] * k}px`, top: `${oy + it.px[1] * k}px`, width: `${d}px`, height: `${d}px`}); m.hidden = !video.paused;
  const sx = Math.max(0, Math.min(1280 - ZW, it.px[0] - ZW / 2)), sy = Math.max(0, Math.min(720 - ZH, it.px[1] - ZH / 2));
  try { ctx.imageSmoothingEnabled = false; ctx.drawImage(video, sx, sy, ZW, ZH, 0, 0, 640, 360); } catch {}
  ctx.strokeStyle = '#ffe14d'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc((it.px[0] - sx) * 4, (it.px[1] - sy) * 4, Math.max(14, it.size * 4 * 1.1), 0, Math.PI * 2); ctx.stroke();
}
function show(i, around = false) {
  const it = items[i], v = videos.find(x => x.quarter === it.q);
  if (!v) { $('err').textContent = `${it.q}Q 영상이 없습니다.`; return; }
  cur = i; render();
  const go = () => { video.pause(); if (around) { video.currentTime = Math.max(0, it.t - 2); stopAt = it.t + 2; video.play().catch(() => {}); } else { stopAt = null; video.currentTime = it.t; } };
  if (!video.src.endsWith(encodeURIComponent(v.name))) { video.src = '/video/' + encodeURIComponent(v.name); video.addEventListener('loadedmetadata', go, {once: true}); } else go();
  $('now').textContent = `${i + 1}번 · ${it.q}Q ${secText(it.t)} · 점수 ${it.score}`;
}
video.addEventListener('seeked', drawMark); video.addEventListener('pause', drawMark); video.addEventListener('play', () => { $('mark').hidden = true; });
video.addEventListener('timeupdate', () => { if (stopAt != null && video.currentTime >= stopAt) { video.pause(); stopAt = null; video.currentTime = items[cur].t; } });
addEventListener('resize', drawMark);

function build() {
  const list = $('list'); list.replaceChildren();
  items.forEach((it, i) => {
    const c = document.createElement('section'); c.className = 'card'; c.dataset.k = i;
    const h = document.createElement('h2'); h.textContent = `${i + 1}. ${it.q}Q ${secText(it.t)}`;
    const btns = document.createElement('div'); btns.className = 'btns';
    const b1 = document.createElement('button'); b1.type = 'button'; b1.textContent = '보기'; b1.onclick = () => show(i);
    const b2 = document.createElement('button'); b2.type = 'button'; b2.textContent = '앞뒤 2초'; b2.onclick = () => show(i, true);
    btns.append(b1, b2);
    for (const [m, label] of [['o', '공 맞음'], ['x', '아님'], ['?', '모르겠음']]) {
      const b = document.createElement('button'); b.type = 'button'; b.dataset.m = m; b.textContent = label;
      b.onclick = () => { marks[i] = marks[i] === m ? '' : m; save(); render(); };
      btns.append(b);
    }
    c.append(h, btns); list.append(c);
  });
}
$('copy').onclick = async () => { try { await navigator.clipboard.writeText($('code').value); $('copied').textContent = '복사했습니다'; } catch { $('code').select(); $('copied').textContent = '선택했습니다. Ctrl+C로 복사하세요'; } };

(async () => {
  try {
    videos = await (await fetch('/api/videos')).json();
    items = (await (await fetch('/app/auto-v5/far-check-items.json', {cache: 'no-store'})).json()).items;
    const saved = load(); marks = saved && saved.n === items.length ? saved.marks : items.map(() => '');
    build(); render();
  } catch (e) { $('err').textContent = '항목을 불러오지 못했습니다. python3 -m analysis.ball_far45 pick40을 먼저 실행하세요. ' + e.message; }
})();
