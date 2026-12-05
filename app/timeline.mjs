// #33 경기 타임라인(영상 바로 아래): 장면 핀 · 메인 막대 · A–B 손잡이와 띠 · 기록 눈금 · 저장 구간 줄 · 자료 품질 줄 · 눈금 · 보기 단추.
// 설계 docs/design/timeline.md 3절. 판단은 timeline_core.mjs, 상태(프로젝트·A–B)는 main.mjs가 가진다.
import {layoutNotes} from './coach_core.mjs';
import {EVENT_KIND, SEEK_LEAD, devDetail, eventText, nextEvent, statusText, viewDoc} from './events_core.mjs';
import {ZOOMS, DRAG_PX, KEY_STEP, KEY_FINE, RANGE_COLORS, rangeGlyph, tagLetter, viewWindow, followWindow, timeToX, xToTime,
  dragRange, moveEdge, shiftRange, clusterPins, layoutLanes, ticks, unknownSpans, mmss} from './timeline_core.mjs';

const el = (tag, cls, attrs = {}) => { const e = document.createElement(tag); if (cls) e.className = cls; for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };

// opts: root, format, get() → {duration, quarter, mode, scenes, frames, ranges, ab, fps}, onSeek(t), onRange(r, {final, keyboard, create}),
//       onSave(), onClear(), onPlayRange(r), ballTrackEls: [{el, ft}], base
export function createTimeline({root, format, get, onSeek, onRange, onSave, onClear, onPlayRange, onOpenNote = null, onDeleteNote = null, onNoteSpan = null,
    noteFlag = null, ballTrackEls = [], base = '/app/auto-v5/', gameEvents = null, canRange = () => true}) { // canRange: #47 A–B 기능 스위치(꺼지면 막대 끌기로 구간을 만들지 않는다)
  const coarse = () => matchMedia('(pointer:coarse)').matches;
  const q = s => root.querySelector(s);
  const track = q('.mtl-track'), bar = q('#timeline'), head = q('.mtl-head'), sel = q('.mtl-sel'), hA = q('[data-edge=a]'), hB = q('[data-edge=b]'),
    band = q('.mtl-band'), bubble = q('.mtl-bubble'), events = q('.mtl-events'), records = q('.mtl-records'), lanes = q('.mtl-lanes'), quality = q('.mtl-quality'),
    axis = q('.mtl-axis'), notesRow = q('.mtl-notes'), noteBand = q('.mtl-cp-band'), zoomBtns = [...root.querySelectorAll('[data-zoom]')], tip = q('.mtl-tip'),
        mini = q('.mtl-mini'), miniWin = q('.mtl-mini-win'), miniHead = q('.mtl-mini-head');
  let zoom = 'all', win = {start: 0, end: 0}, drag = null, tipTimer = 0, pop = null, lastKey = '';
  const qualityDocs = new Map();   // 'q|ft' → 불명 구간(불러오는 중 null)
  // #39 경기 이벤트(실험, 기본 꺼짐): gameEvents = {toggle, statusEl, names(), dev}
  const gev = q('.mtl-gev'), evDocs = new Map();   // 쿼터 → events-qN.json(불러오는 중 null, 없음 false)

  const zoomLen = () => ZOOMS.find(z => z.id === zoom).len;
  const width = () => track.clientWidth;
  const X = t => timeToX(t, win, width());
  const pad = () => parseFloat(getComputedStyle(root).paddingLeft) || 0;

  function showTip(text, ms = 3000) { tip.textContent = text; clearTimeout(tipTimer); if (ms) tipTimer = setTimeout(() => { tip.textContent = ''; }, ms); }

  function setZoom(id, center) {
    const s = get(); zoom = id;
    win = viewWindow(s.duration, zoomLen(), center ?? s.time);
    closePop(); render();
  }
  for (const b of zoomBtns) b.onclick = () => setZoom(b.dataset.zoom);
  zoomBtns[0]?.parentElement.addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault(); e.stopPropagation();
    const i = zoomBtns.findIndex(b => b.dataset.zoom === zoom), n = zoomBtns[(i + (e.key === 'ArrowRight' ? 1 : -1) + zoomBtns.length) % zoomBtns.length];
    setZoom(n.dataset.zoom); n.focus();
  });
  mini.addEventListener('pointerdown', e => { const r = mini.getBoundingClientRect(), s = get(); win = viewWindow(s.duration, zoomLen(), (e.clientX - r.left) / r.width * s.duration); render(); });

  // ---------- 그리기 ----------
  function render() {
    const s = get(), d = s.duration, off = s.mode === 'tactics', loading = !(d > 0);
    root.classList.toggle('loading', loading); root.classList.toggle('off', off);
    if (off) root.setAttribute('inert', ''); else root.removeAttribute('inert');
    if (loading) { win = {start: 0, end: 0}; } else if (win.end <= win.start || win.end > d + 1e-6 || (!zoomLen() && win.end !== d)) win = viewWindow(d, zoomLen(), s.time);
    for (const b of zoomBtns) { b.setAttribute('aria-pressed', String(b.dataset.zoom === zoom)); b.tabIndex = b.dataset.zoom === zoom ? 0 : -1; }   // #26: 보기 단추 3개는 Tab 한 번(방향키로 바꿈)
    mini.hidden = !zoomLen() || loading;
    bar.setAttribute('aria-valuemax', String(+(d || 0).toFixed(2)));
    bar.setAttribute('aria-disabled', String(loading || off));
    renderEvents(s); renderRecords(s); renderLanes(s); renderNotes(s); renderQuality(s); renderGameEvents(s); renderAxis(); renderAb(s); tick();
    if (off) showTip('작전 중에는 기준 영상이 고정됩니다', 0); else if (loading) showTip('영상 불러오는 중', 0); else if (tip.textContent === '작전 중에는 기준 영상이 고정됩니다' || tip.textContent === '영상 불러오는 중') showTip('', 0);
  }

  // 재생 위치만(timeupdate마다)
  function tick() {
    const s = get(), d = s.duration;
    if (!(d > 0)) return;
    if (!drag && zoomLen()) {
      const nw = followWindow(win, s.time, d, zoomLen());
      if (nw.start !== win.start) {
        win = nw;
        renderEvents(s);
        renderRecords(s);
        renderLanes(s);
        renderNotes(s);
        renderQuality(s);
        renderGameEvents(s);
        renderAxis();
        renderAb(s);
      }
    }
    const x = X(s.time);
    head.style.left = x + 'px'; head.hidden = s.time < win.start - 1e-6 || s.time > win.end + 1e-6;
    bar.setAttribute('aria-valuenow', String(+s.time.toFixed(2)));
    renderGameStatus(s);
    bar.setAttribute('aria-valuetext', `${format(s.time)} / ${format(d)}`);
    if (zoomLen()) { miniWin.style.left = win.start / d * 100 + '%'; miniWin.style.width = (win.end - win.start) / d * 100 + '%'; miniHead.style.left = s.time / d * 100 + '%'; }
    for (const p of events.querySelectorAll('.mtl-pin')) p.classList.toggle('near', p._items.some(it => Math.abs(it.time - s.time) <= 0.5));
    // #26: 지금 보이는 지시의 표시 구간을 메인 막대 위에 테두리 띠로(390은 이것이 지시 띠를 대신한다)
    if (noteBand) { const n = (s.notes || []).find(x => s.time >= x.t0 - 1e-6 && s.time <= x.t1 + 1e-6); noteBand.hidden = !n || !(d > 0) || n.t1 < win.start || n.t0 > win.end;
        if (!noteBand.hidden) {
          const x0 = X(Math.max(n.t0, win.start)), x1 = X(Math.min(n.t1, win.end));
          noteBand.style.left = x0 + 'px';
          noteBand.style.width = Math.max(6, x1 - x0) + 'px';
        }
      } // 전체 보기에서 5초는 1px 남짓이라 최소 6px
  }

  function renderEvents(s) {
    const focused = document.activeElement?.closest?.('.mtl-events') ? document.activeElement.dataset.key : null;
    events.replaceChildren();
    if (!(s.duration > 0)) return;
    if (!s.scenes.length && !(s.ranges || []).length && !(narrow() && (s.notes || []).length)) {
      events.append(el('span', 'mtl-empty', {}));
      events.lastChild.textContent = '장면을 저장하면 여기에 표시됩니다';
      return;
    }
    const hit = coarse() ? 44 : 16, groups = clusterPins(s.scenes, win, width(), coarse() ? 52 : 16);
    groups.forEach((g, i) => {
      const many = g.items.length > 1, first = g.items[0];
      const b = el('button', 'mtl-pin' + (many ? ' many' : ''), {type: 'button', tabindex: '-1'});
      b._items = g.items; b.dataset.key = many ? 'c' + first.id : first.id;
      b.style.left = (g.x - hit / 2) + 'px';
      const label = el('span', 'mtl-pin-glyph'); label.textContent = many ? '+' + g.items.length : tagLetter(first.tag); b.append(label);
      const desc = many ? `장면 ${g.items.length}개 묶음(${format(first.time)}부터). 눌러서 확대` : `${format(first.time)} · ${first.tag} · ${first.title}`;
      b.title = desc; b.setAttribute('aria-label', many ? desc : `${format(first.time)} ${first.tag} ${first.title}로 이동`);
      b.onclick = () => activatePin(b);
      events.append(b);
    });
    const pins = [...events.querySelectorAll('.mtl-pin')];
    const keep = pins.find(p => p.dataset.key === (focused || lastKey)) || pins[0];
    if (keep) { keep.tabIndex = 0; if (focused) keep.focus({preventScroll: true}); }
  }
  function activatePin(b) {
    const items = b._items;
    if (items.length === 1) { const it = items[0]; lastKey = b.dataset.key; onSeek(it.time); showTip(`${format(it.time)} · ${it.tag} · ${it.title}`); return; }
    const i = ZOOMS.findIndex(z => z.id === zoom);
    const mid = (items[0].time + items[items.length - 1].time) / 2;
    if (i < ZOOMS.length - 1) { setZoom(ZOOMS[i + 1].id, mid); return; }
    openPop(b, items);
  }
  events.addEventListener('keydown', e => {
    const p = e.target.closest('.mtl-pin'); if (!p) return;
    const pins = [...events.querySelectorAll('.mtl-pin')], i = pins.indexOf(p);
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault(); const n = pins[Math.max(0, Math.min(pins.length - 1, i + (e.key === 'ArrowRight' ? 1 : -1)))];
      for (const x of pins) x.tabIndex = -1; n.tabIndex = 0; lastKey = n.dataset.key; n.focus();
    } else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activatePin(p); }
    else if (e.key === 'Home' || e.key === 'End') { e.preventDefault(); const n = pins[e.key === 'Home' ? 0 : pins.length - 1]; for (const x of pins) x.tabIndex = -1; n.tabIndex = 0; n.focus(); }
  });
  function openPop(anchor, items) {
    closePop();
    pop = el('div', 'mtl-pop', {role: 'dialog', 'aria-label': '묶인 장면'});
    for (const it of items) {
      const b = el('button', '', {type: 'button'});
      b.textContent = `${format(it.time)} · ${tagLetter(it.tag)} ${it.title}`;
      b.onclick = () => {
        closePop();
        onSeek(it.time);
        showTip(`${format(it.time)} · ${it.tag} · ${it.title}`);
      };
      pop.append(b);
    }
    pop.style.left = Math.max(0, Math.min(width() - 220, parseFloat(anchor.style.left))) + pad() + 'px';
    root.append(pop); pop.querySelector('button')?.focus();
    pop.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); closePop(); anchor.focus(); } });
  }
  function closePop() { pop?.remove(); pop = null; }
  document.addEventListener('pointerdown', e => { if (pop && !pop.contains(e.target)) closePop(); });

  // ---------- #26 지시 체크포인트(깃발 + 속 빈 표시 구간 띠). 1440 = 지시 줄, 390 = 이벤트 줄에 깃발만 ----------
  const narrow = () => matchMedia('(max-width:480px)').matches;
  function cpButton(n, flag) {
    const b = el('button', 'mtl-cp' + (flag ? ' warn' : ''), {type: 'button', tabindex: '-1'});
    b.dataset.id = n.id; b._note = n;
    const g = el('span', 'mtl-cp-glyph', {'aria-hidden': 'true'}); g.textContent = flag ? '⚑!' : '⚑'; b.append(g);
    const label = `${n.name || '코치 지시'} · ${format(n.t0)}–${format(n.t1)} (${(n.t1 - n.t0).toFixed(1)}초)${flag ? ' · ' + flag : ''}`;
    b.title = label; b.setAttribute('aria-label', `지시 체크포인트 ${label}. Enter 이동, Delete 삭제, Shift+좌우 표시 끝 0.5초`);
    b.onclick = () => { lastNote = n.id; onOpenNote?.(n); showTip(label); };
    return b;
  }
  let lastNote = null;
  function renderNotes(s) {
    const notes = s.notes || [], d = s.duration;
    const focused = document.activeElement?.closest?.('.mtl-cp') ? document.activeElement.dataset.id : null;
    if (notesRow) { notesRow.replaceChildren(); notesRow.hidden = !notes.length || !(d > 0) || narrow(); }
    const host = narrow() ? events : notesRow;
    if (!host || !notes.length || !(d > 0)) return;
    const c = coarse(), hw = c ? 44 : 16;
    const vis = notes.filter(n => n.t1 >= win.start && n.t0 <= win.end).map(n => ({a: X(n.t0) - hw / 2, b: Math.max(X(n.t1), X(n.t0) + hw / 2) + 2, n}));
    const lay = narrow() ? {placed: vis.map(v => ({...v, lane: 0})), overflow: [], lanes: 1} : layoutNotes(vis, 2);
    if (host === notesRow) notesRow.style.setProperty('--lanes', lay.lanes);
    for (const it of lay.placed) {
      const n = it.n, flag = noteFlag?.(n) || null, b = cpButton(n, flag);
      b.style.left = (X(n.t0) - hw / 2) + 'px'; b.style.setProperty('--lane', it.lane);
      if (host === notesRow) {
        const band = el('span', 'mtl-cp-span', {'aria-hidden': 'true'});
        band.style.left = X(Math.max(n.t0, win.start)) + 'px';
        band.style.width = Math.max(2, X(Math.min(n.t1, win.end)) - X(Math.max(n.t0, win.start))) + 'px';
        band.style.setProperty('--lane', it.lane);
        host.append(band);
      }
      host.append(b);
    }
    if (lay.overflow.length && host === notesRow) { const m = el('span', 'mtl-more'); m.textContent = '+' + lay.overflow.length; m.title = `줄에 다 못 그린 지시 ${lay.overflow.length}개`; notesRow.append(m); }
    const cps = [...host.querySelectorAll('.mtl-cp')];
    const keep = cps.find(p => p.dataset.id === (focused || lastNote)) || cps[0];
    if (keep) { keep.tabIndex = 0; if (focused) keep.focus({preventScroll: true}); }
  }
  for (const host of [events, notesRow].filter(Boolean)) host.addEventListener('keydown', e => {
    const p = e.target.closest('.mtl-cp'); if (!p) return;
    const cps = [...host.querySelectorAll('.mtl-cp')], i = cps.indexOf(p), n = p._note;
    if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && e.shiftKey) {
      e.preventDefault();
      e.stopPropagation();
      onNoteSpan?.(n, Math.round((n.t1 + (e.key === 'ArrowRight' ? 0.5 : -0.5)) * 100) / 100);
    }
    else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      e.stopPropagation();
      const m = cps[Math.max(0, Math.min(cps.length - 1, i + (e.key === 'ArrowRight' ? 1 : -1)))];
      for (const x of cps) x.tabIndex = -1;
      m.tabIndex = 0;
      lastNote = m.dataset.id;
      m.focus();
    }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); p.click(); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); e.stopPropagation(); onDeleteNote?.(n); }
  }, true);

  function renderRecords(s) {
    records.replaceChildren();
    if (!(s.duration > 0)) return;
    let last = -9;
    for (const f of s.frames) {
      if (f.time < win.start || f.time > win.end) continue;
      const x = X(f.time);
      if (x - last < 2) continue;
      last = x;
      const i = el('i');
      i.style.left = x + 'px';
      records.append(i);
    }
  }

  function renderLanes(s) {
    lanes.replaceChildren();
    const rs = s.ranges || [];
    lanes.hidden = !rs.length || !(s.duration > 0);
    if (lanes.hidden) return;
    const c = coarse(), minW = c ? 44 : 16, gap = c ? 8 : 2, w = width();
    // 누를 영역(최소 폭)을 px로 넓힌 뒤 줄을 나눈다: 같은 줄 안에서 이웃 영역이 겹치지 않는다(AC9)
    const px = rs.map((r, index) => {
      const a = Math.max(r.a, win.start), b = Math.min(r.b, win.end);
      if (b <= a && !(r.a <= win.end && r.b >= win.start)) return null;
      let x0 = X(a), x1 = X(b); if (x1 - x0 < minW) { const m = (x0 + x1) / 2; x0 = m - minW / 2; x1 = m + minW / 2; }
      if (x0 < -pad()) { x1 += -pad() - x0; x0 = -pad(); } if (x1 > w + pad()) { x0 -= x1 - w - pad(); x1 = w + pad(); }
      return {a: x0 - gap / 2, b: x1 + gap / 2, x0, x1, src: r, index};
    }).filter(Boolean);
    const lay = layoutLanes(px.map(p => ({a: p.a, b: p.b, p})), matchMedia('(max-width:480px)').matches ? 2 : 3);   // 좁은 화면은 2줄(390 AC3)
    lanes.style.setProperty('--lanes', lay.lanes);
    for (const it of lay.placed) {
      const p = it.r.p, r = p.src, b = el('button', 'mtl-saved', {type: 'button'});
      b.style.left = p.x0 + 'px'; b.style.width = (p.x1 - p.x0) + 'px'; b.style.setProperty('--lane', it.lane); b.style.setProperty('--rc', RANGE_COLORS[r.color]?.hex || RANGE_COLORS[0].hex);
      const g = el('span', 'mtl-saved-glyph'); g.textContent = rangeGlyph(p.index); b.append(g);
      b.dataset.id = r.id;
      b.title = `${rangeGlyph(p.index)} ${r.name} · ${format(r.a)}–${format(r.b)} · ${RANGE_COLORS[r.color]?.name}`;
      b.setAttribute('aria-label', `저장 구간 ${p.index + 1} ${r.name}, ${format(r.a)}부터 ${format(r.b)}까지 반복`);
      b.onclick = () => onPlayRange(r);
      lanes.append(b);
    }
    if (lay.overflow.length) {
      const m = el('span', 'mtl-more');
      m.style.top = `calc(${lay.lanes - 1} * var(--laneh))`;
      m.textContent = '+' + lay.overflow.length;
      m.title = `줄에 다 못 그린 구간 ${lay.overflow.length}개 · 아래 '저장한 구간' 목록에서 보세요`;
      lanes.append(m);
    }
  }

  function ballTrackOn() { return ballTrackEls.find(b => b.el?.checked); }
  function renderQuality(s) {
    const on = ballTrackOn();
    quality.hidden = !on || !(s.duration > 0);
    quality.querySelectorAll('i').forEach(i => i.remove());
    if (quality.hidden) return;
    const key = `${s.quarter}|${on.ft ? 'ft' : ''}`;
    if (!qualityDocs.has(key)) {
      qualityDocs.set(key, null);
      fetch(base + (on.ft ? `balltrack-ft-q${s.quarter}.json` : `balltrack-q${s.quarter}.json`)).then(r => r.ok ? r.json() : null)
        .then(doc => { qualityDocs.set(key, doc ? unknownSpans(doc, s.fps || 25) : []); render(); }).catch(() => qualityDocs.set(key, []));
      return;
    }
    const spans = qualityDocs.get(key) || [];
    quality.dataset.count = String(spans.length);
    for (const sp of spans) {
      if (sp.b < win.start || sp.a > win.end) continue;
      const i = el('i'); const x0 = X(Math.max(sp.a, win.start)), x1 = X(Math.min(sp.b, win.end));
      i.style.left = x0 + 'px'; i.style.width = Math.max(2, x1 - x0) + 'px'; i.title = `공 위치 불명 ${format(sp.a)}–${format(sp.b)} (${Math.round(sp.b - sp.a)}초, 실험 자료·근사)`;
      quality.append(i);
    }
  }
  for (const b of ballTrackEls) b.el?.addEventListener('change', () => render());

  // ---------- #39 경기 이벤트 줄: 소유 팀 띠 + 패스●·슛▲ 표식(뺏김✕은 개발 모드만). 누르면 그 1초 앞으로 ----------
  const evOn = () => !!gameEvents?.toggle?.checked;
  function evDoc(q) {
    if (!evDocs.has(q)) {
      evDocs.set(q, null);
      fetch(base + `events-q${q}.json`).then(r => r.ok ? r.json() : false).then(d => { evDocs.set(q, d && viewDoc(d, {dev: !!gameEvents?.dev})); render(); }).catch(() => evDocs.set(q, false));
    }
    return evDocs.get(q);
  }
  function renderGameEvents(s) {
    if (!gev) return;
    const on = evOn() && s.duration > 0 && s.mode !== 'tactics';
    gev.hidden = !on;
    gev.querySelectorAll('i,.mtl-gev-mark').forEach(x => x.remove());
    if (!on) return;
    const doc = evDoc(s.quarter), names = gameEvents.names?.() || {};
    gev.dataset.state = doc === null ? 'loading' : doc === false ? 'missing' : 'ready';
    if (!doc) return;
    for (const [t0, t1, team] of doc.possession) {
      if (!team || t1 < win.start || t0 > win.end) continue;
      const i = el('i', 'mtl-gev-poss'); i.dataset.team = team;
      const x0 = X(Math.max(t0, win.start)), x1 = X(Math.min(t1, win.end)); i.style.left = x0 + 'px'; i.style.width = Math.max(1, x1 - x0) + 'px';
      gev.append(i);
    }
    let last = -9; const minGap = zoomLen() ? 0 : 3;
    for (const e of doc.events) {
      if (e.t < win.start || e.t > win.end) continue;
      const x = X(e.t); if (x - last < minGap) continue; last = x;
      const m = el('span', 'mtl-gev-mark', {'aria-hidden': 'true'}); m.dataset.type = e.type; m.dataset.team = e.team; m.textContent = EVENT_KIND[e.type].glyph;
      m.style.left = x + 'px'; m.title = eventText(e, names, format) + (gameEvents.dev ? ` · ${devDetail(e)}` : '');
      m._ev = e; gev.append(m);
    }
  }
  function renderGameStatus(s) {
    const st = gameEvents?.statusEl; if (!st) return;
    const doc = evOn() && s.mode !== 'tactics' ? evDocs.get(s.quarter) : null;
    st.hidden = !doc;
    if (doc) { const text = statusText(doc, s.time, gameEvents.names?.() || {}, {dev: !!gameEvents.dev, format}); if (st.textContent !== text) st.textContent = text; }
  }
  const evSeek = e => { onSeek(Math.max(0, e.t - SEEK_LEAD)); showTip(eventText(e, gameEvents.names?.() || {}, format)); };
  gev?.addEventListener('pointerdown', e => {   // 줄 어디를 눌러도 가장 가까운 표식(손가락 22px·마우스 10px 안)
    const ms = [...gev.querySelectorAll('.mtl-gev-mark')]; if (!ms.length) return;
    const r = gev.getBoundingClientRect(), x = e.clientX - r.left, lim = coarse() ? 22 : 10;
    let best = null, bd = Infinity; for (const m of ms) { const d = Math.abs(parseFloat(m.style.left) - x); if (d < bd) { bd = d; best = m; } }
    if (best && bd <= lim) { e.preventDefault(); evSeek(best._ev); }
  });
  gev?.addEventListener('keydown', e => {   // Tab 한 번 + 좌우 화살표로 이전·다음 이벤트
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault(); e.stopPropagation();
    const s = get(), doc = evDocs.get(s.quarter); if (!doc) return;
    const n = nextEvent(doc, s.time + (e.key === 'ArrowRight' ? SEEK_LEAD : SEEK_LEAD - 0.1), e.key === 'ArrowRight' ? 1 : -1);
    if (n) evSeek(n); else showTip(e.key === 'ArrowRight' ? '다음 이벤트가 없습니다' : '이전 이벤트가 없습니다');
  });
  gameEvents?.toggle?.addEventListener('change', () => render());

  function renderAxis() {
    axis.replaceChildren();
    if (!(win.end > win.start)) return;
    let last = -99;
    for (const t of ticks(win)) { const x = X(t); if (x - last < 40) continue; last = x; const s = el('span'); s.textContent = mmss(t); s.style.left = x + 'px'; axis.append(s); }
  }

  // 현재 A–B: 빗금 띠(보이기만) + 손잡이 A·B + 띠(누를 영역)
  function renderAb(s) {
    const ab = drag?.preview || s.ab, d = s.duration, w = width(), P = pad();
    const showA = ab.a !== null && d > 0, showB = ab.b !== null && d > 0;
    hA.hidden = !showA; hB.hidden = !showB;
    const both = showA && showB && ab.b > ab.a;
    sel.hidden = !both; band.hidden = !both;
    sel.classList.toggle('on', !!ab.on);
    if (!showA && !showB) return;
    const c = coarse(), hw = c ? 44 : 24, inner = 6;
    const xa = showA ? X(ab.a) : null, xb = showB ? X(ab.b) : null;
    let A = showA ? [xa - hw + inner, xa + inner] : null, B = showB ? [xb - inner, xb - inner + hw] : null;
    if (A && B && A[1] > B[0]) { const m = (xa + xb) / 2; A = [m - hw, m]; B = [m, m + hw]; }
    if (B && B[1] > w + P) { const k = B[1] - w - P; B = [B[0] - k, B[1] - k]; if (A && A[1] > B[0]) A = [B[0] - hw, B[0]]; }
    if (A && A[0] < -P) { const k = -P - A[0]; A = [A[0] + k, A[1] + k]; if (B && B[0] < A[1]) B = [A[1], A[1] + hw]; }
    // 창 밖 끝은 막대 끝에 붙여 보이되 흐리게
    const place = (h, box, t) => {
      h.style.left = box[0] + 'px';
      h.style.width = hw + 'px';
      h.classList.toggle('outside', t < win.start || t > win.end);
      h.style.setProperty('--mark', (timeToX(t, win, w) - box[0]) + 'px');
    };
    if (A) { place(hA, A, ab.a); hA.setAttribute('aria-valuenow', String(ab.a)); hA.setAttribute('aria-valuetext', format(ab.a)); }
    if (B) { place(hB, B, ab.b); hB.setAttribute('aria-valuenow', String(ab.b)); hB.setAttribute('aria-valuetext', format(ab.b)); }
    for (const h of [hA, hB]) { h.setAttribute('aria-valuemin', '0'); h.setAttribute('aria-valuemax', String(+(d || 0).toFixed(2))); }
    if (both) {
      const x0 = Math.max(0, Math.min(w, xa)), x1 = Math.max(0, Math.min(w, xb));
      sel.style.left = x0 + 'px'; sel.style.width = Math.max(1, x1 - x0) + 'px';
      const l = A[1], r = B[0];
      band.hidden = r - l < 8; band.style.left = l + 'px'; band.style.width = Math.max(0, r - l) + 'px';
      band.setAttribute('aria-label', `현재 구간 ${format(ab.a)}–${format(ab.b)}${ab.on ? ' 반복 중' : ''}. 좌우 화살표로 옮기기, Enter 저장, Delete 해제`);
    }
  }

  // ---------- 끌기 ----------
  const timeAt = e => xToTime(e.clientX - track.getBoundingClientRect().left, win, width());
  track.addEventListener('pointerdown', e => {
    if (e.button !== 0 || root.classList.contains('off') || root.classList.contains('loading')) return;
    const s = get(), h = e.target.closest('.mtl-handle'), onBand = e.target.closest('.mtl-band');
    const kind = h ? 'edge' : onBand ? 'move' : 'bar';
    drag = {kind, edge: h?.dataset.edge, x0: e.clientX, y0: e.clientY, t0: timeAt(e), before: s.ab, moved: false, id: e.pointerId, preview: null, pointer: e.pointerType};
    if (kind !== 'bar' || e.pointerType !== 'touch') { try { track.setPointerCapture(e.pointerId); } catch {} }
    if (kind !== 'bar') e.preventDefault();
  });
  track.addEventListener('pointermove', e => {
    if (!drag || e.pointerId !== drag.id) return;
    const s = get(), dx = e.clientX - drag.x0;
    if (!drag.moved) {
      if (Math.abs(dx) <= DRAG_PX) return;
      if (drag.kind === 'bar' && !canRange()) return;   // 끌어도 누른 자리로 이동만(손을 떼면)
      if (drag.kind === 'bar' && drag.pointer === 'touch' && Math.abs(e.clientY - drag.y0) > Math.abs(dx)) { drag = null; return; }   // 세로 스크롤 우선(3.8)
      drag.moved = true; if (drag.kind === 'bar') { try { track.setPointerCapture(e.pointerId); } catch {} }
    }
    const t = timeAt(e), ab = drag.before;
    if (drag.kind === 'bar') drag.preview = {...dragRange(drag.t0, t, s.duration), on: false};
    else if (drag.kind === 'edge') {
      if (ab.a !== null && ab.b !== null) { const r = moveEdge(drag.preview || ab, drag.edge, t, s.duration); drag.edge = r.edge; drag.preview = {a: r.a, b: r.b, on: ab.on}; }
      else drag.preview = {...ab, [drag.edge]: Math.round(t * 100) / 100};
    } else drag.preview = {...shiftRange(ab, t - drag.t0, s.duration), on: ab.on};
    renderAb(s);
    const p = drag.preview, edgeT = drag.kind === 'edge' ? p[drag.edge] : null;
    showTip(p.a !== null && p.b !== null ? `구간 ${format(p.a)}–${format(p.b)} (${(p.b - p.a).toFixed(2)}초)` : `${drag.edge?.toUpperCase()} ${format(edgeT)}`, 0);
    onRange(p, {final: false});
    if (edgeT !== null || drag.kind === 'bar') { const bt = drag.kind === 'bar' ? t : edgeT; bubble.hidden = false; bubble.textContent = format(bt).slice(0, -1); bubble.style.left = X(bt) + 'px'; }
  });
  const end = (e, cancel = false) => {
    if (!drag || (e && e.pointerId !== drag.id)) return;
    const d = drag; drag = null; bubble.hidden = true;
    try { track.releasePointerCapture(d.id); } catch {}
    if (cancel || !d.moved) {
      if (cancel) { onRange(d.before, {final: true, keyboard: true}); showTip('끌기를 취소했습니다'); }
      else if (d.kind === 'bar') onSeek(d.t0);
      render(); return;
    }
    if (!d.preview) { render(); return; }
    const create = d.kind === 'bar';
    onRange(create ? {...d.preview, on: true} : d.preview, {final: true, create});   // 끌어서 만들면 반복을 바로 켠다
    showTip('', 0); render();
  };
  track.addEventListener('pointerup', e => end(e));
  track.addEventListener('pointercancel', e => { if (drag && !drag.moved) { drag = null; return; } end(e, true); });
  root.addEventListener('keydown', e => { if (e.key === 'Escape' && drag) { e.preventDefault(); end(null, true); } });

  // ---------- 키보드 ----------
  const step = e => (e.shiftKey ? KEY_FINE : KEY_STEP) * (e.key === 'ArrowRight' ? 1 : -1);
  bar.addEventListener('keydown', e => {
    if (root.classList.contains('loading')) return;
    const s = get();
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); onSeek(Math.max(0, Math.min(s.duration, s.time + step(e)))); }
    else if (e.key === 'Home') { e.preventDefault(); onSeek(0); }
    else if (e.key === 'End') { e.preventDefault(); onSeek(s.duration); }
  });
  for (const h of [hA, hB]) h.addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault(); const s = get(), ab = s.ab, edge = h.dataset.edge;
    if (ab.a !== null && ab.b !== null) {
      const r = moveEdge(ab, edge, ab[edge] + step(e), s.duration);
      onRange({a: r.a, b: r.b, on: ab.on}, {final: true, keyboard: true});
      if (r.edge !== edge) (r.edge === 'a' ? hA : hB).focus();
    }
    else onRange({...ab, [edge]: Math.max(0, Math.min(s.duration, Math.round((ab[edge] + step(e)) * 100) / 100))}, {final: true, keyboard: true});
  });
  band.addEventListener('keydown', e => {
    const s = get();
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); onRange({...shiftRange(s.ab, step(e), s.duration), on: s.ab.on}, {final: true, keyboard: true}); }
    else if (e.key === 'Enter') { e.preventDefault(); onSave(); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); onClear(); }
  });

  if (typeof ResizeObserver === 'function') new ResizeObserver(() => render()).observe(track);
  return {render, tick, focusBar: () => bar.focus(), window: () => ({...win}), zoom: () => zoom, setZoom};
}
