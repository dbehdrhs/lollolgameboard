// #41 결정 1 'B+D' 화면 점검: 파일 메뉴의 '분석용 영상 가져오기'(YouTube Studio 다운로드 안내 4단계 + 공식 도움말 링크),
// 링크 재생(#40) 안내와 같은 자리, 자동 저장(yt-dlp)은 개발 모드에만 '약관상 권하지 않음'과 함께. 기본 화면 Tab 정지는 그대로.
// 서비스: --app-query 없이. 개발: --app-query dev=1. 폭: 1440·900·844 가로(--mobile --height 390)·390. 링크 재생 중 메뉴는 app_issue41_yt_check.js. __CHECK_ARG__ = {}
(async () => {
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const out = {width: innerWidth, mode: document.documentElement.dataset.mode};
  const external = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin));
  const tabStops = () => [...document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]')].filter(el => el.tabIndex >= 0 && !el.disabled && vis(el) && el.id !== 'video' && !el.closest('#tokens') && !el.closest('[inert]')).length;
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  const menu = $('file-menu'), help = $('vid-help');

  // 1. 기본 화면: 안내는 접힌 파일 메뉴 안, Tab 정지 변화 없음
  out.default = {menuOpen: menu.open, helpVisible: vis(help), tabStops: tabStops()};
  ok(!menu.open && !out.default.helpVisible, '1 기본은 파일 메뉴 접힘');

  // 2. 파일 메뉴 열기: 링크 재생과 같은 자리, 안내는 접힌 상태(요약 한 줄)
  menu.open = true; await sleep(200);
  const steps = [...help.querySelectorAll('.vid-steps li')], link = help.querySelector('a.vid-link');
  out.menu = {helpSummary: vis(help.querySelector('summary')), stepsHidden: !vis(steps[0]), ytForm: vis(document.querySelector('.yt-form')), sameMenu: !!help.closest('#file-menu') && !!$('yt-play').closest('#file-menu'), tabStops: tabStops()};
  ok(out.menu.helpSummary && out.menu.stepsHidden, '2 안내 요약만 보임');
  ok(out.menu.ytForm && out.menu.sameMenu, '2 링크 재생과 같은 메뉴');

  // 3. 안내 펼치기: 4단계, Studio·video/·링크 재생, 공식 도움말 링크(새 창, noopener). 누르기 전 외부 요청 없음
  help.open = true; await sleep(200);
  const text = help.textContent;
  out.help = {steps: steps.length, stepsVisible: steps.every(vis), href: link?.href, target: link?.target, rel: link?.rel, linkVisible: vis(link),
    studio: /YouTube Studio/.test(text), folder: /video\//.test(text), own: /본인 채널/.test(text), view: /YouTube 링크로 보기/.test(text), onlyThisMatch: /이 경기/.test(text)};
  ok(out.help.steps === 4 && out.help.stepsVisible, '3 단계 4줄');
  ok(out.help.studio && out.help.folder && out.help.own && out.help.view, '3 Studio·video/·본인 채널·링크 재생 안내');
  ok(out.help.onlyThisMatch, '3 지금 알아보는 파일 범위 안내');
  out.help.intro = vis(help.querySelector(':scope>p')); ok(out.help.intro, '3 소개 문단 보임');
  ok(out.help.href === 'https://support.google.com/youtube/answer/56100' && out.help.target === '_blank' && /noopener/.test(out.help.rel) && out.help.linkVisible, '3 공식 도움말 링크');
  const r = help.getBoundingClientRect();
  out.help.right = Math.round(r.right); const cw = document.documentElement.clientWidth; out.help.cw = cw;   // 휴대폰 흉내에서는 넘치면 innerWidth가 같이 넓어지므로 clientWidth와 비교
  ok(r.right <= cw + 0.5 && r.left >= -0.5, `3 안내가 화면 안(${Math.round(r.right)} / ${cw})`);
  const body = document.querySelector('.file-menu-body').getBoundingClientRect(); out.help.bodyRight = Math.round(body.right); ok(body.right <= cw + 0.5 && body.left >= -0.5, '3 파일 메뉴가 화면 안');
  out.overflowX = document.documentElement.scrollWidth - cw;
  // 메뉴가 영상·타임라인 아래에 깔리지 않음(900 이하 헤더 static 문제): 안내 단계·링크·링크 재생 단추 가운데 점의 맨 위 요소가 메뉴 안
  const onTop = el => { el.scrollIntoView({block: 'nearest'}); const q = el.getBoundingClientRect(); const t = document.elementFromPoint(q.left + Math.min(q.width / 2, 40), q.top + q.height / 2); return !!t && !!t.closest('.file-menu-body'); };
  out.help.onTop = [...steps, link, $('yt-play')].map(onTop);
  ok(out.help.onTop.every(Boolean), '3 메뉴가 다른 화면 아래에 깔림 ' + JSON.stringify(out.help.onTop)); ok(out.overflowX <= 0, '3 가로 넘침');

  // 4. 자동 저장(yt-dlp): 서비스 화면에는 없음, 개발 모드에는 '약관상 권하지 않음'과 함께
  const dl = $('youtube-download'), note = dl.closest('[role=group]').textContent;
  const panel = $('dev-panel'); const wasOpen = panel.open; panel.open = true; await sleep(150);
  out.download = {visible: vis(dl), note: /약관상 권하지 않음/.test(note), title: dl.closest('[role=group]').querySelector('strong').textContent};
  panel.open = wasOpen;
  if (out.mode === 'dev') ok(out.download.visible && out.download.note, '4 개발 모드: 자동 저장 + 약관 안내');
  else ok(!out.download.visible, '4 서비스 화면: 자동 저장 없음');

  help.open = false; menu.open = false; await sleep(150);
  out.after = {tabStops: tabStops()}; ok(out.after.tabStops === out.default.tabStops, `5 닫으면 Tab 정지 원래대로(${out.default.tabStops}→${out.after.tabStops})`);
  out.external = external(); ok(!out.external.length, '6 외부 요청 ' + out.external.join(','));
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
