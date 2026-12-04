// #44 2회차 점검(사용자 의견 12-04: 작은 화면에서 캡슐이 큼 · 공·심판 표시 · 심판은 기본 숨김(영상·작전판)). 실제 앱으로 잰다.
// __CHECK_ARG__ = {"scenes":[[1,934],[1,179],[3,411]],"fs":true}
// A 크기: 배지·선택 캡슐 면적 / 영상 그림 면적. 지금 화면(일반)과 영상 칸을 화면 전체로 늘린 상태(전체 화면 흉내, fs)를 함께 잰다. 기준은 1920×1080 전체 화면.
// B 표시 대상: 기본 = 선수만(공·심판 꺼짐), 작전판·미니맵·범례·낭독 요약에서도 심판·기타 숨김. 켜면 영상 위 심판 링 키 ⊆ 작전판 '심판·기타' 표식 키.
// C 공: 실측 = 실선, 추정 = 점선, 위치 불명 = 없음, 튄 점(#39 기준) = 흐림. 그린 원 중심 = 공 추적 행을 h로 올린 자리.
// D 기억: 체크를 바꾼 뒤 같은 주소를 iframe으로 열어(새로고침과 같음) 체크 상태가 남는지. 끝나면 기본으로 되돌린다.
// E 기본 조작 수·가로 넘침·외부 요청.
(async () => { try { return await (async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  for (const k of ['lollolfc.playerLabels', 'lollolfc.overlayTargets', 'lollolfc.showReferee']) try { localStorage.removeItem(k); } catch {}
  const P = await import('/app/player_core.mjs'), FV = await import('/app/field_view.mjs');
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  const vis = el => { if (!el || el.closest('[hidden]') || el.closest('[data-feat-off]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const tabStops = () => [...document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]')].filter(el => el.tabIndex >= 0 && !el.disabled && vis(el) && el.id !== 'video' && !el.closest('#tokens') && !el.closest('[inert]')).length;
  const out = {width: innerWidth, height: innerHeight, tab0: tabStops()};
  const setQ = async q => { if ($('quarter').value !== String(q)) { $('quarter').value = String(q); $('quarter').dispatchEvent(new Event('change')); await wait(() => v.readyState >= 2, 'q'); await sleep(900); } };
  const seek = async t => { v.currentTime = t; await wait(() => Math.abs(v.currentTime - t) < .05 && !v.seeking && v.readyState >= 2, 'seek ' + t); await sleep(450); };
  const vidBox = () => { const r = v.getBoundingClientRect(), k = Math.min(r.width / 1280, r.height / 720); return {k, w: 1280 * k, h: 720 * k, ox: r.left + (r.width - 1280 * k) / 2, oy: r.top + (r.height - 720 * k) / 2}; };
  const click = async id => { $('layer-panel').open = true; await sleep(60); $(id).click(); $('layer-panel').open = false; await sleep(250); };
  // 기본 상태
  out.defaults = {players: $('pl-show-players').checked, ball: $('pl-show-ball').checked, ref: $('show-referee').checked, refOff: document.documentElement.classList.contains('ref-off')};
  ok(out.defaults.players && !out.defaults.ball && !out.defaults.ref && out.defaults.refOff, 'B 기본 = 선수만, 심판 숨김 ' + JSON.stringify(out.defaults));
  await click('player-overlay'); ok($('player-overlay').checked, '켜기');
  const pl = window.__playerOverlay;

  // A 크기
  const measure = async () => {
    const B = vidBox(), A = B.w * B.h, rows = [];
    for (const [q, t] of ARG.scenes) {
      await setQ(q); await seek(t);
      const badges = [...document.querySelectorAll('.pl-cap.pl-badge')].map(c => { const r = c.getBoundingClientRect(); return {a: r.width * r.height, fs: parseFloat(c.style.fontSize || getComputedStyle(c).fontSize)}; });
      // 선택 캡슐: 번호가 있는(없으면 아무) 선수를 고른다
      const doc = pl.data(q); const f = Math.round(t * 25);
      const keys = [...document.querySelectorAll('.pl-hit')].map(b => b.dataset.key);
      pl.select(keys[0] || null); await sleep(250);
      const cap = document.querySelector('.pl-cap.sel'); const cr = cap?.getBoundingClientRect();
      const ring = document.querySelector('.pl-ring:not(.sel) path, .pl-ring:not(.sel) polygon, .pl-ring:not(.sel) ellipse');
      rows.push({q, t, nBadge: badges.length, badgeFs: badges[0]?.fs ?? null, badgeRatio: badges.length ? +(badges.reduce((s, b) => s + b.a, 0) / badges.length / A * 100).toFixed(4) : null,
        capFs: cap ? parseFloat(cap.style.fontSize) : null, capRatio: cr ? +(cr.width * cr.height / A * 100).toFixed(4) : null, ringStroke: ring ? +ring.nextElementSibling?.getAttribute('stroke-width') || +ring.getAttribute('stroke-width') : null, frame: f, haveDoc: !!doc});
      pl.select(null); await sleep(150);
    }
    return {videoW: +B.w.toFixed(0), videoH: +B.h.toFixed(0), scale: +P.labelScale(B.w).s.toFixed(3), rows};
  };
  out.normal = await measure();
  if (ARG.fs) {   // 전체 화면 흉내: 영상 칸을 화면 전체로(#38 전체 화면과 같은 크기). 헤드리스는 진짜 전체 화면을 막는다
    const w = document.querySelector('.video-wrap'), old = w.getAttribute('style') || '';
    Object.assign(w.style, {position: 'fixed', left: '0', top: '0', width: '100vw', height: '100vh', zIndex: '60', background: '#000', margin: '0', maxWidth: 'none'});
    v.style.width = '100%'; v.style.height = '100%'; v.style.maxHeight = 'none'; await sleep(500);
    out.fs = await measure();
    w.setAttribute('style', old); v.style.width = v.style.height = v.style.maxHeight = ''; await sleep(400);
  }

  // B 심판·기타: 쿼터 1에서 심판 추적과 작전판 표식이 함께 있는 표본 시각을 찾는다(보호 구간 빼고)
  await setQ(1);
  const pdoc = await (await fetch('/app/auto-v5/players-q1.json')).json(), protect = t => (t >= 299 && t <= 311) || (t >= 599 && t <= 611);
  const refTimes = [];
  for (const tr of pdoc.tracks) if (tr.team === 'other' && tr.end - tr.start > 250) { const t = Math.round((tr.start + 100) / 25); if (!protect(t) && !refTimes.includes(t)) refTimes.push(t); if (refTimes.length >= 6) break; }
  out.ref = {times: refTimes, scenes: []};
  const boardOther = () => [...document.querySelectorAll('#pitch .field-layer .auto-marker.person.team-other[data-key]')];
  for (const t of refTimes.slice(0, 3)) {
    await seek(t);
    out.ref.scenes.push({t, off: {videoRef: document.querySelectorAll('.pl-ring.ref').length, boardOther: boardOther().length, boardOtherVisible: boardOther().filter(m => m.getBoundingClientRect().width > 0).length, summary: $('board-summary').textContent}});
  }
  out.ref.legendHidden = [...document.querySelectorAll('.lg-ref')].every(e => getComputedStyle(e).display === 'none');
  await click('show-referee');
  ok($('show-referee').checked && !document.documentElement.classList.contains('ref-off'), 'B 심판 켜기');
  let subset = 0, total = 0, both = 0;
  for (const [k, t] of refTimes.slice(0, 3).entries()) {
    await seek(t); await sleep(200);
    const vk = [...document.querySelectorAll('.pl-ring.ref')].map(g => g.dataset.key), bk = new Set(boardOther().map(m => m.dataset.key));
    const boardAll = new Set([...document.querySelectorAll('#pitch .field-layer .auto-marker.person[data-key]')].map(m => m.dataset.key));
    const onBoard = vk.filter(x => boardAll.has(x)); total += onBoard.length; subset += onBoard.filter(x => bk.has(x)).length; if (vk.length && bk.size) both++;
    Object.assign(out.ref.scenes[k], {on: {videoRef: vk.length, videoRefKeys: vk, boardOtherKeys: [...bk], boardOtherVisible: boardOther().filter(m => m.getBoundingClientRect().width > 0).length, summary: $('board-summary').textContent}});
  }
  out.ref.match = {videoRefOnBoard: total, sameAsBoardOther: subset, scenesWithBoth: both};
  out.ref.legendShown = [...document.querySelectorAll('.lg-ref')].every(e => getComputedStyle(e).display !== 'none');
  ok(out.ref.scenes.every(s => s.off.videoRef === 0 && s.off.boardOtherVisible === 0 && !/심판/.test(s.off.summary)), 'B 기본은 영상·작전판·요약에서 심판 숨김');
  ok(out.ref.legendHidden && out.ref.legendShown, 'B 범례 심판·기타 항목은 체크를 따름');
  ok(both > 0 && total > 0 && subset === total, `B 영상 심판 링 = 작전판 심판 표식(같은 추적) ${subset}/${total}`);
  ok(out.ref.scenes.every(s => s.on.boardOtherVisible === s.on.boardOtherKeys.length), 'B 켜면 작전판 심판 표식이 보임');
  // 선수 끄기
  await click('pl-show-players');
  out.playersOff = {rings: document.querySelectorAll('.pl-ring:not(.ref)').length, refRings: document.querySelectorAll('.pl-ring.ref').length};
  ok(out.playersOff.rings === 0, 'B 선수 끄면 선수 링 없음 ' + out.playersOff.rings);

  // C 공
  await click('pl-show-ball');
  const bt = await (await fetch('/app/auto-v5/balltrack-q1.json')).json(), bix = FV.ballTrackIndex(bt);
  const pick = (pred, n) => { const r = []; for (const row of bt.rows) { const t = row[0] / 25; if (row[0] % 25 || protect(t) || !pred(row)) continue; r.push(row); if (r.length >= n) break; } return r; };
  const obsRows = pick(r => r[1] === 0 && (r[6] ?? 1) >= 0.3 && !P.ballJump(bix, r[0]) && pdoc.h[String(r[0])], 4), estRows = pick(r => r[1] === 1 && pdoc.h[String(r[0])], 2), unkRows = pick(r => r[1] === 2, 2);
  const jumpRows = bt.rows.filter(r => r[0] % 25 === 0 && r[1] !== 2 && !protect(r[0] / 25) && P.ballJump(bix, r[0]) && pdoc.h[String(r[0])]).slice(0, 2);
  const fdoc = await (await fetch('/app/auto-v5/field-q1-000000.json')).json();
  out.ball = [];
  for (const [kind, rows] of [['obs', obsRows], ['est', estRows], ['unknown', unkRows], ['jump', jumpRows]]) for (const r of rows) {
    await seek(r[0] / 25); await sleep(150);
    const g = document.querySelector('.pl-ball-mark'), c = g?.querySelectorAll('circle')[1], B = vidBox(), lb = window.__plBall;
    const exp = r[1] === 2 ? null : P.ballPixel(FV.trackBallAt(bix, r[0]), pdoc.h[String(r[0])], fdoc.y_map, +fdoc.y_shift || 0);
    const wr = document.querySelector('.pl-layer').getBoundingClientRect();
    const drawn = c ? [(+c.getAttribute('cx') + wr.left - B.ox) / B.k, (+c.getAttribute('cy') + wr.top - B.oy) / B.k] : null;
    out.ball.push({kind, t: r[0] / 25, frame: lb?.f, mark: !!g, est: g?.classList.contains('est'), jump: g?.classList.contains('jump'), opacity: g ? +g.getAttribute('opacity') : null, dash: c?.getAttribute('stroke-dasharray') || null,
      errPx: drawn && exp ? +Math.hypot(drawn[0] - exp[0], drawn[1] - exp[1]).toFixed(2) : null});
  }
  const B_ = k => out.ball.filter(b => b.kind === k);
  ok(B_('obs').length && B_('obs').every(b => b.mark && !b.est && !b.dash && b.opacity === 1 && b.errPx != null && b.errPx < 1.5), 'C 실측 = 실선, 위치 맞음');
  ok(B_('est').every(b => b.mark && b.est && b.dash), 'C 추정 = 점선');
  ok(B_('unknown').every(b => !b.mark), 'C 위치 불명 = 없음');
  ok(B_('jump').every(b => b.mark && b.jump && b.opacity < 0.5), 'C 튄 점 = 흐림');

  // D 기억(같은 주소를 iframe으로 = 새로고침)
  const fr = document.createElement('iframe'); fr.style.cssText = 'position:fixed;left:0;top:0;width:400px;height:300px;opacity:0;pointer-events:none'; fr.src = location.href; document.body.append(fr);
  await wait(() => fr.contentDocument?.getElementById('pl-show-ball') && fr.contentDocument.readyState === 'complete' && fr.contentWindow.__playerOverlay, 'iframe', 900); await sleep(500);
  const fd = fr.contentDocument;
  out.remember = {players: fd.getElementById('pl-show-players').checked, ball: fd.getElementById('pl-show-ball').checked, ref: fd.getElementById('show-referee').checked, refOff: fd.documentElement.classList.contains('ref-off')};
  ok(!out.remember.players && out.remember.ball && out.remember.ref && !out.remember.refOff, 'D 새로고침 뒤 기억 ' + JSON.stringify(out.remember));
  fr.remove();
  // 기본으로 되돌림
  await click('pl-show-players'); await click('pl-show-ball'); await click('show-referee'); await click('player-overlay');
  out.restored = {players: $('pl-show-players').checked, ball: $('pl-show-ball').checked, ref: $('show-referee').checked, refOff: document.documentElement.classList.contains('ref-off')};
  ok(out.restored.players && !out.restored.ball && !out.restored.ref && out.restored.refOff, 'D 되돌림');
  for (const k of ['lollolfc.overlayTargets', 'lollolfc.showReferee']) try { localStorage.removeItem(k); } catch {}

  // E
  out.tab1 = tabStops(); ok(out.tab1 === out.tab0 && out.tab0 <= 21, `E 기본 조작 ${out.tab0}→${out.tab1}`);
  out.overflowX = document.documentElement.scrollWidth - document.documentElement.clientWidth; ok(out.overflowX <= 0, 'E 가로 넘침');
  out.external = performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin)); ok(!out.external.length, 'E 외부 요청');
  out.fails = fails; out.pass = !fails.length;
  return out;
})(); } catch (e) { return {error: String(e && e.stack || e)}; } })()
