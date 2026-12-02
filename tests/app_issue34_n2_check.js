// #34 N2·N3(#32 검토 docs/design/review-32.md) 확인: 영상 위 선수 표시가 덮는 면적, 기본 컨트롤 띠(아래 44px), 실험 띠 줄 수, 속도 표 머리글 줄 수.
// 덮는 면적 = 영상 화면을 4px 격자로 나눠 링(.pl-ring)·이름표(.pl-cap) 상자에 드는 칸 비율(보이는 부분만, 층 잘림 반영).
// 2판 번호(≈)가 붙은 이름표 수도 센다. __CHECK_ARG__ = {q: 1, t: 179}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(400);
  const sel = $('quarter'), opt = [...sel.options].find(o => o.textContent.trim().startsWith(ARG.q + 'Q'));
  if (sel.value !== opt.value) { const s0 = v.currentSrc; sel.value = opt.value; sel.dispatchEvent(new Event('change')); await wait(() => v.currentSrc !== s0 && v.readyState >= 2, 'q'); await sleep(400); }
  v.pause(); $('time-input').value = ARG.t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - ARG.t) < .06, 'seek'); await sleep(300);
  $('player-overlay').click(); await wait(() => document.querySelectorAll('.pl-ring').length > 0, 'rings', 400); await sleep(600);
  const vr = v.getBoundingClientRect(), layer = document.querySelector('.pl-layer'), lr = layer.getBoundingClientRect();
  const clipBottom = lr.bottom - (parseFloat((getComputedStyle(layer).clipPath.match(/inset\(\S+ \S+ (\S+)/) || [])[1]) || 0);
  const rects = [...document.querySelectorAll('.pl-ring, .pl-cap')].map(e => e.getBoundingClientRect());
  let inside = 0, cov = 0;
  for (let y = vr.top + 2; y < vr.bottom; y += 4) for (let x = vr.left + 2; x < vr.right; x += 4) {
    inside++;
    if (y < clipBottom && rects.some(r => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom)) cov++;
  }
  out.cover = {pct: Math.round(cov / inside * 1000) / 10, rings: document.querySelectorAll('.pl-ring').length, caps: document.querySelectorAll('.pl-cap').length, video: [Math.round(vr.width), Math.round(vr.height)], clipBottomFromVideoBottom: Math.round(vr.bottom - clipBottom)};
  out.capTexts = [...document.querySelectorAll('.pl-cap')].map(e => e.textContent);
  out.numberCaps = out.capTexts.filter(t => /\d≈/.test(t)).length;
  // 컨트롤 띠: 아래 44px 안 점을 눌렀을 때 맨 위 요소가 선수 층(누를 자리·이름표)이 아닌지
  const bandHits = [];
  for (let y = vr.bottom - 40; y < vr.bottom - 2; y += 6) for (let x = vr.left + 4; x < vr.right; x += 12) {
    const e = document.elementFromPoint(x, y); if (e && e.closest('.pl-layer')) bandHits.push([Math.round(x), Math.round(y), e.className]);
  }
  out.band = {pointsOnOverlay: bandHits.length, sample: bandHits.slice(0, 3), capsInBand: [...document.querySelectorAll('.pl-cap')].filter(e => e.getBoundingClientRect().bottom > vr.bottom - 44).length};
  // N3: 실험 셋을 켜면 판 위 실험 띠 줄 수
  const exps = ['field-balltrack', 'field-speed', 'team-guess'].map($).filter(Boolean);
  for (const e of exps) if (!e.checked) e.click();
  await sleep(1200);
  const note = $('exp-note-board'), lh = parseFloat(getComputedStyle(note).lineHeight) || 18;
  out.expNote = {text: note.textContent, lines: Math.round((note.getBoundingClientRect().height - 8) / lh), title: note.title.split('\n').length};
  const th = [...document.querySelectorAll('#speed-panel .speed-table th')].map(e => ({t: e.textContent, lines: Math.round(e.getBoundingClientRect().height / (parseFloat(getComputedStyle(e).lineHeight) || 16))}));
  const sn = document.querySelector('#speed-panel .speed-note');
  out.speed = {maxHeaderLines: Math.max(0, ...th.map(x => x.lines)), headers: th.slice(0, 5).map(x => x.t), noteFolded: sn ? !sn.open : null, panelH: Math.round($('speed-panel').getBoundingClientRect().height)};
  for (const e of exps) if (e.checked) e.click();
  $('player-overlay').click(); await sleep(300);
  out.overflowX = document.documentElement.scrollWidth - innerWidth;
  return out;
})()
