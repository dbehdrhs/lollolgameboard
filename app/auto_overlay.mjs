// 작전판 자동 검출 레이어: 미리 계산한 결과(/app/auto/*.json)를 영상 시각(PTS)에 맞춰 보여 준다.
// 수동 기록과 분리된 표시 전용 레이어다. 수동 데이터를 읽거나 쓰지 않는다.
// 좌표는 경기장 보정이 없는 '카메라 보정 화면 좌표'를 작전판에 맞춘 것이며 실제 경기장 위치가 아니다.

export const FPS = 25;
export const BANNER = '자동 검출(미리 계산) · 경기장 보정 없음 · 화면(카메라 보정) 기준 위치 · 실제 경기장 위치 아님 · 멀고 가까운 선수(깊이)가 구분되지 않습니다 · 선수 점 = 박스 하단 중앙(근사) · 역할·팀 미지정 · 번호 = 임시 추적 번호(등번호 아님)';
const PREF_KEY = 'lollolfc-auto-layer-v1';

// 재생 중 rVFC 콜백: 실제로 표시된 프레임의 mediaTime으로 프레임을 정한다(currentTime은 다음 프레임 쪽으로 앞서 있을 수 있음).
export function presentedFrame(metadata) { return frameIndexAt(metadata.mediaTime); }

// 시각 t초에 화면에 보이는 프레임 번호. 이 영상들은 첫 PTS 0, 고정 25fps임을 컨테이너에서 확인했다(analysis/mp4_index.py).
export function frameIndexAt(t) { return Math.max(0, Math.floor(t * FPS + 1e-6)); }

export function findSegment(docs, quarter, frame) {
  for (const doc of docs) {
    if (doc.quarter !== quarter) continue;
    for (const seg of doc.segments) {
      const lo = seg.slice_start ?? seg.start_frame, hi = seg.slice_end ?? seg.end_frame;
      if (frame >= lo && frame <= hi) return {doc, seg};
    }
  }
  return null;
}

// 지연 로드 대상: 현재 프레임이 속한 파일과 바로 다음 파일.
export function filesFor(index, quarter, frame) {
  const qs = index.clips.filter(c => c.quarter === quarter).sort((a, b) => a.start_frame - b.start_frame);
  const k = qs.findIndex(c => frame >= c.start_frame && frame <= c.end_frame);
  if (k >= 0) return qs.slice(k, k + 2).map(c => c.file);
  const next = qs.find(c => c.start_frame > frame);
  return next ? [next.file] : [];
}

export function isProtected(index, quarter, frame) {
  return (index?.protected?.[String(quarter)] || []).some(([a, b]) => frame >= a && frame <= b);
}

// 표시할 객체. 기본은 관측(det)만, showEstimates면 추적 예측(est)도.
export function frameOf(seg, frame) {
  const f = seg.frames[frame - (seg.frames[0]?.i ?? seg.start_frame)];
  return f && f.i === frame ? f : null;
}

// 표시할 객체. 기본: 관측(det, 기본 B2 공) + 설정에 따라 보간(interp)·추적 예측(est).
// 공: 기본 ballMode='b2t' 2판(2026-11-18 PM 결정, reviewer 재측정 3 기준: 더한 공 정밀도 80.7%) = 관측·낮은 신뢰(점선)·보간 등급.
// 'b2' = 비교 보기(점수 ≥0.3 B2와 그 보간).
// 확장 옵션(판정 전, 기본 아님): trackMode='ext'면 확장 추적 번호(id2)로 표시하고
// 기본 추적 기준의 보간·추정 사람 점은 숨긴다(번호 체계가 섞이지 않게).
export function objectsFor(seg, frame, {showEstimates = false, showInterp = true, ballMode = 'b2', trackMode = 'base'} = {}) {
  const f = frameOf(seg, frame);
  if (!f) return [];
  return f.o.filter(o => {
    if (o.k === 'b') {
      if (ballMode === 'b2t' ? o.alt !== 'b2t' : !!o.alt) return false;
    }
    if (o.k === 'p' && trackMode === 'ext' && o.src !== 'det') return false;
    return o.src === 'det' || (showInterp && o.src === 'interp') || (showEstimates && o.src === 'est');
  });
}

