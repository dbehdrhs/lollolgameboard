// #26 영상 위 코치 지시: 그리기 도구 띠 · 선수 강조(따라감) · 이동 화살표(경기장 고정) · 실제 이동(자동, 점선) · 범례·토글 · 비교 요약 · 이어 붙이기.
// 설계 docs/design/telestrator-26.md(1단계 + 이어 붙이기). 계산은 coach_core.mjs, 저장(quarters[q].notes)은 main.mjs가 한다.
// 선수 링은 #34 player_overlay를 빌려 쓴다(그리는 동안만 보임). 분석 원본(선수·좌표 자료)은 읽기만 한다.
import {FPS, applyH, hAt, susAt, sampleAt, pickRing, identityAt, capsuleText} from './player_core.mjs';
import {COACH_COLOR, SPANS, DEFAULT_SPAN, toGround, onPitch, notesAt, followState, followKeyAt, actualPoints, pathPieces, compare, compareText, attachCandidates, withKeys, withAuto} from './coach_core.mjs';

const NS = 'http://www.w3.org/2000/svg', DARK = '#0d1a1f', LOST = '#9aa6ab', REAL = '#ffffff';
const el = (tag, attrs = {}, ns = null) => {
  const e = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
};

export function createCoachOverlay({video, wrap, player, drawBtn, summaryEl, getQuarter, getMode, getNotes, getFixes, saveNote, updateNote, deleteNote, notice, format}) {
  let draft = null, tool = 'ring', span = DEFAULT_SPAN, startPt = null, hover = null, attach = null, focusId = null, showCoach = true, showReal = true, lastKey = '', lastGeom = null;
  const layer = el('div', {class: 'coach-layer'}), svg = el('svg', {class: 'coach-svg', 'aria-hidden': 'true'}, NS), hits = el('div', {class: 'coach-hits'});
  const capture = el('div', {class: 'coach-capture', 'aria-hidden': 'true'}); capture.hidden = true;
  const bar = el('div', {class: 'coach-bar', role: 'toolbar', 'aria-label': '지시 그리기 도구'}); bar.hidden = true;
  bar.innerHTML = `<button type="button" data-tool="ring" aria-pressed="true"><span aria-hidden="true">◎</span> 선수 강조</button><button type="button" data-tool="move" aria-pressed="false"><span aria-hidden="true">→</span> 이동</button>`
    + `<label class="coach-span">표시<select aria-label="표시 구간(초)">${SPANS.map(s => `<option value="${s}"${s === DEFAULT_SPAN ? ' selected' : ''}>${s}초</option>`).join('')}</select></label>`
    + `<span class="coach-hint" aria-live="polite"></span><button type="button" class="primary" data-act="done">완료</button><button type="button" data-act="cancel">취소</button>`;
  const legend = el('div', {class: 'coach-legend', role: 'group', 'aria-label': '코치 지시 범례'}); legend.hidden = true;
  legend.innerHTML = `<span class="lg-coach"><i aria-hidden="true"></i>코치 지시</span><span class="lg-real"><i aria-hidden="true"></i>실제(자동)</span>`
    + `<button type="button" data-show="coach" aria-pressed="true">코치 지시</button><button type="button" data-show="real" aria-pressed="true">실제 이동</button><span class="coach-state" role="status"></span>`;
  layer.append(svg, hits); wrap.append(layer, capture, bar, legend);
  // 좁은 화면(≤480px): 영상 칸이 16:9로 고정이라 도구 띠·범례는 영상 바로 아래로 옮긴다(영상을 가리지 않게)
  const narrowMq = matchMedia('(max-width:480px)');
  function place() { if (narrowMq.matches) { if (bar.parentElement === wrap) wrap.after(bar, legend); } else if (bar.parentElement !== wrap) wrap.append(bar, legend); }
  place(); narrowMq.addEventListener?.('change', place);

  const box = () => player.box();
  const frameNow = () => Math.round((video.currentTime || 0) * FPS);
  const ixOf = q => withKeys(player.data(q));
  const hint = t => { bar.querySelector('.coach-hint').textContent = t; };
  const toolHint = () => hint(tool === 'ring' ? '선수 링을 누르세요' : startPt ? '끝점을 누르세요(Esc 취소)' : '시작점을 누르세요 · 선수 링에서 시작하면 그 선수와 비교');

  // ---------- 그리기 ----------
  function startDraw() {
    if (getMode() === 'tactics') { notice('작전 구상 모드에서는 지시를 그릴 수 없습니다. 영상 분석 모드로 바꿔 주세요.', true); return; }
    if (draft) return;
    video.pause(); exitAttach();
    const t0 = +(video.currentTime || 0).toFixed(2);
    draft = {q: getQuarter(), t0, follow: [], items: []}; tool = 'ring'; startPt = null; span = Number(bar.querySelector('select').value) || DEFAULT_SPAN;
    bar.hidden = false; setTool('ring'); player.setPicker(pickForDraft);
    drawBtn?.setAttribute('aria-pressed', 'true');
    bar.querySelector('[data-tool=ring]').focus();
    render(true);
  }
  function endDraw() {
    draft = null; startPt = null; hover = null; bar.hidden = true; capture.hidden = true; player.setPicker(null);
    drawBtn?.setAttribute('aria-pressed', 'false'); render(true);
  }
  function setTool(t) {
    tool = t; startPt = null; hover = null;
    for (const b of bar.querySelectorAll('[data-tool]')) b.setAttribute('aria-pressed', String(b.dataset.tool === t));
    capture.hidden = t !== 'move'; toolHint(); render(true);
  }
  function pickForDraft(p) {
    if (!draft) return;
    draft.follow = [{key: p.t.key, from: draft.t0}];
    if (!draft.items.some(i => i.kind === 'ring')) draft.items.unshift({kind: 'ring'});
    for (const it of draft.items) if (it.kind === 'move') it.link = false;   // 다른 선수를 고르면 이전 화살표 연결은 푼다
    hint(`${capsuleText(identityAt(p.t, frameNow(), getFixes(getQuarter())))} 선수 강조 · 이어서 이동 화살표를 그리거나 완료`);
    render(true);
  }
  function finishDraw() {
    if (!draft) return;
    if (!draft.items.length) { hint('선수 링을 누르거나 이동 화살표를 그려 주세요'); return; }
    const d = video.duration || draft.t0 + span;
    const n = {id: 'n' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), name: `코치 지시 ${(getNotes(getQuarter()) || []).length + 1}`,
      t0: draft.t0, t1: +Math.min(d, draft.t0 + span).toFixed(2), follow: draft.follow, items: draft.items, color: COACH_COLOR, at: Date.now()};
    if (n.t1 <= n.t0) { hint('영상 끝이라 표시 구간을 만들 수 없습니다'); return; }
    endDraw(); focusId = n.id; saveNote(n);
  }
  const wrapXY = e => { const w = wrap.getBoundingClientRect(); return [e.clientX - w.left, e.clientY - w.top]; };
  capture.addEventListener('pointermove', e => { if (draft && tool === 'move' && startPt) { hover = wrapXY(e); render(true); } });
  capture.addEventListener('click', e => {
    if (!draft || tool !== 'move') return;
    const f = frameNow(), ix = ixOf(getQuarter()), h = ix && hAt(ix, f);
    if (!h) { notice('이 시각은 위치 계산이 실패해 화살표를 경기장에 고정할 수 없습니다. 다른 시각에서 그려 주세요.', true); return; }
    const [x, y] = wrapXY(e), B = box(), vx = (x - B.ox) / B.k, vy = (y - B.oy) / B.k, g = toGround(h, vx, vy);
    if (!onPitch(g)) { notice('경기장 밖(또는 너무 먼 곳)이라 화살표 점으로 쓸 수 없습니다. 경기장 안을 눌러 주세요.', true); return; }
    if (!startPt) {
      const r = pickRing(player.ringPoints(), x, y, matchMedia('(pointer:coarse)').matches ? 44 : 32, 0);
      const key = r.pick || r.ambiguous[0] || null, cur = draft.follow[0]?.key || null;
      let link = false, from = g;
      if (key && (!cur || cur === key)) {
        link = true;
        const rp = player.ringPoints().find(c => c.key === key), fg = rp && toGround(h, (rp.x - B.ox) / B.k, (rp.y - B.oy) / B.k);
        if (fg) from = fg;   // 시작점은 그 선수 발 접점
        if (!cur) { draft.follow = [{key, from: draft.t0}]; if (!draft.items.some(i => i.kind === 'ring')) draft.items.unshift({kind: 'ring'}); }
      }
      startPt = {g: from, link}; hover = [x, y]; toolHint();
    } else {
      draft.items.push({kind: 'move', pts: [round2(startPt.g), round2(g)], link: startPt.link});
      if (susAt(ix, f)) notice('위치 불확실한 시각에 그렸습니다. 화살표 위치가 몇 m 틀릴 수 있습니다.');
      startPt = null; hover = null; hint(`이동 화살표 ${draft.items.filter(i => i.kind === 'move').length}개 · 더 그리거나 완료`);
    }
    render(true);
  });
  const round2 = p => [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100];
  bar.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.tool) setTool(b.dataset.tool);
    else if (b.dataset.act === 'done') finishDraw();
    else if (b.dataset.act === 'cancel') { endDraw(); notice('지시 그리기를 취소했습니다.'); }
  });
  bar.querySelector('select').addEventListener('change', e => { span = Number(e.target.value) || DEFAULT_SPAN; render(true); });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (draft) { e.preventDefault(); if (startPt) { startPt = null; hover = null; toolHint(); render(true); } else { endDraw(); notice('지시 그리기를 취소했습니다.'); } }
    else if (attach) { e.preventDefault(); exitAttach(); notice('이어 붙이기를 취소했습니다.'); }
  });
  // 지시는 t0 화면 기준으로 그리므로, 그리는 동안 탐색하면 t0로 되돌린다
  video.addEventListener('seeking', () => {
    if (!draft || Math.abs((video.currentTime || 0) - draft.t0) < 0.02) return;
    video.currentTime = draft.t0;
    notice('지시를 그리는 동안은 시각을 옮길 수 없습니다. [완료]나 [취소] 뒤에 옮겨 주세요.');
  });
  video.addEventListener('play', () => { if (draft) { video.pause(); notice('지시를 그리는 동안은 영상이 멈춰 있습니다. [완료]나 [취소]를 누르세요.'); } if (attach) exitAttach(); });

  // ---------- 이어 붙이기(끊긴 원을 누른 뒤 다음 링 한 번) ----------
  function startAttach(note, fs) {
    const q = getQuarter(), ix = ixOf(q), fixes = getFixes(q);
    const idOf = (t, f) => { const id = identityAt(t, f, fixes); return {team: id.team, number: id.number}; };
    const cands = attachCandidates(ix, fs.t, idOf);
    attach = {id: note.id, q, cands};
    player.setPicker(p => {
      if (!attach) return;
      const n = (getNotes(getQuarter()) || []).find(x => x.id === attach.id); if (!n) { exitAttach(); return; }
      if (p.t.key === followKeyAt(n, video.currentTime)) { notice('지금 따라가는 선수입니다. 다른 링을 누르세요.'); return; }
      const from = +(video.currentTime || 0).toFixed(2);
      updateNote(n.id, x => { x.follow = [...x.follow.filter(f => f.from < from - 1e-6), {key: p.t.key, from}]; });
      notice(`${format(from)}부터 ${capsuleText(identityAt(p.t, frameNow(), fixes))} 선수에 이어 붙였습니다. 실행취소로 되돌릴 수 있습니다.`);
      exitAttach();
    });
    const same = cands.find(c => c.sameNumber), first = same || cands[0];
    notice(cands.length ? `이어 붙일 선수 링을 누르세요 · 후보 ${cands.length}명${same ? ` (${capsuleText(identityAt(ix.byKey.get(same.key), frameNow(), fixes))} 같은 번호)` : ''}${first && !trackVisible(ix, first.key) ? ' · 후보는 조금 뒤에 나타납니다' : ''} · Esc 취소`
      : '근처에서 새로 시작한 같은 팀 추적이 없습니다. 이어 붙일 선수 링을 직접 누르세요 · Esc 취소');
    render(true);
  }
  const trackVisible = (ix, key) => { const t = ix?.byKey.get(key); const f = frameNow(); return !!(t && f >= t.start && f <= t.end); };
  function exitAttach() { if (attach) { attach = null; player.setPicker(draft ? pickForDraft : null); render(true); } }

  // ---------- 그리기(프레임마다) ----------
  function render(force = false) {
    const q = getQuarter(), f = frameNow(), t = f / FPS, B = box();
    if (draft && draft.q !== q) { endDraw(); return; }   // 쿼터를 바꾸면 그리던 지시는 버린다(추적 키는 쿼터마다 다름)
    if (attach && attach.q !== q) { attach = null; player.setPicker(null); }
    const notes = getNotes(q) || [];
    const visible = getMode() !== 'tactics';
    const active = visible ? notesAt(notes, video.currentTime || 0) : [];
    const items = draft ? [{...draft, id: '__draft', t1: draft.t0 + span, draft: true}, ...active] : active;
    const key = `${q}|${f}|${B.w}x${B.h}|${JSON.stringify(items)}|${showCoach}|${showReal}|${tool}|${startPt ? 1 : 0}|${hover}|${attach?.id}|${video.paused}|${focusId}`;
    if (!force && key === lastKey) return;
    lastKey = key;
    const t0 = performance.now();
    svg.setAttribute('width', B.w); svg.setAttribute('height', B.h); svg.replaceChildren(); hits.replaceChildren();
    legend.hidden = !items.length || !!draft; layer.hidden = !items.length && !attach;
    // 선수 자료가 쿼터당 약 7 MB라 그릴 지시가 있거나 그리는 중일 때만 읽는다
    const ix = items.length || attach ? ixOf(q) : null, h = ix && hAt(ix, f), sus = !!(ix && susAt(ix, f));
    const P = (x, y) => [B.ox + x * B.k, B.oy + y * B.k];
    const G = (X, Y) => h ? P(...applyH(h, X, Y)) : null;
    const geom = {f, h, sus, rings: [], arrows: [], real: [], lost: [], attachMarks: []};
    const gReal = el('g', {class: 'coach-real'}, NS), gCoach = el('g', {class: 'coach-items'}, NS); svg.append(gReal, gCoach);
    for (const n0 of items) {
      const n = withAuto(n0, ix), col = n.color || COACH_COLOR, dimG = sus ? 0.45 : 1;
      // 실제 이동(자동): 지면 궤적을 지금 h로 투영(카메라가 움직여도 바닥 고정). 위치 계산 실패면 그리지 않는다
      if (showReal && !n.draft && h && (n.follow || []).length) {
        const pts = actualPoints(n, ix, f);
        for (const pc of pathPieces(pts)) {
          const d = pc.pts.map(p => G(p[0], p[1]).map(v => v.toFixed(1)).join(',')).join(' ');
          gReal.append(el('polyline', {points: d, fill: 'none', stroke: DARK, 'stroke-width': 5, 'stroke-dasharray': pc.est ? '3 9' : '7 5', opacity: (pc.est ? 0.5 : 0.8) * dimG}, NS));
          gReal.append(el('polyline',
              {points: d, fill: 'none', stroke: REAL, 'stroke-width': 2.5, 'stroke-dasharray': pc.est ? '3 9' : '7 5', opacity: (pc.est ? 0.5 : 1) * dimG,
              class: 'coach-real-line' + (pc.est ? ' est' : ''), 'data-note': n.id}, NS));
        }
        if (pts.length) { const e = G(...pts[pts.length - 1]); gReal.append(el('circle', {cx: e[0], cy: e[1], r: 4.5, fill: 'none', stroke: REAL, 'stroke-width': 2, opacity: dimG}, NS)); }
        geom.real.push({id: n.id, n: pts.length});
        // 이어 붙인 지점(지면 고정 ◆)
        for (const seg of n.follow.slice(1)) {
          if (seg.from > t + 1e-6) continue;
          const tr = ix.byKey.get(seg.key), s0 = tr && sampleAt(tr, Math.round(seg.from * FPS), ix.step);
          if (!s0 || s0[8] == null) continue;
          const [x, y] = G(s0[8], s0[9]), pts = `${x},${y - 6} ${x + 6},${y} ${x},${y + 6} ${x - 6},${y}`;
          if (seg.auto) {   // #53 자동 이음: 빈 ◆. 멈춰 있을 때 누르면 그 이음을 끊는다(autoSkip, 실행취소 됨)
            gCoach.append(el('polygon', {points: pts, fill: DARK, stroke: col, 'stroke-width': 2, class: 'coach-attach auto'}, NS));
            if (video.paused && !attach) {
              const b = el('button', {type: 'button', class: 'coach-lost-hit', 'data-auto': seg.key, 'aria-label': '자동 이음 · 눌러서 끊기'});
              Object.assign(b.style, {left: `${x - 30}px`, top: `${y - 26}px`});
              b.onclick = e => { e.stopPropagation(); updateNote(n.id, m => { m.autoSkip = [...new Set([...(m.autoSkip || []), seg.key])]; }); notice('자동 이음을 끊었습니다. 실행취소로 되돌릴 수 있습니다.'); };
              hits.append(b);
            }
          } else gCoach.append(el('polygon', {points: pts, fill: col, stroke: DARK, 'stroke-width': 1.5, class: 'coach-attach'}, NS));
          geom.attachMarks.push({id: n.id, key: seg.key, x, y, auto: !!seg.auto});
        }
      }
      if (!showCoach && !n.draft) continue;
      for (const it of n.items) {
        if (it.kind === 'ring') {
          const fs = n.draft ? (n.follow[0] ? followState({...n, t0: n.t0}, ix, f) : {state: 'none'}) : followState(n, ix, f);
          if (fs.state === 'follow') {
            const s = fs.s, [fx, fy] = P((s[1] + s[3]) / 2, s[4]), rx = Math.max(12, (s[3] - s[1]) * 0.6 * B.k), ry = rx * 0.36;
            const g = el('g', {class: 'coach-ring', 'data-note': n.id, 'data-key': fs.key}, NS);
            for (const [st, w, sc] of [[DARK, 5, 1], [col, 2.5, 1], [DARK, 3.5, 1.32], [col, 1.5, 1.32]]) g.append(el('ellipse',
                {cx: fx, cy: fy, rx: rx * sc, ry: ry * sc, fill: 'none', stroke: st, 'stroke-width': w}, NS));
            const tg = el('text', {x: fx, y: fy + ry * 1.32 + 15, class: 'coach-tag'}, NS); tg.textContent = '⛓ 따라감'; g.append(tg);
            gCoach.append(g); geom.rings.push({id: n.id, key: fs.key, x: fx, y: fy, boxH: (s[4] - s[2]) * B.k, state: 'follow'});
          } else if (fs.state === 'lost') {
            const s = fs.s, [fx, fy] = P((s[1] + s[3]) / 2, s[4]), rx = Math.max(12, (s[3] - s[1]) * 0.6 * B.k), ry = rx * 0.36;
            const g = el('g', {class: 'coach-ring lost', 'data-note': n.id}, NS);
            g.append(el('ellipse', {cx: fx, cy: fy, rx, ry, fill: 'none', stroke: DARK, 'stroke-width': 4}, NS),
                el('ellipse', {cx: fx, cy: fy, rx, ry, fill: 'none', stroke: LOST, 'stroke-width': 2, 'stroke-dasharray': '4 3'}, NS));
            g.append(el('path', {d: `M${fx - 5},${fy - 5}L${fx + 5},${fy + 5}M${fx + 5},${fy - 5}L${fx - 5},${fy + 5}`, stroke: LOST, 'stroke-width': 2}, NS));
            const tg = el('text', {x: fx, y: fy + ry + 15, class: 'coach-tag lost'}, NS); tg.textContent = '추적 끊김'; g.append(tg);
            gCoach.append(g); geom.lost.push({id: n.id, key: fs.key, x: fx, y: fy, frame: s[0]});
            if (!n.draft && video.paused && !attach) {   // 멈춰 있을 때 눌러서 이어 붙이기
              const b = el('button', {type: 'button', class: 'coach-lost-hit', 'aria-label': '추적 끊김 · 눌러서 다음 선수에 이어 붙이기'});
              Object.assign(b.style, {left: `${fx - 30}px`, top: `${fy - 26}px`});
              b.onclick = e => { e.stopPropagation(); startAttach(n, fs); };
              hits.append(b);
            }
          }
        } else if (it.kind === 'move' && h) {
          const a = G(...it.pts[0]), b = G(...it.pts[1]);
          const ang = Math.atan2(b[1] - a[1], b[0] - a[0]), L = 12, tip = [b[0] - 2 * Math.cos(ang), b[1] - 2 * Math.sin(ang)];
          const head = `${b[0]},${b[1]} ${b[0] - L * Math.cos(ang - 0.42)},${b[1] - L * Math.sin(ang - 0.42)} ${b[0] - L * Math.cos(ang + 0.42)},${b[1] - L * Math.sin(ang + 0.42)}`;
          const g = el('g', {class: 'coach-arrow', 'data-note': n.id, opacity: dimG}, NS);
          g.append(el('line', {x1: a[0], y1: a[1], x2: tip[0], y2: tip[1], stroke: DARK, 'stroke-width': 6, 'stroke-linecap': 'round'}, NS),
              el('line', {x1: a[0], y1: a[1], x2: tip[0], y2: tip[1], stroke: col, 'stroke-width': 3, 'stroke-linecap': 'round', class: 'coach-line'}, NS));
          g.append(el('polygon', {points: head, fill: col, stroke: DARK, 'stroke-width': 1.5}, NS));
          gCoach.append(g); geom.arrows.push({id: n.id, a, b, ground: it.pts, link: it.link});
        }
      }
      if (n.draft && startPt && hover && h) {   // 미리보기 선(끝점을 누르기 전)
        const a = G(...startPt.g);
        gCoach.append(el('line', {x1: a[0], y1: a[1], x2: hover[0], y2: hover[1], stroke: col, 'stroke-width': 2, 'stroke-dasharray': '6 4', opacity: 0.8}, NS));
      }
    }
    if (attach && ix) {   // 이어 붙일 후보: 코치 색 점선 원 + '후보'
      const fixes = getFixes(q);
      for (const c of attach.cands) {
        const tr = ix.byKey.get(c.key), s = tr && f >= tr.start && f <= tr.end ? sampleAt(tr, f, ix.step) : null; if (!s) continue;
        const [fx, fy] = P((s[1] + s[3]) / 2, s[4]), rx = Math.max(14, (s[3] - s[1]) * 0.7 * B.k);
        svg.append(el('ellipse', {cx: fx, cy: fy, rx, ry: rx * 0.4, fill: 'none', stroke: COACH_COLOR, 'stroke-width': 2, 'stroke-dasharray': '3 3', class: 'coach-cand'}, NS));
        const tg = el('text', {x: fx, y: fy - (s[4] - s[2]) * B.k - 6, class: 'coach-tag'}, NS); tg.textContent = c.sameNumber ? `${capsuleText(identityAt(tr, f, fixes))} 후보` : '후보'; svg.append(tg);
      }
    }
    // 범례 상태 글자
    const stt = legend.querySelector('.coach-state');
    stt.textContent = !items.length ? '' : !h ? '이 시각 위치 계산 실패' : sus ? '위치 불확실' : '';
    legend.querySelector('[data-show=coach]').setAttribute('aria-pressed', String(showCoach));
    legend.querySelector('[data-show=real]').setAttribute('aria-pressed', String(showReal));
    renderSummary(notes, active, ix);
    geom.ms = performance.now() - t0; lastGeom = geom;
  }

  // 비교 요약 한 줄(영상 바로 아래): 고른 지시(체크포인트) → 지금 보이는 첫 지시
  const cmpCache = new Map();
  const links = n => { const k = n.follow.filter(x => x.auto).length, m = n.follow.length - 1 - k; return (m > 0 ? ` · 이음 ${m}회` : '') + (k > 0 ? ` · 자동 이음 ${k}회` : ''); };
  function renderSummary(notes, active, ix) {
    if (!summaryEl) return;
    const n0 = (focusId && active.find(x => x.id === focusId)) || active[0] || null, n = n0 && withAuto(n0, ix);
    summaryEl.hidden = !n || !!draft;
    if (summaryEl.hidden) return;
    const ck = `${n.id}|${JSON.stringify(n.follow)}|${JSON.stringify(n.items)}|${n.t1}|${!!ix}`;
    if (!cmpCache.has(ck)) cmpCache.set(ck, ix ? compareText(compare(n, ix)) : '선수 자료를 불러오는 중');
    const txt = summaryEl.querySelector('.coach-sum-text');
    const s = `⚑ ${n.name || '코치 지시'} · ${format(n.t0)}–${format(n.t1)} · ${cmpCache.get(ck)}${links(n)} · 자료: 원본`;
    if (txt.textContent !== s) txt.textContent = s;
    summaryEl.dataset.note = n.id;
  }
  summaryEl?.querySelector('[data-act=delete]')?.addEventListener('click', () => { const id = summaryEl.dataset.note; if (id) deleteNote(id); });

  legend.addEventListener('click', e => {
    const b = e.target.closest('[data-show]'); if (!b) return;
    if (b.dataset.show === 'coach') showCoach = !showCoach; else showReal = !showReal;
    render(true);
  });
  drawBtn?.addEventListener('click', () => (draft ? finishDraw() : startDraw()));

  function tick() { render(); video.requestVideoFrameCallback(tick); }
  video.requestVideoFrameCallback?.(tick);
  video.addEventListener('seeked', () => render(true));
  video.addEventListener('timeupdate', () => { if (video.paused) render(); });
  new ResizeObserver(() => render(true)).observe(wrap);

  // 타임라인 체크포인트의 '!'(끊김·위치 불확실이 든 지시)
  function flagOf(n) {
    const ix = ixOf(getQuarter()); if (!ix) return null;
    const c = compare(withAuto(n, ix), ix);
    if (c.kind === 'lost') return '추적 끊김';
    if (c.kind === 'uncertain') return '위치 불확실';
    for (let fr = Math.round(n.t0 * FPS); fr <= Math.round(n.t1 * FPS); fr += 5) if (susAt(ix, fr)) return '위치 불확실';
    return null;
  }
  return {refresh: () => render(true), startDraw, get drawing() { return !!draft; }, focus: id => { focusId = id; render(true); }, flagOf,
    geometry: () => lastGeom, toggles: () => ({coach: showCoach, real: showReal})};
}
