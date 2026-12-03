// #40 YouTube 링크 바로 재생 점검(실제 YouTube 재생기, 외부 연결 필요). 기본은 외부 요청 0, 링크 재생 후 재생·탐색·배속·A–B·단축키·작전판 동기화·되돌리기.
// __CHECK_ARG__ = {id: 'laD1_TPChw8', t: 120}
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(50); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches};
  const hosts = () => [...new Set(performance.getEntriesByType('resource').map(e => new URL(e.name).host).filter(h => h !== location.host))].sort();
  const yt = window.__yt, raw = () => yt.rawTime(), off = () => yt.offset();
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  out.default = {external: hosts(), holderHidden: yt.holder.hidden, controls: v.hasAttribute('controls'), fileTabStops: [...document.querySelectorAll('.file-menu-body button,.file-menu-body input,.file-menu-body select')].filter(vis).length};
  ok(!out.default.external.length, '1 기본 외부 요청 0');
  ok(out.default.holderHidden && out.default.controls, '1 기본은 로컬 파일 재생');
  // 2. 파일 메뉴에서 링크 재생(1Q 자동 대응)
  const menu = $('yt-link').closest('details'); menu.open = true; await sleep(100);
  out.formVisible = vis($('yt-link')) && vis($('yt-play'));
  $('yt-link').value = `https://youtu.be/${ARG.id}?t=30`; $('yt-quarter').value = 'auto'; $('yt-play').click();
  const t0 = performance.now();
  await wait(() => yt.active() && v.readyState === 4 && v.duration > 1000 && !v.seeking, 'yt ready', 600);
  await wait(() => Math.abs(v.currentTime - 30) < 0.5, 'start 30', 200).catch(() => {});
  out.load = {ms: Math.round(performance.now() - t0), duration: +v.duration.toFixed(2), t: +v.currentTime.toFixed(2), quarter: $('quarter').value, name: $('video-name').textContent, status: $('yt-status').textContent,
    iframe: yt.holder.querySelector('iframe')?.src.split('?')[0], controls: v.hasAttribute('controls'), offset: off()};
  ok(out.load.quarter === '1' && /1Q 분석 자료/.test(out.load.name), '2 1Q 분석 자료와 맞춤');
  ok(Math.abs(out.load.t - 30) < 0.5, `2 링크 시작 시각 t=30 (${out.load.t})`);
  ok(/youtube-nocookie\.com\/embed\//.test(out.load.iframe || ''), '2 youtube-nocookie 재생기');
  ok(!out.load.controls, '2 기본 컨트롤 숨김');
  // 2b. reviewer: 메뉴 닫힘, 영상 아래 돌아가기 단추가 눌리는 자리(맨 위), 그리기 띠 숨김, 전체 화면(흉내)에서 끝내기 도구가 재생기와 안 겹침
  const back = $('yt-back'), bb = back.getBoundingClientRect(), atBack = document.elementFromPoint(bb.left + bb.width / 2, bb.top + bb.height / 2);
  const fsBar = document.querySelector('.fs-bar'), wrapEl0 = v.parentElement;
  wrapEl0.classList.add('fs-on'); if (fsBar) fsBar.hidden = false; await sleep(200);
  const fb = fsBar?.getBoundingClientRect(), hb = yt.holder.getBoundingClientRect();
  const fsOk = !!fb && fb.height > 0 && fb.bottom <= hb.top + 0.5;
  wrapEl0.classList.remove('fs-on'); if (fsBar) fsBar.hidden = true; await sleep(200);
  out.reviewer = {menuClosed: !menu.open, backVisible: vis(back), backTop: atBack === back, coachBar: [...document.querySelectorAll('.coach-bar,.coach-legend')].filter(vis).length, fsBarAbovePlayer: fsOk, fsBarH: fb ? Math.round(fb.bottom) : null, holderTop: Math.round(hb.top)};
  ok(out.reviewer.menuClosed && out.reviewer.backVisible && out.reviewer.backTop, '2b 메뉴 닫힘·돌아가기 단추 눌림');
  ok(!out.reviewer.coachBar, '2b 지시 그리기 띠 숨김');
  ok(fsOk, '2b 전체 화면 끝내기 도구가 재생기와 겹치지 않음');
  const vr = v.getBoundingClientRect(), hr = yt.holder.getBoundingClientRect();
  out.align = {video: [vr.x, vr.y, vr.width, vr.height].map(Math.round), holder: [hr.x, hr.y, hr.width, hr.height].map(Math.round)};
  ok(out.align.video.join() === out.align.holder.join(), '2 재생기와 영상 칸 같은 자리(겹침 좌표 같음)');
  // 3. 탐색 + 작전판 동기화(정지)
  $('time-input').value = ARG.t; $('seek').click();
  await wait(() => !v.seeking && Math.abs(v.currentTime - ARG.t) < 0.4, 'seek', 200).catch(() => {}); await sleep(600);
  out.seek = {target: ARG.t, t: +v.currentTime.toFixed(3), raw: +raw().toFixed(3), boardFrame: +$('pitch').dataset.frame};
  out.seek.err = +(out.seek.raw + off() - ARG.t).toFixed(3);
  ok(Math.abs(out.seek.err) < 1.0, `3 탐색 (${out.seek.raw})`);   // YouTube는 정지 중 탐색을 가까운 위치(측정 ±0.6초)로 보낸다. 작전판은 실제 위치를 따른다(아래)
  ok(Math.abs(out.seek.boardFrame / 25 - (out.seek.raw + off())) <= 0.2, `3 정지 작전판 차이 ${(out.seek.boardFrame / 25 - out.seek.raw - off()).toFixed(3)}`);
  // 3b. YouTube 정책(RMF): 재생기 앞에 겹침 없음. 선수 표시를 켜도 영상 칸 안에 보이는 겹침 요소가 없고 안내 한 줄이 보인다
  $('layer-panel').open = true; if (!$('player-overlay').checked) $('player-overlay').click(); await sleep(1500);
  const wrapEl = v.parentElement, front = [...wrapEl.children].filter(c => c !== yt.holder && c !== v && vis(c));
  const ifr = yt.holder.querySelector('iframe'), hrc = yt.holder.getBoundingClientRect();
  const topAt = document.elementFromPoint(hrc.left + hrc.width / 2, hrc.top + hrc.height / 2);
  out.overlay = {visibleFront: front.map(c => c.className || c.id), note: vis($('yt-video-note')) ? $('yt-video-note').textContent.slice(0, 30) : null, topIsPlayer: topAt === ifr, topAt: topAt ? (topAt.id || topAt.className || topAt.tagName) + '<' + (topAt.parentElement?.id || topAt.parentElement?.className || '') : null, drawHidden: !vis($('coach-draw'))};
  ok(!out.overlay.visibleFront.length, '3b 재생기 앞 겹침 없음 ' + out.overlay.visibleFront.join(','));
  ok(!!out.overlay.note && out.overlay.topIsPlayer && out.overlay.drawHidden, '3b 안내 한 줄·재생기 맨 위·지시 그리기 숨김');
  $('player-overlay').click(); $('layer-panel').open = false; await sleep(200);
  // 4. 재생 중 동기화(rAF마다 작전판 프레임 vs 재생기 시각) + 재생 상태
  const st0 = yt.player().getPlayerState(); await v.play(); const played = await wait(() => !v.paused, 'play', 300).catch(() => false);
  out.playStart = {before: st0, after: yt.player().getPlayerState(), played: !!played, seeking: v.seeking, t: +v.currentTime.toFixed(2)};
  if (!played) { await sleep(12000); out.afterFail = {notice: $('notice').textContent, ytActive: yt.active(), state: yt.player()?.getPlayerState?.(), src: decodeURIComponent(v.currentSrc).split('/').pop(), status: $('yt-status').textContent};
    out.fails = [...fails, '4 재생 시작 안 됨']; out.pass = false; return out; }
  await sleep(800);
  const diffs = []; const tEnd = performance.now() + 4000;
  while (performance.now() < tEnd) { await new Promise(r => requestAnimationFrame(r)); const f = +$('pitch').dataset.frame; diffs.push(f / 25 - (raw() + off())); }
  const abs = diffs.map(Math.abs).sort((a, b) => a - b);
  out.playSync = {n: diffs.length, median: +abs[abs.length >> 1].toFixed(3), p95: +abs[Math.floor(abs.length * .95)].toFixed(3), max: +abs[abs.length - 1].toFixed(3), playText: $('play').textContent, advanced: +(v.currentTime - ARG.t).toFixed(2)};
  ok(out.playSync.p95 <= 0.2, `4 재생 중 작전판 차이 p95 ${out.playSync.p95}`);
  ok(out.playSync.advanced > 2 && out.playSync.playText === '일시정지', '4 재생 진행·단추 상태');
  // 5. 배속
  $('speed').value = '2'; $('speed').dispatchEvent(new Event('change')); await sleep(900);
  out.rate = {app: v.playbackRate, yt: yt.player().getPlaybackRate()};
  ok(out.rate.yt === 2, '5 배속 2×');
  $('speed').value = '1'; $('speed').dispatchEvent(new Event('change')); await sleep(400);
  // 6. 단축키: Space 정지, → 10초
  v.pause(); await wait(() => v.paused, 'pause', 100); await sleep(300);
  const k0 = v.currentTime; document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', code: 'ArrowRight', bubbles: true})); await wait(() => !v.seeking, 'key seek', 100).catch(() => {}); await sleep(700);
  out.key = {from: +k0.toFixed(2), to: +v.currentTime.toFixed(2)};
  ok(Math.abs(out.key.to - out.key.from - 10) < 0.6, `6 → 10초 (${out.key.from}→${out.key.to})`);
  // 7. A–B 반복: [ ] 로 4초 구간, 재생하면 B 뒤 A로
  const a = v.currentTime; document.body.dispatchEvent(new KeyboardEvent('keydown', {key: '[', code: 'BracketLeft', bubbles: true})); await sleep(200);
  v.currentTime = a + 3; await wait(() => !v.seeking, 'ab seek', 100).catch(() => {}); await sleep(400);
  document.body.dispatchEvent(new KeyboardEvent('keydown', {key: ']', code: 'BracketRight', bubbles: true})); await sleep(300);
  out.ab = {status: $('ab-status')?.textContent || ''};
  v.currentTime = a + 1.5; await wait(() => !v.seeking, 'ab seek2', 100).catch(() => {}); await v.play(); await sleep(3500);
  out.ab.after = +(v.currentTime - a).toFixed(2); v.pause();
  ok(/반복 켜짐/.test(out.ab.status), '7 A–B 반복 켜짐');
  ok(out.ab.after >= 0 && out.ab.after < 3.2, `7 B 뒤 A로 (${out.ab.after})`);
  // 8. 타임라인 막대(키보드 → 0.5초씩 4번 = 2초) 탐색
  const tb0 = v.currentTime; $('timeline').focus();
  for (let i = 0; i < 4; i++) { $('timeline').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true, cancelable: true})); await sleep(250); }
  await wait(() => !v.seeking, 'tl seek', 120).catch(() => {}); await sleep(600);
  out.timeline = {from: +tb0.toFixed(2), t: +v.currentTime.toFixed(2), aria: $('timeline').getAttribute('aria-valuenow')};
  ok(out.timeline.t - out.timeline.from > 0.8, `8 타임라인 탐색 (${out.timeline.from}→${out.timeline.t})`);
  out.ytHosts = hosts();
  // 9. 로컬 파일로 돌아가기
  $('yt-back').click();
  await wait(() => !yt.active() && v.readyState >= 2 && decodeURIComponent(v.currentSrc).includes('/video/'), 'back', 300).catch(() => {}); await sleep(600);
  out.back = {active: yt.active(), src: decodeURIComponent(v.currentSrc).split('/').pop(), t: +v.currentTime.toFixed(1), controls: v.hasAttribute('controls'), holderHidden: yt.holder.hidden, status: $('yt-status').textContent};
  ok(!out.back.active && /1Q/.test(out.back.src) && out.back.controls && out.back.holderHidden, '9 로컬 파일로 돌아감');
  ok(Math.abs(out.back.t - out.timeline.t) < 2, '9 같은 시각 유지');
  out.overflowX = document.documentElement.scrollWidth - innerWidth; ok(out.overflowX <= 0, '10 가로 넘침');
  out.fails = fails; out.pass = !fails.length; return out;
})()