// 표시 위치: 평활(sx,sy)이 있으면 그 값, 아니면 원 관측.
export function displayXY(o, smooth) { return smooth && o.sx != null ? [o.sx, o.sy] : [o.x, o.y]; }

export function optionBadge(prefs) {
  const parts = [];
  if (prefs.ballMode === 'b2') parts.push('공 비교 보기(B2, 점수 ≥0.3만)');
  if (prefs.trackMode === 'ext') parts.push('추적 확장 연결(iou+dist)');
  if (prefs.teamColor) parts.push(prefs.teamDefaultApplied ? '팀 색 = 자동 추정(상체 색 군집, 기본 켬으로 바뀜 · 팀 색 체크로 끌 수 있음)' : '팀 색 = 자동 추정(상체 색 군집)');
  const ext = parts.filter(t => !t.startsWith('팀 색'));
  if (!parts.length) return '';
  return ext.length ? `확장 옵션 사용 중: ${parts.join(', ')} · 사람 판정 전 · 확장 옵션은 기본값 아님` : `${parts.join(', ')} · 사람 판정 전`;
}

// 시야 사각형(작전판 비율 좌표 → % , 판 밖은 잘라냄)과 음영 4조각.
export function viewBoxes(v) {
  if (!v) return null;
  const c = x => Math.max(0, Math.min(100, x * 100));
  const l = c(v[0]), t = c(v[1]), r = c(v[2]), b = c(v[3]);
  return {frame: {left: l, top: t, width: Math.max(0, r - l), height: Math.max(0, b - t)},
          center: {left: c((v[0] + v[2]) / 2), top: c((v[1] + v[3]) / 2)},
          shade: {top: {top: 0, left: 0, width: 100, height: t}, bottom: {top: b, left: 0, width: 100, height: 100 - b},
                  left: {top: t, left: 0, width: l, height: b - t}, right: {top: t, left: r, width: 100 - r, height: b - t}}};
}

// 시야 이동 방향(구간 기준 화면 대비, 화면 기준 좌/우). 경기장 방위가 아니다.
export function panText(refV, v) {
  if (!refV || !v) return '';
  const dx = ((v[0] + v[2]) - (refV[0] + refV[2])) / 2;
  const zoom = (refV[2] - refV[0]) / Math.max(1e-6, v[2] - v[0]);
  const dir = Math.abs(dx) < 0.02 ? '구간 시작과 거의 같은 방향' : dx > 0 ? '구간 시작 대비 오른쪽으로 이동' : '구간 시작 대비 왼쪽으로 이동';
  return `시야: ${dir}${Math.abs(zoom - 1) > 0.05 ? ` · 배율 ${zoom.toFixed(2)}배` : ''}(화면 기준)`;
}

export function coverageText(index, quarter) {
  const qs = index.clips.filter(c => c.quarter === quarter).sort((a, b) => a.start_frame - b.start_frame);
  const merged = [];
  for (const c of qs) { const last = merged.at(-1); if (last && c.start_frame <= last[1] + 1) last[1] = Math.max(last[1], c.end_frame); else merged.push([c.start_frame, c.end_frame]); }
  const ranges = merged.map(([a, b]) => `${(a / FPS).toFixed(0)}–${((b + 1) / FPS).toFixed(0)}초`);
  return ranges.length ? `${quarter}Q 처리 구간: ${ranges.join(', ')}` : `${quarter}Q는 아직 처리한 구간이 없습니다`;
}

