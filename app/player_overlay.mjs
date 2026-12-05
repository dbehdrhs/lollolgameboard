// #34 영상 위 선수 표시(실험, 기본 꺼짐): 발밑 링·캡슐·선택·필터·궤적·거리·이동 방향, 링 클릭 보정. 설계: docs/design/player-id.md
// 자료가 없는 신원(이름·번호·포지션)은 만들지 않는다. 시선 자료는 없어 그리지 않는다.
import {FPS, KEY_PREFIX, indexPlayers, applyGroups, playersAt, sampleAt, identityAt, isLow, capsuleText, badgeText, homeAway, passFilter, applyH, ringShape, hAt, susAt,
    trail, velocity, fixRange, fmt, POS_GROUPS, pickRing, buildFix, labelScale, parseTargets, ballPixel, ballJump} from './player_core.mjs';
import {ballTrackIndex, trackBallAt} from './field_view.mjs';

const NS = 'http://www.w3.org/2000/svg';
const SEL = '#10B981', LOW = '#F59E0B', DARK = '#0d1a1f';
const TEAM_COLOR = {team1: '#ff5fa2', team2: '#ffffff', gk: '#ffe14d', other: '#c9c9c9'};
const POS_DETAIL = ['', 'LB', 'CB', 'RB', 'DM', 'CM', 'AM', 'LM', 'RM', 'LW', 'RW', 'ST', 'CF'];
const el = (tag, attrs = {}, ns = null) => {
  const e = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
};

