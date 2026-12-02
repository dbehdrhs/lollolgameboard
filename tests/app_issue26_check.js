// #26 1단계 수락 확인(docs/design/telestrator-26.md 7절 AC1–AC11 + PM AC13 이어 붙이기). 실제 1Q 영상·선수 자료.
// 대표 장면: S1 46초 따라가기, S2 55초 끊김·이어 붙이기, S3 496초(8분 16초) 보정 의심. 새 임시 프로필(브라우저 저장소)에만 쓴다.
// 실행: python3 scripts/analysis_probe.py appcheck --check-script tests/app_issue26_check.js --check-arg '{"part":1}' --widths 1440 --app-port 8791 --cdp-port 9241 --out <dir>
//   part 1 = AC1·2·3·7·8·10·11(S1·S2·S3 그리기 포함), part 2 = AC4·5·6·13·9(390은 --mobile --widths 390 --height 844)
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const txt = e => (e ? e.textContent : '').replace(/\s+/g, ' ').trim();
  const med = a => { const s = [...a].sort((x, y) => x - y); return s.length ? (s[(s.length - 1) >> 1] + s[s.length >> 1]) / 2 : null; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const seek0 = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek0 ' + t); };
  const out = {width: innerWidth, coarse: matchMedia('(pointer:coarse)').matches, part: ARG.part};
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video'); await sleep(800);
  // reviewer ①: 지시가 없는 기본 화면에서는 선수 자료(players-q*.json, 약 7 MB)를 받지 않는다(#34 기본 꺼짐)
  await seek0(30); await sleep(1500);
  out.defaultFetched = performance.getEntriesByType('resource').map(e => e.name).filter(n => /players-q\d/.test(n)).map(n => n.split('/').pop());
  ok(out.defaultFetched.length === 0, '기본 화면 선수 자료 받지 않음');
  const PC = await import('/app/player_core.mjs'), CC = await import('/app/coach_core.mjs');
  const po = window.__playerOverlay, co = window.__coach;
  ok(!!po && !!co, 'overlay api');
  window.confirm = () => true;   // 가져오기 확인 창(점검 전용)
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); await sleep(350); };
  const project = () => JSON.parse(localStorage.getItem('lollolfc-local-mvp-v1')).project;
  const notes = () => project().quarters[1].notes || [];
  // 선수 자료
  po.data(1); await wait(() => po.data(1), 'players', 900);
  const ix = CC.withKeys(po.data(1)), FPS = 25;
  const alive = (t, f) => f >= t.start && f <= t.end && PC.sampleAt(t, f, ix.step);
  const wrapR = () => v.parentElement.getBoundingClientRect();
  const capClick = async (x, y) => { const w = wrapR(); document.querySelector('.coach-capture').dispatchEvent(new MouseEvent('click', {bubbles: true, clientX: w.left + x, clientY: w.top + y})); await sleep(150); };
  const ringOf = key => po.ringPoints().find(r => r.key === key);
  const B = () => po.box();
  async function draw(t0, span, {key = null, arrow = null} = {}) {
    await seek(t0);
    $('coach-draw').click(); await sleep(400);
    const sel = document.querySelector('.coach-bar select'); sel.value = String(span); sel.dispatchEvent(new Event('change')); await sleep(100);
    if (key) { await wait(() => document.querySelector(`.pl-hit[data-key="${key}"]`), 'hit ' + key); document.querySelector(`.pl-hit[data-key="${key}"]`).click(); await sleep(250); }
    if (arrow) {
      document.querySelector('.coach-bar [data-tool=move]').click(); await sleep(200);
      const b = B(); let a;
      if (arrow === 'linked') { const r = ringOf(key); a = [r.x, r.y]; }
      else {   // 링에서 먼 경기장 안 빈 자리(지면 격자를 화면에 투영해 고른다)
        const rs = po.ringPoints(), h0 = PC.hAt(ix, Math.round(v.currentTime * FPS)); a = null;
        for (let X = 10; X <= 90 && !a; X += 4) for (let Y = -24; Y <= 24; Y += 4) {
          const p = PC.applyH(h0, X, Y), x = b.ox + p[0] * b.k, y = b.oy + p[1] * b.k;
          if (x > b.ox + 20 && x < b.ox + 1280 * b.k - 20 && y > b.oy + 40 && y < b.oy + 720 * b.k - 70 && rs.every(r => Math.hypot(r.x - x, r.y - y) > (out.coarse ? 46 : 34))) { a = [x, y]; break; }
        }
        if (!a) { document.querySelector('.coach-bar [data-act=cancel]').click(); await sleep(200); return null; }
      }
      // 끝점: 시작점에서 경기장 쪽으로 6 m(지면 좌표로 정해 화면에 투영)
      const f = Math.round(v.currentTime * FPS), h = PC.hAt(ix, f), gs = CC.toGround(h, (a[0] - b.ox) / b.k, (a[1] - b.oy) / b.k);
      const ge = [gs[0] + (gs[0] > 50 ? -6 : 6), gs[1] + (gs[1] > 0 ? -3 : 3)], pe = PC.applyH(h, ...ge), e = [b.ox + pe[0] * b.k, b.oy + pe[1] * b.k];
      await capClick(a[0], a[1]); await capClick(e[0], e[1]);
    }
    document.querySelector('.coach-bar [data-act=done]').click(); await sleep(400);
    return notes().at(-1);
  }
  const svgCount = () => document.querySelectorAll('.coach-svg .coach-ring, .coach-svg .coach-arrow, .coach-svg .coach-real-line').length;
  // 재생하며 표본: [{t, f, g, n}]
  async function play(ms, rate = 1) {
    $('speed').value = String(rate); $('speed').dispatchEvent(new Event('change'));
    const rows = []; await v.play().catch(() => {});
    const end = performance.now() + ms;
    while (performance.now() < end) { await sleep(60); const g = co.geometry(); rows.push({t: v.currentTime, f: g?.f, g: g && JSON.parse(JSON.stringify({rings: g.rings, arrows: g.arrows, lost: g.lost, sus: g.sus, h: g.h, ms: g.ms})), n: svgCount()}); }
    v.pause(); $('speed').value = '1'; $('speed').dispatchEvent(new Event('change')); await sleep(200);
    return rows;
  }
  // 표시 구간 밖 요소 0(AC1): 그 행의 프레임이 모든 지시 구간 밖이면 그린 것 0
  const outside = (rows, list) => rows.filter(r => r.f != null && !list.some(n => r.f / FPS >= n.t0 - 1e-6 && r.f / FPS <= n.t1 + 1e-6) && r.n > 0).length;

  // 장면 고르기(자료에서)
  const f46 = 46 * FPS, f55 = 55 * FPS, f496 = 496 * FPS;
  const team1 = t => t.team === 'team1';
  const S1key = ix.tracks.filter(t => team1(t) && alive(t, f46) && t.end >= f46 + 6 * FPS).sort((a, b) => b.end - a.end)[0]?.key;
  const S2key = ix.tracks.filter(t => team1(t) && alive(t, f55) && t.end > f55 + 2 * FPS && t.end < f55 + 7.5 * FPS).sort((a, b) => Math.abs(a.end - (f55 + 5 * FPS)) - Math.abs(b.end - (f55 + 5 * FPS)))[0]?.key;
  const S3key = ix.tracks.filter(t => alive(t, f496) && t.end >= f496 + 6 * FPS && (t.team === 'team1' || t.team === 'team2')).sort((a, b) => b.end - a.end)[0]?.key;
  out.keys = {S1key, S2key, S3key};

  if (ARG.part === 1) {
    // S1: 선수 강조 + 연결 화살표(5초)
    const n1 = await draw(46, 5, {key: S1key, arrow: 'linked'});
    out.n1 = {t0: n1?.t0, t1: n1?.t1, follow: n1?.follow, items: n1?.items.map(i => i.kind + (i.link ? '+link' : ''))};
    ok(n1 && n1.follow[0]?.key === S1key && n1.items.some(i => i.kind === 'move' && i.link), 'S1 그리기(선수 강조·연결 화살표)');
    // AC1 정지 탐색: 앞 1초·안·뒤 1초
    const at = {};
    for (const t of [45, 46, 48.5, 51, 52]) { await seek(t); at[t] = svgCount(); }
    out.ac1_seek = at;
    ok(at[45] === 0 && at[52] === 0 && at[46] > 0 && at[48.5] > 0 && at[51] > 0, 'AC1 탐색 구간 밖 0·안 보임');
    // 재생 1×·2×·0.5× (구간 밖에서 안으로)
    await seek(44.5); const r1 = await play(8000, 1);
    await seek(44.5); const r2 = await play(4500, 2);
    await seek(45.5); const r05 = await play(4000, 0.5);
    // A–B 반복(45–52초) 켜고 2×
    await seek(45); document.dispatchEvent(new KeyboardEvent('keydown', {key: '[', bubbles: true})); await sleep(150);
    await seek(52); document.dispatchEvent(new KeyboardEvent('keydown', {key: ']', bubbles: true})); await sleep(150);
    await seek(45); const rab = await play(9000, 2);
    $('ab-clear').click(); await sleep(200);
    const L = [n1];
    out.ac1_play = {r1: outside(r1, L), r2: outside(r2, L), r05: outside(r05, L), ab: outside(rab, L), inside: [r1, r2, r05, rab].map(rs => rs.filter(r => r.n > 0).length), abWrapped: rab.some((r, i) => i && r.t < rab[i - 1].t - 1)};
    ok(!out.ac1_play.r1 && !out.ac1_play.r2 && !out.ac1_play.r05 && !out.ac1_play.ab && out.ac1_play.inside.every(x => x > 0), 'AC1 재생·배속·A–B 구간 밖 0');
    ok(out.ac1_play.abWrapped, 'A–B 반복이 돌았음');
    // AC2: 원 중심 ↔ 그 추적 박스 아래 가운데 / 박스 높이
    const ratios = [], b = B(), tr = ix.byKey.get(S1key);
    for (const r of [...r1, ...r2]) for (const ring of r.g?.rings || []) { const s = PC.sampleAt(tr, r.f, ix.step); if (!s) continue; ratios.push(Math.hypot(ring.x - (b.ox + (s[1] + s[3]) / 2 * b.k), ring.y - (b.oy + s[4] * b.k)) / ring.boxH); }
    out.ac2 = {n: ratios.length, median: med(ratios), max: Math.max(0, ...ratios)};
    ok(ratios.length > 20 && out.ac2.median <= 0.5, 'AC2 따라가기 거리');
    // AC3: 화살표 점을 그 프레임 h의 역변환으로 되돌린 지면 좌표가 저장값과 0.3 m 안(보정 의심 아닌 프레임)
    const errs = [];
    for (const r of [...r1, ...r2]) { if (r.g?.sus || !r.g?.h) continue; for (const a of r.g.arrows) for (const [px, gp] of [[a.a, a.ground[0]], [a.b, a.ground[1]]]) { const g = CC.toGround(r.g.h, (px[0] - b.ox) / b.k, (px[1] - b.oy) / b.k); errs.push(Math.hypot(g[0] - gp[0], g[1] - gp[1])); } }
    out.ac3 = {n: errs.length, max: Math.max(0, ...errs)};
    ok(errs.length > 20 && out.ac3.max <= 0.3, 'AC3 경기장 고정');
    // AC11 성능
    const ms = [...r1, ...r2].map(r => r.g?.ms).filter(x => x != null);
    out.ac11 = {median: med(ms), p90: [...ms].sort((x, y) => x - y)[Math.floor(ms.length * 0.9)]};
    ok(out.ac11.median <= 4, 'AC11 그리기 시간 중앙값 ≤ 4ms');
    // AC7: 선 모양·범례·토글
    await seek(49);
    const coachLine = document.querySelector('.coach-svg .coach-line'), realLine = document.querySelector('.coach-svg .coach-real-line');
    out.ac7 = {coachDash: coachLine?.getAttribute('stroke-dasharray') ?? null, realDash: realLine?.getAttribute('stroke-dasharray') ?? null, legendItems: document.querySelectorAll('.coach-legend .lg-coach, .coach-legend .lg-real').length, toggles: document.querySelectorAll('.coach-legend [data-show]').length, legendShown: !document.querySelector('.coach-legend').hidden};
    document.querySelector('.coach-legend [data-show=coach]').click(); await sleep(200);
    out.ac7.coachOff = {coach: document.querySelectorAll('.coach-svg .coach-arrow, .coach-svg .coach-ring').length, real: document.querySelectorAll('.coach-svg .coach-real-line').length};
    document.querySelector('.coach-legend [data-show=coach]').click(); document.querySelector('.coach-legend [data-show=real]').click(); await sleep(200);
    out.ac7.realOff = {coach: document.querySelectorAll('.coach-svg .coach-arrow, .coach-svg .coach-ring').length, real: document.querySelectorAll('.coach-svg .coach-real-line').length};
    document.querySelector('.coach-legend [data-show=real]').click(); await sleep(200);
    ok(!out.ac7.coachDash && out.ac7.realDash && out.ac7.legendItems === 2 && out.ac7.toggles === 2 && out.ac7.legendShown, 'AC7 선 모양·범례');
    ok(out.ac7.coachOff.coach === 0 && out.ac7.coachOff.real > 0 && out.ac7.realOff.coach > 0 && out.ac7.realOff.real === 0, 'AC7 토글 따로');
    out.summaryS1 = txt($('coach-summary'));
    ok(/도착 차이 \d+\.\d m|가장 가까이 \d/.test(out.summaryS1), 'S1 비교 거리 계산');
    { const m = out.summaryS1.match(/가장 가까이 (\d+\.\d) m/); ok(m && +m[1] < 15, 'S1 비교 거리가 화살표 길이(6 m) 범위'); }
    // 둘째·셋째 지시(S2·S3) 그려 두기(체크포인트 여러 개)
    await draw(55, 8, {key: S2key, arrow: 'linked'}); await draw(496, 5, {key: S3key, arrow: 'linked'});
    // AC8 체크포인트
    await seek(30);
    const host = innerWidth <= 480 ? '.mtl-events' : '.mtl-notes';
    const cps = () => [...document.querySelectorAll(host + ' .mtl-cp')];
    out.ac8 = {count: cps().length, glyph: cps().map(c => txt(c)), rowShown: innerWidth <= 480 ? true : !document.querySelector('.mtl-notes').hidden, spans: document.querySelectorAll('.mtl-notes .mtl-cp-span').length};
    cps()[0]?.click(); await sleep(500);
    out.ac8.afterClick = {t: +v.currentTime.toFixed(2), paused: v.paused, summary: txt($('coach-summary')).slice(0, 60)};
    const c0 = cps()[0]; c0.focus(); c0.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true})); await sleep(100);
    out.ac8.arrowFocus = document.activeElement?.dataset?.id === cps()[1]?.dataset.id;
    const before = notes().length; document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Delete', bubbles: true})); await sleep(300);
    out.ac8.deleted = before - notes().length;
    document.querySelector('#notice .notice-undo')?.click(); await sleep(300);
    out.ac8.undone = notes().length === before;
    ok(out.ac8.count >= 2 && out.ac8.glyph.every(g => g.includes('⚑')) && Math.abs(out.ac8.afterClick.t - 46) < 0.1 && /⚑/.test(out.ac8.afterClick.summary), 'AC8 체크포인트 이동·상세');
    ok(out.ac8.arrowFocus && out.ac8.deleted === 1 && out.ac8.undone, 'AC8 키보드 이동·삭제·되돌리기');
    // 저장 구간과 겹치면 '이 구간 안 지시 N개'
    await seek(44); document.dispatchEvent(new KeyboardEvent('keydown', {key: '[', bubbles: true})); await sleep(100); await seek(60); document.dispatchEvent(new KeyboardEvent('keydown', {key: ']', bubbles: true})); await sleep(200);
    out.rangeInfo = txt($('ab-status')); $('ab-clear').click(); await sleep(200);
    ok(/이 구간 안 지시 2개/.test(out.rangeInfo), '저장 구간 안 지시 수');
    // AC10: 내보내기 → 지시 없는 옛 JSON 가져오기 → 지시 든 JSON 가져오기
    const saved = project(), old = JSON.parse(JSON.stringify(saved)); for (const q of [1, 2, 3, 4]) delete old.quarters[q].notes;
    const imp = async obj => { const dt = new DataTransfer(); dt.items.add(new File([JSON.stringify(obj)], 'p.json', {type: 'application/json'})); $('import').files = dt.files; $('import').dispatchEvent(new Event('change')); await sleep(800); };
    await imp(old); out.ac10 = {oldImported: (project().quarters[1].notes || []).length === 0, notice1: txt($('notice')).slice(0, 40)};
    await imp(saved); out.ac10.roundTrip = JSON.stringify(notes()) === JSON.stringify(saved.quarters[1].notes);
    ok(out.ac10.oldImported && out.ac10.roundTrip, 'AC10 옛 JSON·왕복');
  }

  if (ARG.part === 2) {
    // reviewer ②: 그리는 중 ←/→·시각 입력으로 옮겨도 그린 시각(t0)에 머문다
    await seek(100); $('coach-draw').click(); await sleep(300);
    document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true})); await sleep(500);
    const afterKey = +v.currentTime.toFixed(2);
    $('time-input').value = 130; $('seek').click(); await sleep(600);
    out.seekWhileDrawing = {afterKey, afterInput: +v.currentTime.toFixed(2), notice: txt($('notice')).slice(0, 40)};
    document.querySelector('.coach-bar [data-act=cancel]').click(); await sleep(300);
    ok(Math.abs(afterKey - 100) < 0.1 && Math.abs(out.seekWhileDrawing.afterInput - 100) < 0.1, '그리는 중 탐색은 t0로 되돌림');
    // S2 끊김(AC4) + 이어 붙이기(AC13)
    const n2 = await draw(55, 8, {key: S2key, arrow: 'linked'});
    const t2 = ix.byKey.get(S2key), lostT = (t2.end + 15) / FPS;
    await seek(Math.min(n2.t1 - 0.2, lostT));
    const g = co.geometry();
    const last = [...t2.s].filter(r => r[0] <= g.f).at(-1), b = B();
    out.ac4 = {lost: g.lost.length, rings: g.rings.length, tag: [...document.querySelectorAll('.coach-svg .coach-tag.lost')].map(txt), lostAt: g.lost[0] && [Math.round(g.lost[0].x), Math.round(g.lost[0].y)], lastFoot: [Math.round(b.ox + (last[1] + last[3]) / 2 * b.k), Math.round(b.oy + last[4] * b.k)], summary: txt($('coach-summary'))};
    ok(out.ac4.lost === 1 && out.ac4.rings === 0 && out.ac4.tag.includes('추적 끊김') && Math.hypot(out.ac4.lostAt[0] - out.ac4.lastFoot[0], out.ac4.lostAt[1] - out.ac4.lastFoot[1]) < 2, 'AC4 끊김 표시·마지막 관측 자리');
    ok(/계산 못 함/.test(out.ac4.summary), 'AC4 도착 거리 계산 못 함');
    // AC13: 끊긴 원 누름 → 후보 → 링 한 번
    const hit = document.querySelector('.coach-lost-hit'); ok(!!hit, 'AC13 끊긴 원 누를 자리'); hit?.click(); await sleep(400);
    out.ac13 = {notice: txt($('notice')).slice(0, 80), cands: document.querySelectorAll('.coach-svg .coach-cand').length};
    const fNow = Math.round(v.currentTime * FPS);
    const rp = po.ringPoints(), cand = CC.attachCandidates(ix, t2, t => ({team: t.team, number: null})).map(c => c.key).find(k => rp.some(r => r.key === k));
    const pick = cand || rp.find(r => ix.byKey.get(r.key)?.team === 'team1' && r.key !== S2key)?.key;
    out.ac13.pick = pick; out.ac13.pickWasCandidate = !!cand;
    document.querySelector(`.pl-hit[data-key="${pick}"]`)?.click(); await sleep(400);
    const n2b = notes().find(n => n.id === n2.id);
    out.ac13.follow = n2b.follow;
    await seek(+(fNow / FPS + 0.4).toFixed(2));
    const g2 = co.geometry();
    out.ac13.after = {rings: g2.rings.map(r => r.key), lost: g2.lost.length, attachMarks: g2.attachMarks.length};
    ok(n2b.follow.length === 2 && n2b.follow[1].key === pick && g2.rings[0]?.key === pick && g2.lost.length === 0, 'AC13 이어 붙여 그 추적을 따라감');
    // 저장 → 다시 불러오기(가져오기) 뒤에도 그대로, 원본 identityFixes 바뀌지 않음
    const saved = project();
    const dt = new DataTransfer(); dt.items.add(new File([JSON.stringify(saved)], 'p.json', {type: 'application/json'})); $('import').files = dt.files; $('import').dispatchEvent(new Event('change')); await sleep(900);
    await seek(+(fNow / FPS + 0.4).toFixed(2));
    out.ac13.reload = {follow: notes().find(n => n.id === n2.id)?.follow, ring: co.geometry().rings[0]?.key, identityFixes: (project().quarters[1].identityFixes || []).length};
    ok(JSON.stringify(out.ac13.reload.follow) === JSON.stringify(n2b.follow) && out.ac13.reload.ring === pick && out.ac13.reload.identityFixes === 0, 'AC13 다시 불러온 뒤 그대로·자동으로 붙지 않음');
    // AC5 보정 의심(S3)
    await draw(496, 5, {key: S3key, arrow: 'linked'});
    await seek(498);
    const g3 = co.geometry(), arr = document.querySelector('.coach-svg .coach-arrow'), real = document.querySelector('.coach-svg .coach-real-line');
    out.ac5 = {sus: g3.sus, arrowOpacity: arr ? +arr.getAttribute('opacity') : null, realOpacity: real ? +real.getAttribute('opacity') : null, state: txt(document.querySelector('.coach-legend .coach-state')), summary: txt($('coach-summary'))};
    ok(out.ac5.sus && out.ac5.arrowOpacity <= 0.5 && (out.ac5.realOpacity == null || out.ac5.realOpacity <= 0.5) && out.ac5.state === '위치 불확실', 'AC5 흐리게·위치 불확실');
    ok(!/\d\.\d m/.test(out.ac5.summary.replace(/3 m 안/, '')) && /m 숨김|계산 못 함/.test(out.ac5.summary), 'AC5 m 숨김');
    // AC6 연결 없는 화살표
    let n6 = null, t6 = null;
    for (const tt of [120, 200, 300, 700, 900]) { const before = notes().length; const r = await draw(tt, 3, {arrow: 'free'}); if (r && notes().length > before) { n6 = r; t6 = tt; break; } }
    ok(!!n6, 'AC6 빈 자리 찾음');
    await seek((t6 ?? 120) + 1);
    out.ac6 = {link: n6?.items.find(i => i.kind === 'move')?.link, follow: n6?.follow.length, summary: txt($('coach-summary'))};
    ok(out.ac6.link === false && out.ac6.follow === 0 && /관측 없음/.test(out.ac6.summary) && !/\d\.\d m/.test(out.ac6.summary), 'AC6 관측 없음');
    // AC9: 390 누를 자리·넘침
    $('coach-draw').click(); await sleep(400);
    const barBtns = [...document.querySelectorAll('.coach-bar button, .coach-bar select')].map(e => Math.round(e.getBoundingClientRect().height));
    document.querySelector('.coach-bar [data-act=cancel]').click(); await sleep(300);
    const cpH = [...document.querySelectorAll('.mtl-cp')].map(e => Math.round(e.getBoundingClientRect().height));
    out.ac9 = {barMinH: Math.min(...barBtns), cpMinH: cpH.length ? Math.min(...cpH) : null, overflowX: document.documentElement.scrollWidth - innerWidth, drawingAfterCancel: co.drawing};
    if (out.coarse) ok(out.ac9.barMinH >= 44 && (out.ac9.cpMinH == null || out.ac9.cpMinH >= 44), 'AC9 누를 자리 44px');
    ok(out.ac9.overflowX <= 0 && !out.ac9.drawingAfterCancel, 'AC9 넘침 0·취소');
  }
  // 캡처용: 지시가 보이는 시각에 멈춰 둔다(part 1 = S1 48.5초, part 2 = S2 이어 붙인 뒤)
  if (ARG.part === 1) await seek(48.5); else await seek(61.5);
  scrollTo(0, 0); await sleep(300);
  out.fails = fails; out.pass = !fails.length;
  return out;
})()