export function statusText({mode, enabled, hit, frame, index, quarter, viewMode = '2d'}) {
  if (!enabled) return '자동 검출 레이어 꺼짐';
  if (mode === 'tactics') return '작전 구상 모드에서는 자동 검출 레이어를 숨깁니다';
  if (viewMode === '3d') return '3D 보기에서는 자동 검출 레이어를 표시하지 않습니다(원근 그림 위의 화면 좌표는 더 오해되기 쉬움) · 2D 보기에서 확인하세요';
  if (!index) return '자동 결과 목록을 불러오는 중';
  if (isProtected(index, quarter, frame)) return '평가 보호 구간(validation/holdout) · 자동 결과를 만들지 않았습니다';
  if (!hit) return `자료 없음: 미처리 구간 · ${coverageText(index, quarter)}`;
  const ref = (hit.seg.reference_frame / FPS).toFixed(2);
  const why = {reset: ' · 컷/큰 화면 전환 감지로 새 기준', motion_missing: ' · 연속 측정이 끊겨 새 기준', frame_gap: ' · 처리 구간이 끊겨 새 기준', refit: ' · 작전판 축척 30초 단위 재조정(추적 번호는 이어짐)'}[hit.seg.started_by] || '';
  const f = frameOf(hit.seg, frame);
  const view = f?.v ? ` · ${panText(hit.seg.ref_v, f.v)}` : ' · 시야 없음(측정 끊김)';
  const empty = f && !f.o.some(o => o.src === 'det') ? ' · 처리했으나 이 프레임 검출 없음' : '';
  const ver = hit.doc.data_label ? ` · 자료 ${hit.doc.data_label}` : '';
  const ball = hit.doc.ball_step > 1 ? ` · 공은 ${hit.doc.ball_step}프레임(${(hit.doc.ball_step / FPS).toFixed(1)}초) 간격 표본` : hit.doc.clip?.endsWith('_full') ? ' · 공 미처리' : '';
  return `자동 결과 ${quarter}Q 프레임 ${frame}${empty} · 좌표 기준 화면: ${ref}초${why} · 구간 ${(hit.seg.start_frame / FPS).toFixed(2)}–${((hit.seg.end_frame + 1) / FPS).toFixed(2)}초${view}${ball}${ver}`;
}

// ---- 팀 구분(자동 추정 + 추적 ID 단위 수동 지정) ----
// 키 = '자료 버전|좌표 구간:기본 추적 ID'. 기본 추적 ID는 좌표 구간마다 새로 매겨지므로 구간 번호가 함께 있어야 한다.
export function teamKey(doc, seg, id) { return `${doc?.data_version || 'auto-board-v4'}|${seg?.coord_seg ?? 0}:${id}`; }
// 수동 지정이 있으면 그것, 없으면 자동 추정(teams-qN.json, 키는 '좌표 구간:ID'). 확장 추적 번호(id2)에는 팀이 없다.
// frame: 같은 ID 안에서 팀이 바뀐 경우(team='split') 시간 구간 선택에 쓴다. useGuess: 불명이면 가장 가까운 색 팀(추정·낮은 신뢰)으로.
export function teamOf(o, {doc, seg, teamsDoc, fixes = {}, frame = null, useGuess = false}) {
  if (o.k !== 'p' || o.id == null) return null;
  const manual = fixes[teamKey(doc, seg, o.id)];
  if (manual) return {team: manual, src: 'manual'};
  const a = teamsDoc?.teams?.[`${seg?.coord_seg ?? 0}:${o.id}`];
  if (!a) return {team: 'unknown', src: 'none'};
  let team = a.team, split = false;
  if (team === 'split') {
    const s = (a.segments || []).find(x => frame != null && frame >= x.from && frame <= x.to);
    team = s ? s.team : 'unknown'; split = true;
  }
  if (team === 'unknown' && useGuess && a.guess && a.guess !== 'other') return {team: a.guess, src: 'guess', conf: a.conf ?? null, why: a.why ?? null};
  return {team, src: 'auto', conf: a.conf ?? null, guess: a.guess ?? null, why: a.why ?? null, split};
}
// names: 자료의 팀 이름(예: team1 = 롤롤FC(빨강), 사용자 확인). 우리 팀을 지정하면 '우리 팀/상대 팀'이 앞선다.
export function teamName(team, ours, names = null) {
  if (team === 'team1' || team === 'team2') {
    const base = names?.[team] || (team === 'team1' ? '팀1(색 군집)' : '팀2(색 군집)');
    return ours ? `${team === ours ? '우리 팀' : '상대 팀'} · ${base}` : base;
  }
  return team === 'gk' ? '골키퍼 후보(팀 모름)' : team === 'other' ? '기타(심판·코치 등)' : '불명';
}
// 사용자가 지정한 팀 이름(project.teams.names)이 자료 이름(teams-qN.json names)보다 앞선다. 키(team1/team2)는 그대로.
export function mergeTeamNames(dataNames, userNames) {
  if (!userNames) return dataNames ?? null;
  return {...(dataNames || {}), ...Object.fromEntries(Object.entries(userNames).filter(([, v]) => typeof v === 'string' && v))};
}
export function teamTitle(t, ours, names = null) {
  if (!t) return '';
  const n = x => teamName(x, ours, names);
  if (t.src === 'manual') return ` · 팀: ${n(t.team)} (수동 지정)`;
  if (t.src === 'none') return ' · 팀: 불명(자동 결과 없음)';
  if (t.src === 'guess') return ` · 팀: ${n(t.team)}? (가장 가까운 색 · 추정 · 낮은 신뢰 · 사람 판정 아님)`;
  const why = t.why === 'mixed_suspect' ? ', 같은 번호에 다른 팀 섞임 의심' : '';
  return ` · 팀: ${n(t.team)} (자동 추정${t.conf != null && !t.split ? `, 신뢰도 ${t.conf.toFixed(2)}` : ''}${t.split ? ', 같은 번호 안에서 사람이 바뀌어 시간 구간별 팀' : ''}${why}${t.team === 'unknown' && t.guess ? `, 가장 가까운 색 ${n(t.guess)}` : ''} · 사람 판정 아님)`;
}