export function createPlayerOverlay({video, wrap, toggleEl, boxEl, panelEl, getQuarter, getMode, getTeams, getFixes, addFix, notice, onSelect = null, base = '/app/auto-v5/',
  playersEl = null, ballEl = null, getShowRef = () => true, useGroups = () => false}) {
  let on = false,
    picker = null,
    peek = null,
    labels = 'num',
    boxes = false,
    selected = null,
    popover = null,
    chooser = null,
    filt = {pos: 'all', home: true, away: true},
    lastKey = '',
    lastQ = null,
    ringPts = [];
  const docs = new Map(), hitEls = new Map();   // 누를 자리는 추적 키마다 다시 쓴다(재생 중 프레임마다 새로 만들면 누르는 도중 요소가 바뀌어 클릭이 사라진다)
  // #44 이름표: 'num'(기본, 링 + 번호 있을 때만 작은 배지, 전체 캡슐은 선택·올림·초점 때만) | 'all'(#34 동작). 이 브라우저에만 기억(프로젝트 JSON 아님)
  const LABELS_KEY = 'lollolfc.playerLabels';
  try { if (localStorage.getItem(LABELS_KEY) === 'all') labels = 'all'; } catch { /* 저장소를 못 쓰면 기본 */ }
  // #44 2회차 표시 대상: 선수(기본 켬)·공(기본 끔), 이 브라우저에 기억. 심판·기타는 getShowRef(작전판과 같은 체크, main)
  const TARGETS_KEY = 'lollolfc.overlayTargets';
  let targets = {players: true, ball: false};
  try { targets = parseTargets(localStorage.getItem(TARGETS_KEY)); } catch { /* 기본 */ }
  if (playersEl) playersEl.checked = targets.players;
  if (ballEl) ballEl.checked = targets.ball;
  const ballDocs = new Map();   // 쿼터 → {ix, ym, shift} | null(불러오는 중) | false(없음)
  if (toggleEl) toggleEl.checked = false;
  if (boxEl) boxEl.checked = false;
  const layer = el('div', {class: 'pl-layer', role: 'group', 'aria-label': '영상 위 선수'}); layer.hidden = true;
  const svg = el('svg', {class: 'pl-svg', 'aria-hidden': 'true'}, NS);
  const hits = el('div', {class: 'pl-hits'});
  layer.append(svg, hits); wrap.append(layer);

  const groupDocs = new Map();   // #53 쿼터 → 묶음 적용 ix | null(불러오는 중) | false(없음)
  function data(q) {
    if (!docs.has(q)) { docs.set(q, null); fetch(base + `players-q${q}.json`).then(r => r.ok ? r.json() : null).then(d => { if (d) { docs.set(q, indexPlayers(d)); render(true); } }).catch(() => {}); }
    const ix = docs.get(q);
    if (!ix || !useGroups()) return ix;
    if (!groupDocs.has(q)) {
      groupDocs.set(q, null);
      fetch(base + `tracklinks-q${q}.json`).then(r => r.ok ? r.json() : null).then(g => { groupDocs.set(q, g ? applyGroups(ix, g) : false); render(true); }).catch(() => groupDocs.set(q, false));
    }
    return groupDocs.get(q) || ix;
  }
  function ballData(q) {   // #22 공 추적 + 판→지면 Y 되돌림(y_map은 field-q*.json 머리, 쿼터 첫 파일에서 읽는다)
    if (!ballDocs.has(q)) {
      ballDocs.set(q, null);
      Promise.all([fetch(base + `balltrack-q${q}.json`).then(r => r.ok ? r.json() : null), fetch(base + `field-q${q}-000000.json`).then(r => r.ok ? r.json() : null)])
        .then(([t, fd]) => { ballDocs.set(q, t && fd ? {ix: ballTrackIndex(t), ym: fd.y_map || null, shift: +fd.y_shift || 0} : false); render(true); })
        .catch(() => ballDocs.set(q, false));
    }
    return ballDocs.get(q);
  }
  function box() {   // 1280×720 영상 좌표 → 영상 칸 안의 실제 그림 영역(object-fit: contain)
    const r = video.getBoundingClientRect(), w = wrap.getBoundingClientRect();
    const k = Math.min(r.width / 1280, r.height / 720);
    return {k, ox: r.left - w.left + (r.width - 1280 * k) / 2, oy: r.top - w.top + (r.height - 720 * k) / 2, w: r.width, h: r.height};
  }
  const frameNow = () => Math.round((video.currentTime || 0) * FPS);

  let notified = null, pressAt = 0;
  // ?measure=1일 때만: 개발용 측정 기록(콘솔 + 화면 구석). 제품 화면에는 보이지 않는다(설계 4.3)
  const measuring = () => new URLSearchParams(location.search).get('measure') === '1', measured = [];
  function logMeasure(fix) {
    const kind = fix.position ? '번호+포지션' : fix.number != null ? '번호만' : '그 밖';
    measured.push({ms: fix.ms, kind}); console.info('[#34 fix ms]', fix.ms, kind);
    let box = document.getElementById('pl-measure');
    if (!box) { box = el('output', {id: 'pl-measure', class: 'pl-measure', 'aria-live': 'off'}); document.body.append(box); }
    const med = k => {
      const a = measured.filter(m => m.kind === k).map(m => m.ms).sort((x, y) => x - y);
      return a.length ? `${k} ${a.length}회 중앙값 ${(a[(a.length - 1) >> 1] + a[a.length >> 1]) / 2000}초` : '';
    };
    box.textContent = `보정 시간(측정) · 마지막 ${(fix.ms / 1000).toFixed(2)}초 · ${['번호만', '번호+포지션'].map(med).filter(Boolean).join(' · ')}`;
    window.__fixMeasure = measured;
  }
  function render(force = false) {
    try { return render0(force); } finally { if (selected !== notified) { notified = selected; onSelect?.(selected); } }   // 작전판 표식 선택 표시를 따라 바꾼다
  }
  function render0(force = false) {
    const q = getQuarter(), mode = getMode();
    const visible = (on || !!picker) && mode !== 'tactics';   // #26: 코치 지시를 그리는 동안(picker)은 실험 설정과 상관없이 링을 보인다
    layer.hidden = !visible;
    if (panelEl) panelEl.hidden = !on;
    if (!visible) { svg.replaceChildren(); hits.replaceChildren(); hitEls.clear(); return; }
    if (q !== lastQ) {   // #34 결함 ②: 쿼터가 바뀌면 보정 창을 닫고(입력 버림) 선택을 푼다. 추적 키는 쿼터마다 다시 매겨진다
      const had = lastQ !== null; lastQ = q;
      if (had) { closeChooser(); if (popover) { popover.remove(); popover = null; } selected = null; }
    }
    const ix = data(q), f = frameNow(), B = box();
    const showRef = !!getShowRef(), bd = targets.ball ? ballData(q) : null;
    const key = `${q}|${f}|${selected}|${JSON.stringify(filt)}|${boxes}|${labels}|${peek}|${B.w}x${B.h}|${(getFixes(q) || []).length}|${!!ix}|${targets.players}|${targets.ball}|${showRef}|${!!bd}`;
    if (!force && key === lastKey) return;
    lastKey = key;
    svg.setAttribute('width', B.w); svg.setAttribute('height', B.h); svg.replaceChildren();
    for (const c of hits.querySelectorAll('.pl-cap')) c.remove();
    const alive = new Set();
    if (!ix) { renderPanel([], q, f); return; }
    const fixes = getFixes(q) || [], ours = getTeams()?.ours || null, colors = {...TEAM_COLOR, ...(getTeams()?.colors || {})};
    const h = hAt(ix, f), sus = susAt(ix, f);
    const P = (x, y) => [B.ox + x * B.k, B.oy + y * B.k];
    const people = playersAt(ix, f).map(p => ({...p, id: identityAt(p.t, f, fixes)}));
    const want = p => p.t.key === selected || (p.id.team === 'other' ? showRef : targets.players);   // #44 2회차: 심판·기타는 체크를 켰을 때만(기본 숨김)
    const shown = people.filter(p => want(p) && passFilter(p.id, filt, ours, p.t.key === selected));
    const sc = labelScale(1280 * B.k);
    const sel = shown.find(p => p.t.key === selected) || null;
    if (selected && !people.some(p => p.t.key === selected)) {
      const t = ix.tracks.find(x => x.key === selected);
      if (t && f > t.end) {
        notice(`선택한 선수의 추적이 ${fmt(t.end)}에 끊겼습니다.`);
        selected = null;
      }
    }
    const g = (cls) => { const e = el('g', {class: cls}, NS); svg.append(e); return e; };
    const gTrail = g('pl-trail'), gDist = g('pl-dist'), gRing = g('pl-rings'), gBall = g('pl-ball'), gDir = g('pl-dir');
    // 선택: 3초 궤적·같은 팀 거리·이동 방향. 보정 의심 프레임에서도 그린다(영상 픽셀 발 접점이라 보정과 무관). 거리(m) 글자만 숨긴다
    const foot = s => P((s[1] + s[3]) / 2, s[4]);
    const ground = !!(h && !sus);
    if (sel) {
      const tr = ground ? trail(sel.t, f).map(([X, Y, fr]) => [...P(...applyH(h, X, Y)), fr])
        : sel.t.s.filter(r => r[0] <= f && r[0] >= f - 3 * FPS).map(r => [...foot(r), r[0]]);   // 픽셀 궤적(카메라 움직임 보정 없음)
      for (let k = 1; k < tr.length; k++) {
        const op = 0.2 + 0.8 * (1 - (f - tr[k][2]) / (3 * FPS));
        gTrail.append(el('line', {x1: tr[k - 1][0], y1: tr[k - 1][1], x2: tr[k][0], y2: tr[k][1], stroke: SEL, 'stroke-width': 2, opacity: op.toFixed(2)}, NS));
        if (tr[k][2] % 12 === 0 || k === tr.length - 1) gTrail.append(el('circle', {cx: tr[k][0], cy: tr[k][1], r: 2.5, fill: SEL, opacity: op.toFixed(2)}, NS));
      }
      let a = null, b = null;
      const v = ground ? velocity(sel.t, f) : null;
      if (v && sel.s[8] != null) { a = P(...applyH(h, sel.s[8], sel.s[9])); b = P(...applyH(h, sel.s[8] + v.vx * 0.5, sel.s[9] + v.vy * 0.5)); }
      else if (!ground) {   // 픽셀 이동(0.5초 전 발 접점 → 지금), 짧으면 숨김
        const s0 = sampleAt(sel.t, f - 12);
        if (s0) { const p0 = foot(s0), p1 = foot(sel.s); if (Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= 6) { a = p1; b = [p1[0] + (p1[0] - p0[0]), p1[1] + (p1[1] - p0[1])]; } }
      }
      if (a && b) {
        const ang = Math.atan2(b[1] - a[1], b[0] - a[0]), L = 8;
        gDir.append(el('line', {x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: SEL, 'stroke-width': 2}, NS));
        gDir.append(el('polygon',
            {points: `${b[0]},${b[1]} ${b[0] - L * Math.cos(ang - 0.45)},${b[1] - L * Math.sin(ang - 0.45)} ${b[0] - L * Math.cos(ang + 0.45)},${b[1] - L * Math.sin(ang + 0.45)}`,
             fill: SEL}, NS));
      }
    }
    if (sel) {   // 같은 팀 가장 가까운 3명(390은 1명). 판 좌표가 있으면 m로, 없거나 보정 의심이면 영상 픽셀 거리로 고르고 m 글자는 숨긴다
      const metric = !sus && sel.s[6] != null;
      const mates = people.filter(p => p !== sel && p.id.team === sel.id.team && (p.id.team === 'team1' || p.id.team === 'team2'))
        .map(p => ({p, d: metric && p.s[6] != null ? Math.hypot(p.s[6] - sel.s[6], p.s[7] - sel.s[7]) : null, px: Math.hypot(foot(p.s)[0] - foot(sel.s)[0], foot(p.s)[1] - foot(sel.s)[1])}))
        .sort((a, b) => (metric ? (a.d ?? 1e9) - (b.d ?? 1e9) : 0) || a.px - b.px).slice(0, B.w < 600 ? 1 : 3);
      const a = foot(sel.s);
      for (const {p, d} of mates) {
        const b = foot(p.s);
        gDist.append(el('line', {x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: '#fff', 'stroke-width': 1, 'stroke-dasharray': metric ? '4 4' : '2 6', opacity: 0.6}, NS));
        if (metric && d != null) { const t = el('text', {x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, class: 'pl-dist-label'}, NS); t.textContent = `${d.toFixed(1)} m`; gDist.append(t); }
      }
      if (!metric) { const t = el('text', {x: a[0], y: a[1] + 30, class: 'pl-uncertain'}, NS); t.textContent = '보정 불확실'; gDist.append(t); }
    }
    // 링·누를 자리·캡슐
    const narrow = B.w < 600, placed = [], cap = narrow ? 4 : 22;   // #34 N2: 390 이름표 6 → 4
    ringPts = [];
    const prio = p => (p.t.key === selected ? 0 : p.t.key === peek ? 0.5 : isLow(p.s, p.id) ? 1 : p.id.status === 'corrected' ? 2 : 3) * 1e4 - (p.s[4] - p.s[2]);
    const ordered = [...shown].sort((a, b) => prio(a) - prio(b));
    let capsShown = 0;
    // #44 번호 배지는 다른 선수의 몸 박스·링·누를 자리와 겹치지 않는 자리에만 단다(오른쪽 → 아래 → 왼쪽 → 숨김)
    const obst = people.map(p => {   // #44 2회차: 숨긴 심판·필터로 뺀 선수의 몸도 가리지 않는다(화면에는 사람이 있다)
      const [x0, y0] = P(p.s[1], p.s[2]), [x1, y1] = P(p.s[3], p.s[4]), rg = ringShape(p.s, h, sus);
      let rr;
      if (rg.kind === 'persp') {
        const q = rg.pts.map(([x, y]) => P(x, y));
        rr = [Math.min(...q.map(a => a[0])), Math.min(...q.map(a => a[1])), Math.max(...q.map(a => a[0])), Math.max(...q.map(a => a[1]))];
      }
      else { const [cx, cy] = P(rg.cx, rg.cy); rr = [cx - rg.rx * B.k, cy - rg.ry * B.k, cx + rg.rx * B.k, cy + rg.ry * B.k]; }
      const [, fy0] = P(rg.cx, rg.cy), hw = Math.max(24, x1 - x0), hh = Math.max(24, fy0 - y0), hx = (x0 + x1) / 2 - hw / 2;
      return {key: p.t.key, rects: [[x0, y0, x1, y1], rr, [hx, fy0 - hh, hx + hw, fy0 + 6]]};
    });
    const hitsOther = (key, r) => obst.some(o => o.key !== key && o.rects.some(b => r[0] < b[2] && b[0] < r[2] && r[1] < b[3] && b[1] < r[3]));
    for (const p of ordered) {
      const isSel = p.t.key === selected, low = isLow(p.s, p.id), dim = selected && !isSel;
      const col = isSel ? SEL : low ? LOW : (colors[p.id.team] || '#c9c9c9');
      const ring = ringShape(p.s, h, sus);
      const ref = p.id.team === 'other';
      const diamond = () => {
        const o = obst.find(x => x.key === p.t.key)?.rects[1], [cx, cy] = P(ring.cx, ring.cy), rx = o ? (o[2] - o[0]) / 2 : ring.rx * B.k, ry = o ? (o[3] - o[1]) / 2 : ring.ry * B.k;
        return `${cx},${cy - ry * 1.3} ${cx + rx * 1.15},${cy} ${cx},${cy + ry * 1.3} ${cx - rx * 1.15},${cy}`;
      };
      const shape = (stroke, sw, dash) => ref ? el('polygon', {points: diamond(), fill: 'none', stroke, 'stroke-width': sw, ...(dash ? {'stroke-dasharray': dash} : {})}, NS) : ring.kind === 'persp'
        ? el('polygon', {points: ring.pts.map(([x, y]) => P(x, y).join(',')).join(' '), fill: 'none', stroke, 'stroke-width': sw, ...(dash ? {'stroke-dasharray': dash} : {})}, NS)
        : el('ellipse',
            {cx: P(ring.cx, ring.cy)[0], cy: P(ring.cx, ring.cy)[1], rx: ring.rx * B.k, ry: ring.ry * B.k, fill: 'none', stroke, 'stroke-width': sw, ...(dash ? {'stroke-dasharray': dash} : {})},
             NS);
      const gr = el('g', {class: 'pl-ring' + (isSel ? ' sel' : '') + (low ? ' low' : '') + (ref ? ' ref' : ''), opacity: dim ? 0.2 : 1, 'data-key': p.t.key}, NS);
      gr.append(shape(DARK, sc.halo, null), shape(col, sc.ring, low || p.id.team === 'unknown' ? '4 3' : null));   // #44 2회차: 두께도 영상 크기에 비례
      if (isSel) {
        const o = shape(SEL, 1.5, null);
        o.setAttribute('transform', `translate(${P(ring.cx, ring.cy)[0]},${P(ring.cx, ring.cy)[1]}) scale(1.35) translate(${-P(ring.cx, ring.cy)[0]},${-P(ring.cx, ring.cy)[1]})`);
        gr.append(o);
      }
      if (boxes) {
        const [x0, y0] = P(p.s[1], p.s[2]), [x1, y1] = P(p.s[3], p.s[4]);
        gr.append(el('rect', {x: x0, y: y0, width: x1 - x0, height: y1 - y0, fill: 'none', stroke: col, 'stroke-width': 1, opacity: 0.5}, NS));
      }
      gRing.append(gr);
      const [fx, fy] = P(ring.cx, ring.cy);
      ringPts.push({key: p.t.key, x: fx, y: fy, p, f});
      if (low) { const t = el('text', {x: fx, y: P(0, p.s[2])[1] - 4, class: 'pl-low-badge', style: `font-size:${Math.max(10, 16 * sc.s).toFixed(1)}px`}, NS); t.textContent = '?'; gr.append(t); }
      // 누를 자리(초점·Enter·클릭): 링 둘레, 터치 44px
      let hb = hitEls.get(p.t.key);
      if (!hb) { hb = el('button', {type: 'button', class: 'pl-hit', 'data-key': p.t.key}); hitEls.set(p.t.key, hb); hits.append(hb); }
      hb.setAttribute('aria-label', ariaLabel(p, low)); alive.add(p.t.key);
      const [bx0, by0] = P(p.s[1], p.s[2]), [bx1] = P(p.s[3], 0);
      const hw = Math.max(24, bx1 - bx0), hh = Math.max(24, fy - by0);
      Object.assign(hb.style, {left: `${(bx0 + bx1) / 2 - hw / 2}px`, top: `${fy - hh}px`, width: `${hw}px`, height: `${hh + 6}px`, opacity: dim ? 0.2 : 1});
      hb.onclick = e => { e.stopPropagation(); activate(e, p, f); };
      // #44: 마우스를 올리거나 키보드 초점이 간 선수는 전체 캡슐(번호·포지션). 터치는 올림이 없어 탭 = 선택
      hb.onpointerenter = e => { if (e.pointerType === 'mouse') setPeek(p.t.key); };
      hb.onpointerleave = e => { if (e.pointerType === 'mouse' && peek === p.t.key) setPeek(null); };
      hb.onfocus = () => { if (hb.matches(':focus-visible')) setPeek(p.t.key); };
      hb.onblur = () => { if (peek === p.t.key) setPeek(null); };
      hb.onkeydown = e => {
        if (e.key === 'F2' && !picker) { e.preventDefault(); openFix(p, f); return; }
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {   // 선수 층 안에서는 방향키가 선수 초점 이동만 한다(전역 ±10초 아님)
          e.preventDefault(); e.stopPropagation();
          const all = [...hits.querySelectorAll('.pl-hit')].sort((a, b) => parseFloat(a.style.left) - parseFloat(b.style.left));
          const k = all.indexOf(hb), n = all[(k + (e.key === 'ArrowRight' ? 1 : -1) + all.length) % all.length];
          n?.focus();
        }
      };
      // 캡슐(발밑 4px, 아래 끝·기본 컨트롤 띠면 머리 위, 겹치면 반대쪽, 그래도 겹치면 숨김)
      if (capsShown >= cap && !isSel && p.t.key !== peek) continue;
      // #44 '번호만'(기본): 선택·올림·초점 선수만 전체 캡슐, 나머지는 번호가 있을 때만 12px 배지(링 오른쪽 옆 → 링 바로 아래 → 숨김)
      const full = labels === 'all' || isSel || p.t.key === peek;
      const badge = full || !sc.badgeOn ? null : badgeText(p.id);   // #44 영상 너비 900 px 미만이면 배지를 숨긴다(링·선택·올림은 그대로)
      if (!full && !badge) continue;
      const txt = badge || capsuleText(p.id), fs = badge ? sc.badgeFont : sc.capFont, k = fs / (badge ? 12 : 16), hgt = Math.round((badge ? 16 : 22) * k);
      const w = (!badge ? 12 + txt.length * 10 : narrow ? 4 + txt.replace(/≈/g, '').length * 7.2 + (txt.includes('≈') ? 5 : 0) : 8 + txt.length * 7.5) * k;   // #44 2회차: 글자·여백을 영상 크기에 비례(390은 여백·테두리를 줄이고 ≈는 작게)
      if (narrow && txt === '?' && !isSel) continue;   // #34 N2: 390은 정보 없는 '?' 이름표를 그리지 않는다(링·누르기는 그대로)
      const band = B.oy + 720 * B.k - 44;   // 영상 기본 컨트롤 띠(층이 잘라 내는 곳)
      let spots;
      if (badge) {
        const xs = ring.kind === 'persp' ? ring.pts.map(([x, y]) => P(x, y)) : null;
        const rx = xs ? Math.max(...xs.map(q => q[0])) - fx : ring.rx * B.k, ry = xs ? Math.max(...xs.map(q => q[1])) - fy : ring.ry * B.k;
        const lx = xs ? fx - Math.min(...xs.map(q => q[0])) : rx;
        spots = [[fx + rx + 2, fy - hgt / 2], [fx - w / 2, fy + ry + 2], [fx - lx - 2 - w, fy - hgt / 2]];   // 둘 다 안 되면 숨긴다(링은 남음). 머리 위는 링에서 멀어 누구 번호인지 흐려지므로 쓰지 않는다
      } else {
        spots = [[fx - w / 2, fy + 4], [fx - w / 2, P(0, p.s[2])[1] - hgt - 4]];
        if (fy + 4 + hgt > band) spots.reverse();
      }
      const free = r => r[1] + hgt <= band && placed.every(o => r[0] + w <= o[0] || o[0] + o[2] <= r[0] || r[1] + hgt <= o[1] || o[1] + o[3] <= r[1])
        && (!badge || (r[0] >= B.ox && r[0] + w <= B.ox + 1280 * B.k && r[1] >= B.oy && !hitsOther(p.t.key, [r[0], r[1], r[0] + w, r[1] + hgt])));
      const at = spots.find(free);
      if (!at) continue;
      placed.push([at[0], at[1], w, hgt]); capsShown++;
      const c = el('span',
          {class: `pl-cap st-${p.id.status} team-${p.id.team}${isSel ? ' sel' : ''}${badge ? ' pl-badge' : ''}${!badge && !isSel && labels !== 'all' ? ' peek' : ''}`,
           'aria-hidden': 'true', 'data-key': p.t.key});
      if (badge && narrow && txt.includes('≈')) { c.classList.add('narrow'); c.append(txt.replace(/≈/g, '')); const a = el('span', {class: 'pl-approx'}); a.textContent = '≈'; c.append(a); }
      else { if (badge && narrow) c.classList.add('narrow'); c.textContent = txt; }
      Object.assign(c.style,
          {left: `${at[0]}px`, top: `${at[1]}px`, opacity: dim ? 0.2 : 1, fontSize: `${fs.toFixed(1)}px`, height: `${hgt}px`, lineHeight: `${Math.round(hgt - 2 * k)}px`,
           padding: `0 ${((badge ? (narrow ? 1 : 3) : 6) * k).toFixed(1)}px`, borderRadius: `${hgt / 2}px`});
      hits.append(c);
    }
    // #44 2회차 공(기본 끔): #22 공 추적. 실측 = 실선, 추정 = 점선, 위치 불명 = 그리지 않음. #39 기준 튄 점(앞뒤 40 m/s 넘게 떨어짐)은 흐리게
    window.__plBall = null;
    if (targets.ball && bd && h) {
      const b = trackBallAt(bd.ix, f), px = ballPixel(b, h, bd.ym, bd.shift);
      if (px) {
        const [bx, by] = P(px[0], px[1]), r = Math.max(6, 11 * B.k), jump = ballJump(bd.ix, f), est = b.conf === 'est';
        const op = jump ? 0.35 : b.conf === 'low' ? 0.6 : 1;
        const gb = el('g', {class: 'pl-ball-mark' + (est ? ' est' : '') + (jump ? ' jump' : ''), opacity: op}, NS);
        gb.append(el('circle', {cx: bx, cy: by, r, fill: 'none', stroke: DARK, 'stroke-width': sc.halo}, NS),
            el('circle', {cx: bx, cy: by, r, fill: 'none', stroke: '#00d4ff', 'stroke-width': sc.ring, ...(est ? {'stroke-dasharray': '3 3'} : {})}, NS));
        gBall.append(gb);
        window.__plBall = {f, conf: b.conf, jump, x: +px[0].toFixed(1), y: +px[1].toFixed(1)};
      }
    }
    for (const [k, b] of hitEls) if (!alive.has(k)) { if (document.activeElement === b) b.blur(); b.remove(); hitEls.delete(k); if (peek === k) peek = null; }
    renderPanel(shown, q, f, ours);
  }

  // #34 결함 ①: 누른 점에서 가장 가까운 링 중심을 고른다. 거리 차가 작은 후보가 여럿이면 작은 선택지를 보인다. 키보드(Enter)는 그 단추의 선수
  function setPeek(k) { if (peek !== k) { peek = k; render(true); } }
  function activate(e, p, f) {
    closeChooser();
    let target = p;
    if (e.detail !== 0 && ringPts.length) {
      const w = wrap.getBoundingClientRect(), x = e.clientX - w.left, y = e.clientY - w.top;
      const r = pickRing(ringPts, x, y, matchMedia('(pointer:coarse)').matches ? 44 : 32, 10);
      if (r.ambiguous.length) { openChooser(r.ambiguous.map(k => ringPts.find(c => c.key === k)), x, y); return; }
      if (r.pick) target = ringPts.find(c => c.key === r.pick).p;
    }
    choose(target, f);
  }
  function choose(p, f) {
    if (picker) { picker(p, f); return; }   // #26 그리기·이어 붙이기: 링 누름은 보정 창 대신 그 선수를 고른다
    if (selected !== p.t.key) { selected = p.t.key; render(true); }
    openFix(p, f);
  }
  function openChooser(cands, x, y) {
    chooser = el('div', {class: 'pl-chooser', role: 'menu', 'aria-label': `이 자리 선수 ${cands.length}명`});
    for (const c of cands) {
      const b = el('button', {type: 'button', role: 'menuitem'});
      const team = {team1: '롤롤FC', team2: '상대', gk: 'GK 후보', other: '기타'}[c.p.id.team] || '팀 불명';
      b.textContent = `${capsuleText(c.p.id)} · ${team} · 추적 ${c.key}`;
      b.onclick = ev => { ev.stopPropagation(); closeChooser(); choose(c.p, c.f); };
      chooser.append(b);
    }
    chooser.onkeydown = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeChooser(); } };
    const B = box();
    Object.assign(chooser.style, {left: `${Math.min(B.w - 230, Math.max(4, x + 8))}px`, top: `${Math.min(B.h - 40 * cands.length - 10, Math.max(4, y - 20))}px`});
    wrap.append(chooser); chooser.querySelector('button').focus();
  }
  function closeChooser() { if (chooser) { chooser.remove(); chooser = null; } }

  function ariaLabel(p, low) {
    const st = {estimated: '추정', corrected: '수정', unconfirmed: '미확정'}[p.id.status] || '미확정';
    const team = {team1: '롤롤FC', team2: '상대', gk: '골키퍼 후보', other: '기타', unknown: '팀 불명', split: '팀 불명'}[p.id.team] || '팀 불명';
    return `${capsuleText(p.id)} ${team} ${st}${low ? ', 확인 필요(가림·경합)' : ''}, 추적 ${p.t.key}`;
  }

  // 오른쪽 '선수' 칸: 필터·명단 안내·상세·지금 화면 선수 목록(쿼터 전체 추적을 목록으로 만들지 않는다)
  function renderPanel(shown, q, f, ours) {
    if (!panelEl) return;
    const list = panelEl.querySelector('.pl-list'), detail = panelEl.querySelector('.pl-detail'), count = panelEl.querySelector('.pl-count');
    if (count) count.textContent = String(shown.length);
    for (const b of panelEl.querySelectorAll('[data-pos]')) b.setAttribute('aria-pressed', String(b.dataset.pos === filt.pos));
    for (const b of panelEl.querySelectorAll('[data-side]')) b.setAttribute('aria-pressed', String(!!filt[b.dataset.side]));
    for (const b of panelEl.querySelectorAll('[data-labels]')) b.setAttribute('aria-pressed', String(b.dataset.labels === labels));
    const rows = [...shown].sort((a, b) => (homeAway(a.id.team, ours) === 'home' ? 0 : 1) - (homeAway(b.id.team, ours) === 'home' ? 0 : 1) || (a.id.number ?? 999) - (b.id.number ?? 999));
    list.replaceChildren(...rows.map(p => {
      const b = el('button', {type: 'button', class: 'pl-row' + (p.t.key === selected ? ' sel' : ''), 'data-key': p.t.key});
      const ha = homeAway(p.id.team, ours);
      b.textContent = `${capsuleText(p.id)} · ${ha === 'home' ? '홈' : ha === 'away' ? '원정' : '팀 불명'} · ${{estimated: '추정', corrected: '수정'}[p.id.status] || '미확정'}${isLow(p.s, p.id) ? ' · 확인 필요' : ''}`;
      b.onclick = () => { selected = selected === p.t.key ? null : p.t.key; render(true); };
      return b;
    }));
    const sel = shown.find(p => p.t.key === selected);
    if (detail) detail.textContent = sel ? `${capsuleText(sel.id)} · ${({team1: '롤롤FC', team2: '상대'})[sel.id.team] || '팀: 자동 추정 불명'} · ${{estimated: '추정', corrected: '수정(사람)'}[sel.id.status] || '미확정'} · 번호 출처: ${sel.id.numberSource === 'user' ? '사람 보정' : sel.id.numberSource === 'ocr' ? `영상 판독 추정(사람 확인 표본 10개뿐${sel.id.numberConf != null ? `, 판독 일치 ${Math.round(sel.id.numberConf * 100)}%` : ''})` : '없음'} · 포지션 출처: ${sel.id.positionSource === 'user' ? '사람 보정' : sel.id.positionSource === 'observed' ? `관측 추정(정확도 미검증${sel.id.positionConf != null ? `, 일치 ${Math.round(sel.id.positionConf * 100)}%` : ''})` : '없음'} · 추적 ${sel.t.key} (${fmt(sel.t.start)}–${fmt(sel.t.end)}) · 시선: 자료 없음` : '선수를 영상이나 목록에서 고르세요.';
  }

  // C 보정 팝오버(링 클릭 → 영상 정지 → 번호 입력 → Enter)
  function openFix(p, f) {
    closeFix(false);
    const opened = pressAt && performance.now() - pressAt < 10000 ? pressAt : performance.now(); pressAt = 0;
    performance.mark('fix-open', {startTime: opened});
    const openQ = getQuarter();   // #34 결함 ②: 창을 연 쿼터에만 저장한다
    const wasPlaying = !video.paused; video.pause();
    const t = p.t, cur = p.id;
    const pop = el('form', {class: 'pl-pop', role: 'dialog', 'aria-label': `추적 ${t.key} 신원 고치기`});
    const range = fwd => {
      const r = fixRange(t, f, fwd);
      const len = (r.toFrame - r.fromFrame) / FPS;
      return `적용 범위: ${fmt(r.fromFrame)} → ${fmt(r.toFrame)} (${fwd ? `이 추적이 끝나는 시각, ${len.toFixed(1)}초` : '이 프레임만'})${fwd && len < 3 ? ' · 이 추적은 곧 끝납니다' : ''}`;
    };
    pop.innerHTML = `<p class="pl-pop-h">추적 ${t.key} · 현재 ${capsuleText(cur)} (${{estimated: '추정', corrected: '수정'}[cur.status] || '미확정'})</p>
      <label>번호 <input name="num" inputmode="numeric" pattern="[0-9]{1,2}" maxlength="2" value="${cur.number ?? ''}" aria-label="등번호 0–99"></label>
      <fieldset class="pl-team"><legend>팀</legend><label><input type="radio" name="team" value="home">홈</label><label><input type="radio" name="team" value="away">원정</label></fieldset>
      <fieldset class="pl-pos"><legend>포지션</legend>${['GK', 'DF', 'MF', 'FW'].map(x => `<label><input type="radio" name="pos" value="${x}">${x}</label>`).join('')}
        <select name="detail" aria-label="세부 포지션">${POS_DETAIL.map(x => `<option value="${x}">${x || '세부'}</option>`).join('')}</select></fieldset>
      <label class="pl-fwd"><input type="checkbox" name="fwd" checked> 이후 프레임 일괄 적용</label>
      <p class="pl-range" aria-live="polite">${range(true)}</p>
      <p class="pl-err" role="alert"></p>
      <div class="pl-pop-b"><button type="button" name="cancel">취소 (Esc)</button><button type="submit" class="primary">적용 (Enter)</button></div>`;
    const ha = homeAway(cur.team, getTeams()?.ours || null);
    if (ha) pop.querySelector(`input[name=team][value=${ha}]`).checked = true;
    // #34 관측 추정(≈) 포지션은 미리 고르지 않는다(고르면 그때 사람 보정). 사람 보정 포지션만 미리 고르고, 바꾸지 않으면 다시 적지 않는다.
    const estPos = cur.position && cur.positionSource === 'observed';
    if (cur.position && !estPos) {
      const g = POS_GROUPS[cur.position] || cur.position;
      const r = pop.querySelector(`input[name=pos][value=${g}]`);
      if (r) r.checked = true;
      if (POS_DETAIL.includes(cur.position)) pop.querySelector('select').value = cur.position;
    }
    if (estPos) {
      const lg = pop.querySelector('.pl-pos legend');
      lg.textContent = `포지션 (${cur.position}≈)`;
      lg.title = `지금 ${cur.position}≈는 자동 추정입니다. 고르면 사람 보정으로 저장합니다.`;
    } // 390 시트(최대 280px)가 길어지지 않게 짧게
    const posAtOpen = () => pop.querySelector('select').value || pop.querySelector('input[name=pos]:checked')?.value || null;
    const pos0 = posAtOpen();
    pop.querySelector('[name=fwd]').onchange = e => { pop.querySelector('.pl-range').textContent = range(e.target.checked); };
    pop.querySelector('[name=cancel]').onclick = () => closeFix(wasPlaying);
    pop.onkeydown = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeFix(wasPlaying); } };
    pop.onsubmit = e => {
      e.preventDefault();
      const raw = pop.querySelector('[name=num]').value.trim(), err = pop.querySelector('.pl-err');
      if (raw !== '' && !/^\d{1,2}$/.test(raw)) { err.textContent = '등번호는 0–99 숫자입니다.'; return; }
      const team = pop.querySelector('input[name=team]:checked')?.value, ours = getTeams()?.ours || 'team1';
      const det = pop.querySelector('select').value, grp = pop.querySelector('input[name=pos]:checked')?.value;
      const built = buildFix({openQuarter: openQ, currentQuarter: getQuarter(), trackKey: t.key, trackEnd: t.end, frame: f, forward: pop.querySelector('[name=fwd]').checked,
        number: raw === '' ? null : Number(raw), position: (det || grp || null) === pos0 ? null : (det || grp || null),   // 포지션도 바꿨을 때만 적는다
        team: team && team !== ha ? (team === 'home' ? ours : (ours === 'team1' ? 'team2' : 'team1')) : null, at: Date.now()});   // 팀은 바꿨을 때만 적는다
      if (built.error === 'quarter_changed') { notice('쿼터가 바뀌어 이 보정은 저장하지 않았습니다.', true); closeFix(false); return; }
      if (built.error) { err.textContent = built.error === 'empty' ? '번호·팀·포지션 가운데 하나는 넣어 주세요.' : '등번호는 0–99 숫자입니다.'; return; }
      const fix = built.fix, r = {fromFrame: fix.fromFrame, toFrame: fix.toFrame};
      performance.mark('fix-commit');
      try { fix.ms = Math.round(performance.measure('fix', 'fix-open', 'fix-commit').duration); } catch { /* 측정 실패는 무시 */ }
      addFix(openQ, fix);
      notice(`${capsuleText({...cur, number: fix.number ?? cur.number, position: fix.position ?? cur.position, status: 'corrected'})}로 고침 · ${fmt(r.fromFrame)}–${fmt(r.toFrame)} · 실행취소로 되돌릴 수 있습니다.`);
      if (measuring()) logMeasure(fix);
      closeFix(wasPlaying);
    };
    popover = pop; wrap.append(pop);
    const B = box(), [fx, fy] = [B.ox + (p.s[1] + p.s[3]) / 2 * B.k, B.oy + p.s[4] * B.k];
    if (B.w >= 600) Object.assign(pop.style, {left: `${Math.min(B.w - 280, Math.max(4, fx + 16))}px`, top: `${Math.max(4, Math.min(B.h - pop.offsetHeight - 50, fy - 120))}px`});
    else pop.classList.add('sheet');
    { const n = pop.querySelector('[name=num]'); n.focus(); n.select(); }   // 이미 번호가 있으면 덮어쓰게(이어 붙어 77이 되지 않게)
  }
  function closeFix(resume) {
    if (popover) { popover.remove(); popover = null; render(true); if (resume) video.play().catch(() => {}); }
  }

  // 필터·켜기
  panelEl?.addEventListener('click', e => {
    const b = e.target.closest('[data-pos],[data-side],[data-labels]'); if (!b) return;
    if (b.dataset.labels) { labels = b.dataset.labels === 'all' ? 'all' : 'num'; try { localStorage.setItem(LABELS_KEY, labels); } catch { /* 기억 못 해도 이번 화면에는 적용 */ } }
    else if (b.dataset.pos) filt.pos = b.dataset.pos;
    else { const s = b.dataset.side, other = s === 'home' ? 'away' : 'home'; if (filt[s] && !filt[other]) return; filt[s] = !filt[s]; }   // 둘 다 끄지는 못한다
    render(true);
  });
  toggleEl?.addEventListener('change', () => { on = toggleEl.checked; if (!on) { closeFix(false); selected = null; peek = null; } render(true); });
  boxEl?.addEventListener('change', () => { boxes = boxEl.checked; render(true); });
  const saveTargets = () => { try { localStorage.setItem(TARGETS_KEY, JSON.stringify(targets)); } catch { /* 기억 못 해도 이번 화면에는 적용 */ } render(true); };
  playersEl?.addEventListener('change', () => { targets.players = playersEl.checked; saveTargets(); });
  ballEl?.addEventListener('change', () => { targets.ball = ballEl.checked; saveTargets(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && on && !popover && !chooser && selected) { selected = null; render(true); } });
  document.addEventListener('pointerdown', e => { if (chooser && !chooser.contains(e.target)) closeChooser(); }, true);
  // #34 2초 측정(설계 4.3): 링을 누른 순간(pointerdown, 키보드는 Enter·F2 keydown)부터 보정 저장까지. 선택지를 거치면 그 시간도 포함한다
  hits.addEventListener('pointerdown', e => { if (e.target.closest('.pl-hit')) pressAt = performance.now(); }, true);
  hits.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === 'F2') && e.target.closest('.pl-hit')) pressAt = performance.now(); }, true);
  function tick() { render(); video.requestVideoFrameCallback(tick); }
  video.requestVideoFrameCallback?.(tick);
  video.addEventListener('seeked', () => render(true));
  video.addEventListener('timeupdate', () => { if (video.paused) render(); });
  new ResizeObserver(() => render(true)).observe(wrap);
  return {refresh: () => render(true), targets: () => ({...targets, ref: !!getShowRef()}), select: k => { selected = k; render(true); }, get selected() { return selected; },
    // #26 코치 지시: 그리는 동안 링 빌려 쓰기(fn(p, f) 또는 null), 자료·링 중심 공유
    setPicker: fn => { picker = fn; if (fn) { closeFix(false); closeChooser(); } render(true); }, data: q => data(q), ringPoints: () => ringPts, box};
}
