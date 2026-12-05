// #37 경기 대시보드 시안 1 (product.ux). 비교용 시안이며 기존 앱 파일은 바꾸지 않는다.
// 자료는 읽기만 한다: /api/videos, /app/auto-v5/{balltrack,players,speed}-qN.json, 기존 앱이 이 브라우저에 저장한 프로젝트(localStorage).
// 프로젝트·정답·명단에 쓰지 않는다. 외부 요청 없음.
const $ = id => document.getElementById(id);
const KEY = 'lollolfc-local-mvp-v1';
const FPS = 25, BASE = '/app/auto-v5/';
const TEAM_NAME = {team1: '롤롤FC', team2: '상대', gk: '골키퍼 후보', other: '심판·기타', unknown: '팀 불명', split: '팀 불명'};
const TEAM_ORDER = {team1: 0, team2: 1, gk: 2, unknown: 3, split: 3, other: 4};
const RANGE_COLORS = ['#5B8CFF', '#B084FF', '#5CC46A', '#FF8C42', '#E5484D', '#C08457'];
const video = $('video');
const S = {videos: [], q: 1, ball: {}, players: {}, speed: {}, project: null, teamFilter: 'all', sceneFilter: 'all', sel: null, expBall: false};

// ---------- 공통 ----------
const fmt = s => { s = Math.max(0, s || 0); const m = Math.floor(s / 60), r = Math.floor(s % 60); return `${Math.floor(s)}초(${m}분 ${r}초)`; };
const mmss = s => { s = Math.max(0, s || 0); return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`; };
const pct = (a, b) => b ? Math.round(a / b * 100) : 0;
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  } for (const k of kids) e.append(k);
  return e;
};
const NS = 'http://www.w3.org/2000/svg';
const sv = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
const getJSON = url => fetch(url).then(r => r.ok ? r.json() : null).catch(() => null);
const dur = q => S.videos.find(v => v.quarter === q)?.duration || 0;

function readProject() {
  try { const raw = localStorage.getItem(KEY); const p = raw ? JSON.parse(raw)?.project : null; return p && typeof p === 'object' && p.quarters ? p : null; } catch { return null; }
}
const qdata = q => S.project?.quarters?.[q] || {};
const scenes = q => (Array.isArray(qdata(q).scenes) ? qdata(q).scenes : []).filter(s => Number.isFinite(s?.time));
const ranges = q => (Array.isArray(qdata(q).ranges) ? qdata(q).ranges : []).filter(r => Number.isFinite(r?.a) && Number.isFinite(r?.b));
const fixes = q => Array.isArray(qdata(q).identityFixes) ? qdata(q).identityFixes : [];

// ---------- 공 추적 요약 ----------
function ballSummary(doc) {
  if (!doc?.rows) return null;
  const n = [0, 0, 0]; const runs = []; let start = null, last = null;
  for (const r of doc.rows) {
    n[r[1]]++;
    if (r[1] === 2) { if (start === null) start = r[0]; last = r[0]; }
    else if (start !== null) { if (last - start >= 10 * FPS) runs.push([start / FPS, (last + 5) / FPS]); start = null; }
  }
  if (start !== null && last - start >= 10 * FPS) runs.push([start / FPS, (last + 5) / FPS]);
  const total = n[0] + n[1] + n[2];
  return {obs: n[0], est: n[1], unk: n[2], total, runs, rows: doc.rows};
}
const stackEl = b => {
  const d = el('div', {class: 'stack', role: 'img', 'aria-label': b ? `실측 ${pct(b.obs, b.total)}%, 추정 ${pct(b.est, b.total)}%, 불명 ${pct(b.unk, b.total)}%` : '자료 없음'});
  if (b) for (const [c, v] of [['s-obs', b.obs], ['s-est', b.est], ['s-unk', b.unk]]) {
    const i = el('i', {class: c});
    i.style.width = (v / b.total * 100) + '%';
    d.append(i);
  } return d;
};

// ---------- 선수 자료 ----------
function indexPlayers(doc) {
  if (!doc?.tracks) return null;
  const sus = new Set(doc.sus_frames || []);
  const tracks = doc.tracks.map(t => ({...t, id: t.key})).sort((a, b) => a.start - b.start);
  return {tracks, sus};
}
function sampleAt(t, f) {
  const s = t.s; let lo = 0, hi = s.length - 1;
  if (!s.length || f < s[0][0] - 5 || f > s[hi][0] + 5) return null;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (s[m][0] <= f) lo = m; else hi = m - 1; }
  const r = s[lo]; if (Math.abs(r[0] - f) > 10 || r[6] == null || r[7] == null) return null;
  return r;
}
function onScreen(q, f) {
  const P = S.players[q]; if (!P) return [];
  const out = [];
  for (const t of P.tracks) { if (t.start > f) break; if (t.end < f) continue; const r = sampleAt(t, f); if (r) out.push({t, r, sus: P.sus.has(r[0])}); }
  return out;
}
// 경기장 좌표(원점 = 오른쪽 골 중앙, X = 경기장 쪽, Y = 카메라 쪽) → 미니맵(왼쪽 위 원점, 95×56)
const toMap = (X, Y) => [95 - X, 28 + Y];
// 판 위치를 말로: 가로 3칸(왼쪽 골 쪽/가운데/오른쪽 골 쪽) × 세로 3칸(먼 쪽/가운데/카메라 쪽)
const zone = (X, Y) => `${X < 32 ? '오른쪽 골 쪽' : X > 63 ? '왼쪽 골 쪽' : '가운데'} · ${Y < -9 ? '먼 쪽' : Y > 9 ? '카메라 쪽' : '중앙'}`;

// ---------- 그리기 ----------
function renderQuarterTabs() {
  const nav = document.querySelector('.db-quarters'); nav.replaceChildren();
  for (const v of S.videos) nav.append(el('button', {type: 'button', role: 'tab', 'aria-selected': String(v.quarter === S.q), onclick: () => setQuarter(v.quarter)}, `${v.quarter}Q`));
}
function renderFlow() {
  const box = document.querySelector('.flow-table'); box.querySelectorAll('.flow-row:not(.flow-headrow)').forEach(r => r.remove());
  for (const v of S.videos) {
    const b = S.ball[v.quarter];
    const row = el('div', {class: 'flow-row' + (v.quarter === S.q ? ' cur' : ''), role: 'row'},
      el('span', {role: 'cell'}, `${v.quarter}Q`), el('span', {role: 'cell'}, mmss(v.duration)), el('span', {role: 'cell'}, String(scenes(v.quarter).length)),
          el('span', {role: 'cell'}, String(ranges(v.quarter).length)),
      el('span', {role: 'cell', class: 'cell-ball'}, b ? stackEl(b) : '자료 없음'));
    if (b) row.lastChild.append(el('span', {class: 'kpi-s'}, `실측 ${pct(b.obs, b.total)} · 추정 ${pct(b.est, b.total)} · 불명 ${pct(b.unk, b.total)}%`));
    box.append(row);
  }
}
function setKpi(id, v, s, extra) {
  const k = $(id);
  k.querySelector('.kpi-v').textContent = v;
  k.querySelector('.kpi-s').textContent = s;
  if (extra !== undefined) {
    const old = k.querySelector('.stack');
    if (old) old.replaceWith(extra);
  }
}
function renderKpis() {
  const q = S.q, sc = scenes(q).length, rg = ranges(q).length;
  setKpi('kpi-scenes', `장면 ${sc} · 구간 ${rg}`,
      S.project ? `경기 전체 장면 ${S.videos.reduce((a, v) => a + scenes(v.quarter).length, 0)} · 구간 ${S.videos.reduce((a, v) => a + ranges(v.quarter).length, 0)}` : '저장한 자료 없음(기존 앱에서 만들면 보입니다)');
  const b = S.ball[q];
  setKpi('kpi-ball', b ? `실측 ${pct(b.obs, b.total)}%` : '자료 없음', b ? `추정 ${pct(b.est, b.total)}% · 불명 ${pct(b.unk, b.total)}% · 10초 이상 불명 ${b.runs.length}곳` : '', stackEl(b));
  const P = S.players[q];
  if (P === undefined) setKpi('kpi-id', '—', '불러오는 중');
  else if (!P) setKpi('kpi-id', '자료 없음', '');
  else {
    const n = P.tracks.length, num = P.tracks.filter(t => t.number != null).length, pos = P.tracks.filter(t => t.position).length, fx = fixes(q).length;
    setKpi('kpi-id', `번호 확인 ${num}`, `추적 ${n.toLocaleString()}개 중 번호 미확정 ${pct(n - num, n)}% · 포지션 추정 ${pct(pos, n)}% · 사람 수정 ${fx}건`);
  }
  const sp = S.speed[q];
  if (sp === undefined) setKpi('kpi-move', '—', '불러오는 중');
  else if (!sp?.team_totals) setKpi('kpi-move', '자료 없음', '');
  else {
    const T = sp.team_totals, km = t => ((T[t]?.clean?.distance_m || 0) / 1000).toFixed(1);
    setKpi('kpi-move', `롤롤 ${km('team1')} · 상대 ${km('team2')} km`, `보정 유효 구간 합 · 끊긴 추적은 따로 셈 · 평균 ${T.team1?.clean?.near_mean_kmh ?? '—'} · ${T.team2?.clean?.near_mean_kmh ?? '—'} km/h`);
  }
}

// 타임라인
function renderTimeline() {
  const svg = $('tl-svg'), W = $('tl-bar').clientWidth || 1, D = dur(S.q) || 1, x = t => t / D * W;
  svg.setAttribute('viewBox', `0 0 ${W} 44`); svg.replaceChildren();
  svg.append(sv('rect', {x: 0, y: 16, width: W, height: 6, rx: 3, fill: '#2b3c45'}));
  svg.append(sv('rect', {id: 'tl-played', x: 0, y: 16, width: x(video.currentTime || 0), height: 6, rx: 3, fill: '#81dacb'}));
  ranges(S.q).forEach((r, i) => svg.append(sv('rect', {x: x(Math.min(r.a, r.b)), y: 26, width: Math.max(6, x(Math.abs(r.b - r.a))), height: 8, rx: 2, fill: RANGE_COLORS[(r.color ?? i) % 6]})));
  if (S.expBall && S.ball[S.q]) for (const [a, b] of S.ball[S.q].runs) svg.append(sv('rect', {x: x(a), y: 36, width: Math.max(2, x(b - a)), height: 6, fill: 'url(#hatch)'}));
  const defs = sv('defs');
  const pat = sv('pattern', {id: 'hatch', width: 4, height: 6, patternUnits: 'userSpaceOnUse'});
  pat.append(sv('rect', {width: 2, height: 6, fill: '#8796a0'}));
  defs.append(pat);
  svg.prepend(defs);
  for (const s of scenes(S.q)) { const px = x(s.time); svg.append(sv('path', {d: `M${px - 5} 2H${px + 5}L${px} 12Z`, fill: '#81dacb', stroke: '#0f191f', 'stroke-width': 1})); }
  svg.append(sv('line', {id: 'tl-head', x1: x(video.currentTime || 0), x2: x(video.currentTime || 0), y1: 0, y2: 44, stroke: '#fff', 'stroke-width': 2}));
  const ax = $('tl-axis'); ax.replaceChildren(); const step = W < 500 ? 600 : 300;
  for (let t = 0; t <= D; t += step) { const sp = el('span', {}, mmss(t)); sp.style.left = x(t) + 'px'; ax.append(sp); }
  $('tl-bar').setAttribute('aria-valuemax', String(Math.round(D)));
}
function updateHead() {
  const W = $('tl-bar').clientWidth || 1, D = dur(S.q) || 1, px = (video.currentTime || 0) / D * W;
  $('tl-head')?.setAttribute('x1', px); $('tl-head')?.setAttribute('x2', px); $('tl-played')?.setAttribute('width', px);
  $('tl-bar').setAttribute('aria-valuenow', String(Math.round(video.currentTime || 0))); $('tl-bar').setAttribute('aria-valuetext', fmt(video.currentTime));
  $('clock').textContent = fmt(video.currentTime);
}
function seek(t) { video.currentTime = Math.max(0, Math.min(dur(S.q), t)); updateHead(); renderMap(); }

// 미니맵
function renderMap() {
  const f = Math.round((video.currentTime || 0) * FPS), dots = $('pitch-dots'), trail = $('pitch-trail'), ballG = $('pitch-ball');
  dots.replaceChildren(); trail.replaceChildren(); ballG.replaceChildren();
  const P = S.players[S.q];
  $('map-sub').textContent = P === undefined ? '불러오는 중' : P ? fmt(video.currentTime) : '자료 없음';
  const list = onScreen(S.q, f); S.visible = list;
  for (const {t, r, sus} of list) {
    const [mx, my] = toMap(r[6], r[7]), team = t.team || 'unknown', sel = S.sel === t.id;
    let shape;
    if (team === 'team2') shape = sv('rect', {x: mx - 1.1, y: my - 1.1, width: 2.2, height: 2.2});
    else if (team === 'gk' || team === 'other') shape = sv('path', {d: `M${mx} ${my - 1.4}L${mx + 1.4} ${my}L${mx} ${my + 1.4}L${mx - 1.4} ${my}Z`});
    else shape = sv('circle', {cx: mx, cy: my, r: 1.2});
    shape.setAttribute('class', `dot ${team}${sus ? ' sus' : ''}${sel ? ' sel' : ''}`); shape.dataset.key = t.id;
    shape.addEventListener('click', () => select(t.id));
    const title = sv('title'); title.textContent = `${TEAM_NAME[team] || team} · ${t.position || '포지션 —'} · 번호 미확정`; shape.append(title);
    dots.append(shape);
  }
  if (S.sel && P) {
    const t = P.tracks.find(x => x.id === S.sel);
    if (t) {
      const pts = t.s.filter(r => r[0] <= f && r[6] != null).map(r => toMap(r[6], r[7]).map(v => v.toFixed(2)).join(','));
      if (pts.length > 1) trail.append(sv('polyline', {class: 'trail', points: pts.join(' ')}));
    }
  }
  if (S.expBall && S.ball[S.q]) {
    const rows = S.ball[S.q].rows; let lo = 0, hi = rows.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (rows[m][0] <= f) lo = m; else hi = m - 1; }
    const r = rows[lo];
    if (r && Math.abs(r[0] - f) <= 5 && r[1] !== 2) {
      const [bx, by] = toMap(r[2], r[3]);
      ballG.append(sv('circle', {cx: bx, cy: by, r: .9, class: r[1] === 0 ? 'ball-obs' : 'ball-est'}));
    }
  }
  renderPlayerList();
}

// 선수 목록·요약
function renderPlayerList() {
  const ul = $('pl-list'); ul.replaceChildren();
  const P = S.players[S.q];
  const rows = (S.visible || []).filter(({t}) => S.teamFilter === 'all' || t.team === S.teamFilter)
    .sort((a, b) => (TEAM_ORDER[a.t.team] ?? 9) - (TEAM_ORDER[b.t.team] ?? 9) || (b.r[6] - a.r[6]));
  $('pl-count').textContent = P ? `지금 화면 ${rows.length}명 · 자동 추정` : (P === undefined ? '불러오는 중' : '자료 없음');
  if (P && !rows.length) ul.append(el('li', {class: 'empty'}, el('p', {class: 'empty'}, '이 시각에 보이는 선수가 없습니다(경기장 위치를 정하지 못한 시각일 수 있음).')));
  const hl = (id, on) => document.querySelector(`#pitch-dots [data-key="${CSS.escape(id)}"]`)?.classList.toggle('hl', on);
  for (const {t, r} of rows) {
    const team = t.team || 'unknown';
    const sh = el('i', {class: 'sh ' + (team === 'team1' || team === 'team2' || team === 'gk' ? team : 'unknown'), 'aria-hidden': 'true'});
    const seen = Math.max(0, (video.currentTime || 0) - t.start / FPS);
    ul.append(el('li', {},
        el('button', {type: 'button', 'aria-pressed': String(S.sel === t.id), onclick: () => select(t.id), onmouseenter: () => hl(t.id, true), onmouseleave: () => hl(t.id,
         false), onfocus: () => hl(t.id, true), onblur: () => hl(t.id, false)},
      sh, el('span', {class: 'nm'}, `${TEAM_NAME[team] || '팀 불명'} · 번호 ?`), el('span', {class: 'pos'}, t.position ? `${t.position}(추정)` : '포지션 —'),
      el('span', {class: 'zone'}, `${zone(r[6], r[7])} · ${Math.round(seen)}초째 보임`))));
  }
}
function select(id) { S.sel = S.sel === id ? null : id; renderMap(); renderDetail(); }
function renderDetail() {
  const box = $('pl-detail'); box.replaceChildren();
  const P = S.players[S.q], t = P?.tracks.find(x => x.id === S.sel);
  if (!t) { box.append(el('p', {class: 'empty'}, '목록이나 미니맵에서 선수를 고르면 요약이 보입니다.')); return; }
  const fx = fixes(S.q).filter(x => x.key === t.id).at(-1);
  const sp = S.speed[S.q]?.ids?.[t.id]?.clean;
  const dl = el('dl');
  const add = (k, v) => dl.append(el('dt', {}, k), el('dd', {}, v));
  add('팀', `${TEAM_NAME[t.team] || '팀 불명'} (자동 추정${t.team_conf != null ? ` · 신뢰 ${Math.round(t.team_conf * 100)}%` : ''})`);
  add('번호', fx?.number != null ? `${fx.number} (사람 수정)` : t.number != null ? `${t.number} (영상 판독 추정)` : '미확정 (명단·판독 전)');
  add('포지션', fx?.position ? `${fx.position} (사람 수정)` : t.position ? `${t.position} (위치로 추정 · 검증 전)` : '정하지 못함');
  add('보인 구간', `${fmt(t.start / FPS)} – ${fmt(t.end / FPS)} · ${Math.round((t.end - t.start) / FPS)}초`);
  add('이동', sp ? `${sp.distance_m} m · 평균 ${sp.mean_kmh} km/h (근사 · 보정 유효 구간)` : '자료 없음');
  box.append(el('strong', {}, '선택한 선수'), dl);
  const rows = S.speed[S.q]?.speed?.[t.id];
  if (rows?.length > 1) box.append(spark(rows, t), el('p', {class: 'note'}, '속도(km/h) · 미니맵 초록 선 = 지금까지 이동 궤적'));
  else box.append(el('p', {class: 'note'}, '미니맵 초록 선 = 지금까지 이동 궤적 · 속도 자료 없음'));
}
function spark(rows, t) {
  const W = 300, H = 64, a = t.start, b = Math.max(t.end, a + 1), max = Math.max(20, ...rows.map(r => r[1]));
  const s = sv('svg', {class: 'spark', viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none', role: 'img', 'aria-label': `속도 변화, 최고 ${Math.max(...rows.map(r => r[1])).toFixed(1)} km/h`});
  s.append(sv('line', {class: 'ax', x1: 0, x2: W, y1: H - 4, y2: H - 4}));
  s.append(sv('polyline', {class: 'ln', points: rows.map(r => `${((r[0] - a) / (b - a) * W).toFixed(1)},${(H - 4 - r[1] / max * (H - 20)).toFixed(1)}`).join(' ')}));
  const tx = sv('text', {x: 4, y: 11}); tx.textContent = `${max.toFixed(0)} km/h`; s.append(tx);
  return s;
}

// 장면·구간
function renderScenes() {
  const items = [...scenes(S.q).map(s => ({kind: '장면', t: s.time, title: s.title || '이름 없음', tag: s.tag || ''})),
    ...ranges(S.q).map((r, i) => ({kind: '구간', t: Math.min(r.a, r.b), e: Math.max(r.a, r.b), title: r.name || `구간 ${i + 1}`, color: RANGE_COLORS[(r.color ?? i) % 6]}))].sort((a, b) => a.t - b.t);
  const tags = ['all', '장면', '구간', ...new Set(items.filter(x => x.tag).map(x => x.tag))];
  const chips = $('sc-chips'); chips.replaceChildren();
  for (const k of tags) chips.append(el('button', {type: 'button', 'aria-pressed': String(S.sceneFilter === k), onclick: () => {
    S.sceneFilter = k;
    renderScenes();
  }}, k === 'all' ? `전체 ${items.length}` : k));
  const ul = $('sc-list'); ul.replaceChildren();
  const shown = items.filter(x => S.sceneFilter === 'all' || x.kind === S.sceneFilter || x.tag === S.sceneFilter);
  if (!shown.length) {
    ul.append(el('li', {}, el('p', {class: 'empty'}, S.project ? `${S.q}Q에 저장한 장면·구간이 없습니다. 기존 앱의 '장면과 메모'나 타임라인 A–B 저장으로 만들면 여기 보입니다.` : '이 브라우저에 저장한 프로젝트가 없습니다. 기존 앱에서 장면·구간을 만들면 여기 보입니다.')));
    return;
  }
  for (const x of shown) {
    const b = el('button', {type: 'button', onclick: () => { seek(x.t); video.focus(); }});
    if (x.color) { const sw = el('i', {class: 'sw', 'aria-hidden': 'true'}); sw.style.background = x.color; b.append(sw); }
    b.append(el('span', {class: 't'}, x.e != null ? `${mmss(x.t)}–${mmss(x.e)}` : mmss(x.t)), el('span', {}, x.title), el('span', {class: 'k'}, x.tag || x.kind));
    b.setAttribute('aria-label', `${x.kind} ${x.title}, ${fmt(x.t)}${x.e != null ? `부터 ${fmt(x.e)}까지` : ''}로 이동`);
    ul.append(el('li', {}, b));
  }
}

// ---------- 흐름 ----------
async function setQuarter(q) {
  S.q = q; S.sel = null; S.sceneFilter = 'all';
  const v = S.videos.find(x => x.quarter === q); if (v) video.src = '/video/' + encodeURIComponent(v.name);
  renderQuarterTabs(); renderFlow(); renderKpis(); renderTimeline(); renderScenes(); renderMap(); renderDetail();
  if (!(q in S.players)) { S.players[q] = undefined; getJSON(BASE + `players-q${q}.json`).then(d => { S.players[q] = indexPlayers(d); if (S.q === q) { renderKpis(); renderMap(); } }); }
  if (!(q in S.speed)) { S.speed[q] = undefined; getJSON(BASE + `speed-q${q}.json`).then(d => { S.speed[q] = d; if (S.q === q) { renderKpis(); renderDetail(); } }); }
}
function bindTimeline() {
  const bar = $('tl-bar');
  const at = e => { const r = bar.getBoundingClientRect(); return (e.clientX - r.left) / r.width * dur(S.q); };
  bar.addEventListener('pointerdown', e => { bar.setPointerCapture(e.pointerId); seek(at(e)); });
  bar.addEventListener('pointermove', e => { if (bar.hasPointerCapture(e.pointerId)) seek(at(e)); });
  bar.addEventListener('keydown', e => {
    const k = {ArrowLeft: -5, ArrowRight: 5, PageDown: -60, PageUp: 60}[e.key];
    if (k) {
      e.preventDefault();
      seek(video.currentTime + k);
    } else if (e.key === 'Home') {
      e.preventDefault();
      seek(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      seek(dur(S.q));
    }
  });
  let raf = 0; const tick = () => { updateHead(); renderMap(); };
  video.addEventListener('timeupdate', () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(tick); });
  video.addEventListener('seeked', tick);
  new ResizeObserver(() => renderTimeline()).observe(bar);
}
async function init() {
  S.project = readProject();
  const c = S.project?.teams?.colors;
  if (c) for (const [k, v] of [['--t1', c.team1], ['--t2', c.team2], ['--gk', c.gk]]) if (/^#[0-9a-f]{6}$/i.test(v || '')) document.documentElement.style.setProperty(k, v);
  S.videos = (await getJSON('/api/videos')) || [];
  if (!S.videos.length) { document.querySelector('.db-grid').prepend(el('p', {class: 'card'}, '로컬 영상 목록을 불러오지 못했습니다. 앱 서버(scripts/serve_local.py)로 열어 주세요.')); return; }
  document.querySelectorAll('.db-players .chips button').forEach(b => b.addEventListener('click', () => {
    S.teamFilter = b.dataset.team;
    document.querySelectorAll('.db-players .chips button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    renderPlayerList();
  }));
  $('exp-ball').addEventListener('change', e => { S.expBall = e.target.checked; document.querySelectorAll('.exp-only').forEach(x => x.hidden = !S.expBall); renderTimeline(); renderMap(); });
  bindTimeline();
  await Promise.all(S.videos.map(v => getJSON(BASE + `balltrack-q${v.quarter}.json`).then(d => { S.ball[v.quarter] = ballSummary(d); })));
  const want = Number(new URLSearchParams(location.search).get('q'));
  await setQuarter(S.videos.some(v => v.quarter === want) ? want : S.videos[0].quarter);
  window.__dash = S; // 점검 스크립트용 읽기 핸들
}
init();