// 팀 색 기본 켬(2026-11-18, PM 결정). 사용자가 팀 색 체크를 직접 바꾼 적(teamColorSet)이 있으면 그 값을 존중한다.
// 예전 저장값의 teamColor:false는 다른 설정을 바꿀 때 함께 저장된 기본값일 수 있어 직접 끈 것으로 보지 않는다.
export function resolvePrefs(saved) {
  const d = {enabled: true, showEstimates: false, showInterp: true, showView: true, smooth: true, ballMode: 'b2t', trackMode: 'base', teamColor: true, teamGuess: false};
  const p = {...d, ...(saved || {})};
  // 공 기본 B2t 2판(2026-11-18 PM 결정, reviewer 재측정 3 기준). 저장된 ballMode는 사용자가 공 선택을 직접 바꾼 적(ballModeSet)이 있을 때만 존중한다.
  if (!p.ballModeSet) p.ballMode = 'b2t';
  if (!p.teamColorSet) { p.teamColor = true; p.teamDefaultApplied = true; }
  return p;
}
function readPrefs() {
  try { return resolvePrefs(JSON.parse(localStorage.getItem(PREF_KEY) || '{}')); } catch { return resolvePrefs({}); }
}
function writePrefs(p) { try { localStorage.setItem(PREF_KEY, JSON.stringify(p)); } catch { /* 저장 불가여도 표시는 계속 */ } }

// 공 등급 설명(관측 = 점수 ≥0.3, 낮은 신뢰 = 앞뒤 관측과 이어지는 0.05–0.3 후보, 보간은 별도 문구).
export function ballTitle(o) {
  if (o.b2t_src === 'track_lowscore_candidate') return `자동 검출 공 · 낮은 신뢰(점수 ${o.s} < 0.3, 앞뒤 관측과 이어지는 후보 · 5fps 표본) · 사람 판정 전 · 실제 경기장 위치 아님`;
  return `자동 검출 공 · 관측(점수 ${o.s ?? ''} ≥ 0.3)${o.alt ? ' · B2t' : ' · B2'} · 실제 경기장 위치 아님`;
}

export function markerLabel(o, trackMode = 'base') {
  if (o.k !== 'p') return '';
  if (trackMode === 'ext') return o.id2 != null ? `확장추적${o.id2}` : '';
  if (o.id == null) return '';
  return o.pend != null ? `추적${o.id} 새 ID·연결 보류` : `추적${o.id}`;
}

