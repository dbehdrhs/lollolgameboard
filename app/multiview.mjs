// #23 메인 화면 시점 전환·동기 재생(개발 설정, release.json multi-view). 자료는 sync_core.mjs의 쿼터 구조.
// 메인 video는 늘 기준 시점이다(경기 시간 = 기준 영상 시각). 그래서 수동 기록·타임라인·저장 시각의 뜻이 바뀌지 않는다.
// '크게 볼 시점'을 고르면 작은 화면과 자리만 바꾼다. 작은 화면 영상은 경기 시각에 맞춰 따라간다(app/dev/sync-check와 같은 방식).
import {toVideo, coverage, fmtSec} from './sync_core.mjs';

// 이보다 벌어지면 옮기고, 그 밑은 재생 속도로 따라잡는다(옮기면 HEVC 디코딩이 다시 늦어진다). sync-check와 같은 값
const HARD_S = 0.25, RATE_GAIN = 1, RATE_MAX = 0.1;
const STATUS = {ref: '기준', auto: '자동', manual: '사람 기준점', uncertain: '불확실'};

export function createMultiView({wrap, video, quarter, panel, src}) {
  const ref = quarter.videos.find(v => v.id === quarter.ref);
  const others = quarter.videos.filter(v => v !== ref);
  const side = document.createElement('video');
  side.className = 'mv-side'; side.muted = true; side.playsInline = true; side.preload = 'auto';
  const gap = document.createElement('div');
  gap.className = 'mv-gap'; gap.hidden = true;
  wrap.append(side, gap);
  let small = others[0] ?? null, big = ref.id;
  const ac = new AbortController(), on = {signal: ac.signal};   // 쿼터를 바꾸면 destroy로 메인 video 듣기를 모두 뗀다

  panel.replaceChildren();
  const pick = document.createElement('div');
  pick.className = 'mv-pick'; pick.setAttribute('role', 'group'); pick.setAttribute('aria-label', '크게 볼 시점');
  const label = document.createElement('span'); label.textContent = '크게 볼 시점';
  pick.append(label);
  const buttons = quarter.videos.map(v => {
    const b = document.createElement('button');
    b.type = 'button'; b.dataset.view = v.id;
    b.textContent = v === ref ? `${v.id}(기준)` : v.id;
    b.title = v.file;
    b.addEventListener('click', () => setBig(v.id));
    pick.append(b);
    return b;
  });
  let smallSel = null;
  if (others.length > 1) {   // 시점 3개 이상: 기준을 크게 볼 때 작은 화면에 둘 시점
    smallSel = document.createElement('select');
    smallSel.setAttribute('aria-label', '작은 화면 시점');
    for (const v of others) smallSel.append(new Option(`작은 화면 ${v.id}`, v.id));
    smallSel.addEventListener('change', () => setSmall(others.find(v => v.id === smallSel.value)));
    pick.append(smallSel);
  }
  const cov = document.createElement('p'), segs = document.createElement('p'), srcLine = document.createElement('p');
  cov.className = 'mv-cov'; segs.className = 'mv-seg'; srcLine.className = 'mv-src';
  panel.append(pick, cov, segs, srcLine);
  panel.hidden = !small;

  const want = () => small ? toVideo(small, video.currentTime || 0) : null;

  function follow(force = false) {
    if (!small) return;
    const r = want();
    gap.hidden = !!r;
    if (!r) { if (!side.paused) side.pause(); return; }
    if (side.readyState < 1) return;
    if (force || Math.abs(side.currentTime - r.s) > HARD_S) { side.currentTime = r.s; side.playbackRate = video.playbackRate; }
    if (!video.paused && side.paused) side.play().catch(() => {});
    if (video.paused && !side.paused) side.pause();
  }

  // 재생 중 매 화면마다 남은 어긋남을 속도로 줄인다. 어긋남 50 ms → 5% 빠르게/느리게
  function trim() {
    if (ac.signal.aborted) return;
    if (video.paused) { side.playbackRate = video.playbackRate; return; }
    requestAnimationFrame(trim);
    if (side.paused || side.seeking) return;
    const r = want();
    if (!r) return;
    const err = side.currentTime - r.s;
    side.playbackRate = video.playbackRate * (1 - Math.max(-RATE_MAX, Math.min(RATE_MAX, err * RATE_GAIN)));
  }

  function setSmall(v) {
    if (!v || v === small && side.src) return;
    small = v;
    gap.textContent = `${v.id}: 이 경기 시각을 덮지 않음`;
    side.setAttribute('aria-label', `${v.id} 시점 영상(경기 시각에 맞춰 따라감)`);
    side.src = src(v.file);
    side.addEventListener('loadedmetadata', () => follow(true), {once: true});
    if (smallSel) smallSel.value = v.id;
    render();
  }

  function setBig(id) {
    big = id;
    if (id !== ref.id) setSmall(others.find(v => v.id === id));
    wrap.classList.toggle('mv-swap', id !== ref.id);
    render();
  }

  function render() {
    const t = video.currentTime || 0;
    for (const b of buttons) b.setAttribute('aria-pressed', String(b.dataset.view === big));
    const c = coverage(quarter, t);
    cov.textContent = `시점 ${c.n}/${c.N}` + (c.missing.length ? ` · ${c.missing.map(x => `${x.id} ${x.why === 'gap' ? '덮지 않음' : '불확실'}`).join(', ')}` : '');
    segs.textContent = others.map(v => {
      const r = toVideo(v, t);
      if (!r) return `${v.id} 덮지 않음`;
      const k = v.segments.indexOf(r.seg) + 1;
      return `${v.id} 구간 ${k}/${v.segments.length} · ${STATUS[r.seg.status] ?? r.seg.status} · offset ${r.seg.offset.toFixed(2)}초`;
    }).join(' / ');
    srcLine.textContent = '근거: ' + [`${ref.id} 영상 ${fmtSec(t, 2)}`, ...others.map(v => { const r = toVideo(v, t); return r ? `${v.id} 영상 ${fmtSec(r.s, 2)}` : null; }).filter(Boolean)].join(' · ');
  }

  side.addEventListener('click', () => { if (big === ref.id && small) setBig(small.id); });
  for (const ev of ['seeked', 'play', 'pause']) video.addEventListener(ev, () => {
    follow(ev !== 'play');
    if (ev === 'play') requestAnimationFrame(trim);
    render();
  }, on);
  video.addEventListener('timeupdate', () => { follow(); render(); }, on);
  video.addEventListener('ratechange', () => { if (video.paused) side.playbackRate = video.playbackRate; }, on);
  setSmall(small);
  render();
  // 점검 스크립트용
  function destroy() {
    ac.abort();
    side.pause(); side.removeAttribute('src'); side.load();
    side.remove(); gap.remove();
    wrap.classList.remove('mv-swap');
    panel.replaceChildren(); panel.hidden = true;
  }
  return {side, setBig, render, destroy, state: () => ({big, small: small?.id ?? null, t: video.currentTime, sideTime: side.currentTime, want: want()?.s ?? null,
    swapped: wrap.classList.contains('mv-swap'), cov: cov.textContent, seg: segs.textContent, src: srcLine.textContent, gap: !gap.hidden})};
}