export function createAutoOverlay({video, pitch, layer, statusEl, bannerEl, enabledEl, estimatesEl, interpEl, viewToggleEl, viewEl, smoothEl, ballModeEl, trackModeEl, badgeEl, getQuarter, getMode, getViewMode = () => '2d', base = '/app/auto/',
                                   teamEl = null, teamPanel = null, getTeams = () => ({settings: null, fixes: {}}), setTeamFix = () => {}}) {
  const prefs = readPrefs();
  let index = null, docs = [], loading = new Map(), lastKey = '', lastFrame = null, teamRev = 0;
  const teamDocs = new Map();   // 쿼터 → teams-qN.json(없으면 null)
  if (teamEl) teamEl.checked = prefs.teamColor;
  function teamsDocFor(q) {
    if (!teamDocs.has(q)) {
      teamDocs.set(q, undefined);
      fetch(base + `teams-q${q}.json`).then(r => r.ok ? r.json() : null).catch(() => null).then(d => { teamDocs.set(q, d); render(true); });
    }
    return teamDocs.get(q) ?? null;
  }
  const MAX_DOCS = 5;
  bannerEl.textContent = BANNER;
  enabledEl.checked = prefs.enabled; estimatesEl.checked = prefs.showEstimates;
  if (interpEl) interpEl.checked = prefs.showInterp;
  if (viewToggleEl) viewToggleEl.checked = prefs.showView;
  if (smoothEl) smoothEl.checked = prefs.smooth;
  if (ballModeEl) ballModeEl.value = prefs.ballMode;
  if (trackModeEl) trackModeEl.value = prefs.trackMode;

  // 현재 시각 파일과 다음 파일만 불러오고, 최근 MAX_DOCS개만 메모리에 둔다.
  function ensureLoaded() {
    if (!index) return;
    const want = filesFor(index, getQuarter(), frameIndexAt(video.currentTime || 0));
    for (const file of want) {
      if (loading.has(file)) continue;
      loading.set(file, fetch(base + file).then(r => r.ok ? r.json() : null).then(d => {
        if (d) { d._file = file; docs.push(d); }
        while (docs.length > MAX_DOCS) { const old = docs.shift(); loading.delete(old._file); }
        render(true);
      }).catch(() => { loading.delete(file); }));
    }
  }

  // frameOverride: 재생 중 rVFC가 준 표시 프레임. 없으면(일시정지·탐색) currentTime 기준.
  function render(force = false, frameOverride = null) {
    const q = getQuarter(), mode = getMode(), view = getViewMode();
    const frame = frameOverride ?? frameIndexAt(video.currentTime || 0);
    lastFrame = frame;
    ensureLoaded();
    const key = `${q}|${mode}|${view}|${frame}|${JSON.stringify(prefs)}|${docs.length}|${teamRev}|${teamDocs.size}`;
    if (!force && key === lastKey) return;
    lastKey = key;
    const visible = prefs.enabled && mode !== 'tactics' && view !== '3d';
    const hit = visible && index ? findSegment(docs, q, frame) : null;
    const objs = hit ? objectsFor(hit.seg, frame, prefs) : [];
    const useTeams = visible && prefs.teamColor && prefs.trackMode === 'base';
    const tstate = useTeams ? getTeams() : null, tdoc = useTeams ? teamsDocFor(q) : null, ours = tstate?.settings?.ours ?? null;
    const tnames = mergeTeamNames(tdoc?.names, tstate?.settings?.names);
    if (useTeams && tstate?.settings?.colors) for (const [k, c] of Object.entries(tstate.settings.colors)) pitch.style.setProperty(`--team-${k}`, c);
    const teamInfo = new Map();
    layer.replaceChildren(...objs.map(o => {
      const el = document.createElement('span');
      el.className = `auto-marker ${o.k === 'b' ? 'ball' : 'person'}${o.src === 'est' ? ' est' : ''}${o.src === 'interp' ? ' interp' : ''}${o.vis === 'out' ? ' offscreen' : ''}${o.pend != null ? ' pending' : ''}`;
      const [px, py] = displayXY(o, prefs.smooth);
      el.style.left = `${px * 100}%`; el.style.top = `${py * 100}%`;
      if (prefs.smooth && o.sx != null) el.classList.add('smoothed');
      if (o.k === 'p' && o.alt) el.classList.add('alt');
      if (o.k === 'b' && o.b2t_src === 'track_lowscore_candidate') el.classList.add('low');
      const t = useTeams ? teamOf(o, {doc: hit.doc, seg: hit.seg, teamsDoc: tdoc, fixes: tstate?.fixes, frame, useGuess: prefs.teamGuess}) : null;
      if (t) { el.classList.add('team', `team-${t.team}`); if (t.src === 'manual') el.classList.add('team-manual'); if (t.src === 'guess') el.classList.add('team-guess'); teamInfo.set(o.id, t); }
      const label = markerLabel(o, prefs.trackMode);
      if (label) el.dataset.label = label;
      const where = o.vis === 'out' ? '화면 밖 추정' : o.vis === 'in' ? '가림 추정(화면 안)' : '';
      el.title = o.src === 'interp' ? (o.k === 'b' ? `보간 공(관측 아님 · ${where} · 높이 불명 · 지면 위치 아닐 수 있음)` : `보간(관측 아님 · ${where} · 같은 추적의 ${o.gap - 1}프레임 공백) · 추적 ${o.id}`)
        : o.src === 'est' ? `추정(추적 예측, 관측 아님 · ${where}) · 추적 ${o.id}`
        : o.k === 'b' ? ballTitle(o)
        : `자동 검출 사람 · 박스 하단 중앙(근사)${t ? '' : ' · 역할·팀 미지정'}${o.id != null ? ` · 추적 ${o.id}` : ''}`;
      if (t) el.title += teamTitle(t, ours, tnames);
      return el;
    }));
    // 2026-11-18 사용자 정정(qitem-20261118124139): 화면 기준 점(판 가운데 사각형)은 작전판에 그리지 않는다. 경기장 좌표 보기만 그린다.
    // 이 레이어는 상태줄·팀 패널 계산에만 쓴다.
    layer.hidden = true;
    bannerEl.hidden = true;
    bannerEl.textContent = visible && prefs.teamColor && prefs.trackMode === 'base' ? BANNER.replace('역할·팀 미지정', '팀 색 = 자동 추정(사람 판정 아님)·수동 지정 가능') : BANNER;
    pitch.classList.toggle('has-auto', false);
    const fr = hit ? frameOf(hit.seg, frame) : null;
    const vb = visible && prefs.showView && fr ? viewBoxes(fr.v) : null;
    if (viewEl) {
      viewEl.hidden = true;   // 화면 시야 사각형도 그리지 않음(경기장 시야는 field_view가 그림)
      if (vb) {
        const set = (el, b) => Object.assign(el.style, {left: b.left + '%', top: b.top + '%', width: (b.width ?? 0) + '%', height: (b.height ?? 0) + '%'});
        for (const k of ['top', 'bottom', 'left', 'right']) set(viewEl.querySelector('.av-' + k), vb.shade[k]);
        set(viewEl.querySelector('.av-frame'), vb.frame);
        Object.assign(viewEl.querySelector('.av-center').style, {left: vb.center.left + '%', top: vb.center.top + '%'});
      }
    }
    pitch.classList.toggle('auto-view-on', false);
    pitch.classList.toggle('auto-on', visible);
    let st = statusText({mode, enabled: prefs.enabled, hit, frame, index, quarter: q, viewMode: view});
    if (visible && hit && prefs.ballMode === 'b2t' && !hit.doc.b2t_available) st += ' · 공 B2t 자료 없음(비교 보기 B2로 바꾸면 공이 보임)';
    if (visible && prefs.teamColor) st += prefs.trackMode !== 'base' ? ' · 팀 색은 기본 추적에서만 표시' : tdoc ? ' · 팀 색: 자동 추정(상체 색 군집, 사람 판정 아님) · 추적 번호가 끊기면 같은 사람도 팀이 다시 정해질 수 있음' : ' · 이 쿼터 팀 추정 자료 없음';
    statusEl.textContent = st;
    renderTeamPanel(useTeams && hit ? {doc: hit.doc, seg: hit.seg, teamInfo, ours, names: tnames} : null);
    if (badgeEl) { const b = visible ? optionBadge(prefs) : ''; badgeEl.textContent = b; badgeEl.hidden = !b; }
  }

  // 팀 수동 지정: 현재 프레임 사람 점의 추적 번호를 고르고 팀 버튼을 누른다(일시정지 상태에서 목록이 갱신된다).
  function renderTeamPanel(ctx) {
    if (!teamPanel) return;
    teamPanel.root.hidden = !ctx;
    if (!ctx || !video.paused) return;
    const sel = teamPanel.idEl, keep = sel.value;
    const opts = [...ctx.teamInfo.entries()].sort((a, b) => a[0] - b[0]).map(([id, t]) =>
      new Option(`추적${id} · ${teamName(t.team, ctx.ours, ctx.names)}${t.src === 'manual' ? '(수동)' : t.src === 'guess' ? '(추정?)' : t.src === 'auto' ? (t.split ? '(자동·구간)' : '(자동)') : ''}`, teamKey(ctx.doc, ctx.seg, id)));
    sel.replaceChildren(new Option(opts.length ? '추적 번호 선택' : '이 프레임 사람 점 없음', ''), ...opts);
    if ([...sel.options].some(o => o.value === keep)) sel.value = keep;
  }
  teamPanel?.buttons.forEach(b => b.addEventListener('click', () => {
    const key = teamPanel.idEl.value;
    if (!key) return;
    setTeamFix(key, b.dataset.team === 'auto' ? null : b.dataset.team);
    teamRev++; render(true);
  }));
  teamEl?.addEventListener('change', () => { prefs.teamColor = teamEl.checked; prefs.teamColorSet = true; delete prefs.teamDefaultApplied; writePrefs(prefs); render(true); });
  if (teamPanel?.guessEl) { teamPanel.guessEl.checked = prefs.teamGuess; teamPanel.guessEl.addEventListener('change', () => { prefs.teamGuess = teamPanel.guessEl.checked; writePrefs(prefs); render(true); }); }

  function tick(now, metadata) { render(false, presentedFrame(metadata)); video.requestVideoFrameCallback(tick); }

  enabledEl.addEventListener('change', () => { prefs.enabled = enabledEl.checked; writePrefs(prefs); render(true); });
  estimatesEl.addEventListener('change', () => { prefs.showEstimates = estimatesEl.checked; writePrefs(prefs); render(true); });
  interpEl?.addEventListener('change', () => { prefs.showInterp = interpEl.checked; writePrefs(prefs); render(true); });
  viewToggleEl?.addEventListener('change', () => { prefs.showView = viewToggleEl.checked; writePrefs(prefs); render(true); });
  smoothEl?.addEventListener('change', () => { prefs.smooth = smoothEl.checked; writePrefs(prefs); render(true); });
  ballModeEl?.addEventListener('change', () => { prefs.ballMode = ballModeEl.value === 'b2t' ? 'b2t' : 'b2'; prefs.ballModeSet = true; writePrefs(prefs); render(true); });
  trackModeEl?.addEventListener('change', () => { prefs.trackMode = trackModeEl.value === 'ext' ? 'ext' : 'base'; writePrefs(prefs); render(true); });
  video.addEventListener('seeked', () => render());
  video.addEventListener('timeupdate', () => { if (video.paused) render(); });   // 재생 중에는 rVFC(표시 프레임)만 사용
  if ('requestVideoFrameCallback' in video) video.requestVideoFrameCallback(tick);

  fetch(base + 'index.json').then(r => r.ok ? r.json() : null).then(i => { index = i; render(true); })
    .catch(() => { statusEl.textContent = '자동 결과 목록을 불러오지 못했습니다'; });

  return {refresh() { teamRev++; render(true); }, loadedFiles: () => docs.map(d => d._file), lastFrame: () => lastFrame};
}
