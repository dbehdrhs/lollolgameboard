// #47 기능 스위치: app/release.json에서 기능마다 live / experimental / hidden을 읽는다.
// - live: 모두에게 보인다. 켜고 끄는 실험 기능이면 '실험' 표시 없이 일반 표시 레이어에 둔다(기본 꺼짐은 그대로).
// - experimental: '실험 기능' 묶음 안, 기본 꺼짐. 늘 보이던 화면 기능이면 묶음 안의 켜기 칸을 켜야 보인다.
// - hidden: 개발 모드(?dev=1)에서만. 화면 요소·단축키·자료 받기가 모두 꺼진다.
// 파일이 없거나 깨지면, 또는 항목이 틀리면 그 기능은 기본값(지금 화면)으로 돌아간다.
// 개발 설정(주소 ?release=dev 또는 app/release.local.json {"apply": false}): 'hidden'을 'experimental'로 보고 모든 기능을 시험할 수 있게 한다.
// 라이브 설정(?release=live): release.local.json을 무시하고 release.json을 그대로 적용한다. 점검용 덮어쓰기: ?rel_<id>=<state>

export const STATES = ['live', 'experimental', 'hidden'];

// kind: 'ui'(늘 보이는 화면 기능) | 'toggle'(켜고 끄는 칸이 있는 기능) | 'fixed'(구조 변경, 스위치 없음 · 늘 live)
// def: 기본값 = 지금 화면. allowed: 바꿀 수 있는 상태
export const FEATURES = [
  {id: 'ab-repeat', issue: 21, name: 'A–B 구간 반복·저장 구간', kind: 'ui', def: 'live'},
  {id: 'ball-track', issue: 22, name: '공 추적(실측/추정/위치 불명)', kind: 'toggle', def: 'experimental', input: 'field-balltrack'},
  {id: 'ball-track-ft', issue: 25, name: '공 추적 + 학습 검출기(비교)', kind: 'toggle', def: 'hidden', input: 'field-balltrack-ft', allowed: ['hidden']},
  {id: 'coach-notes', issue: 26, name: '코치 지시(영상 위 그리기·체크포인트)', kind: 'ui', def: 'live'},
  {id: 'ui-cleanup', issue: 27, name: '화면 정리(파일 메뉴·접은 묶음·모드별 패널)', kind: 'fixed', def: 'live'},
  {id: 'accessibility', issue: 32, name: '재생 상태 표시·건너뛰기·낭독 요약', kind: 'fixed', def: 'live'},
  {id: 'match-timeline', issue: 33, name: '경기 타임라인(막대·장면 핀·보기 단추)', kind: 'fixed', def: 'live'},
  {id: 'player-overlay', issue: 34, name: '영상 위 선수 표시', kind: 'toggle', def: 'experimental', input: 'player-overlay'},
  {id: 'referee-marks', issue: 44, name: '심판·기타 표시 켜기(영상·작전판, 기본 숨김)', kind: 'toggle', def: 'live', input: 'show-referee'},
  {id: 'service-dev-split', issue: 36, name: '서비스/개발 구분(?dev=1)', kind: 'fixed', def: 'live'},
  {id: 'fullscreen-minimap', issue: 38, name: '영상 전체 화면 + 미니맵', kind: 'ui', def: 'live'},
  {id: 'game-events', issue: 39, name: '경기 이벤트(공 소유·패스·슛 후보)', kind: 'toggle', def: 'experimental', input: 'game-events'},
  {id: 'youtube-link', issue: 40, name: 'YouTube 링크로 보기', kind: 'ui', def: 'live'},
  {id: 'video-import-guide', issue: 41, name: '분석용 영상 가져오기 안내', kind: 'ui', def: 'live'},
  {id: 'field-speed', issue: null, name: '속도·이동거리(근사)', kind: 'toggle', def: 'experimental', input: 'field-speed'},
  {id: 'team-guess', issue: null, name: '팀 불명은 가까운 팀으로(점선)', kind: 'toggle', def: 'experimental', input: 'team-guess'},
  {id: 'topview-video', issue: 46, name: '영상 펴서 보기(탑뷰) · 보정 점검 개발 도구', kind: 'toggle', def: 'hidden', input: 'topview-video', allowed: ['hidden']},   // #46 보정 점검 개발 도구라 개발 패널(?dev=1)에만
  {id: 'view-3d', issue: null, name: '작전판 3D 보기', kind: 'ui', def: 'live'},
  {id: 'realtime-analysis', issue: 60, name: '실시간 분석(링크 재생 화면 공유)', kind: 'ui', def: 'experimental'},
  {id: 'track-relink', issue: 53, name: '추적 잇기(끊긴 선수 묶음 번호·지시 자동 따라가기)', kind: 'ui', def: 'experimental'},
  {id: 'multi-view', issue: 23, name: '여러 경기·시점(경기 고르기·시점 전환·동기 재생)', kind: 'ui', def: 'hidden'},
  {id: 'minimap-ab', issue: 64, name: '통합 미니맵(A+B) 비교 · 개발 도구', kind: 'ui', def: 'hidden'},   // #64 통합이 A 단독보다 나을 때까지 개발 설정에서만
  {id: 'match-drawer', issue: 66, name: '경기 서랍(경기 표·지표·개발 도구 묶음)', kind: 'ui', def: 'hidden'},   // #66 시안 2. 라이브에 켤지는 사용자 확인 뒤
];
const BY_ID = new Map(FEATURES.map(f => [f.id, f]));
const allowedOf = f => f.kind === 'fixed' ? ['live'] : (f.allowed || STATES);

// release.json 내용(이미 읽은 객체) → {states, problems}. 틀린 항목은 기본값, 모르는 기능은 무시하고 알린다
export function parseRelease(json) {
  const states = Object.fromEntries(FEATURES.map(f => [f.id, f.def])), problems = [];
  const list = json && typeof json === 'object' && json.features && typeof json.features === 'object' ? json.features : null;
  if (!list) { if (json !== undefined) problems.push('features 없음: 모두 기본값'); return {states, problems}; }
  for (const [id, v] of Object.entries(list)) {
    const f = BY_ID.get(id); if (!f) { problems.push(`모르는 기능 ${id}`); continue; }
    const s = typeof v === 'string' ? v : v?.state;
    if (!allowedOf(f).includes(s)) { problems.push(`${id}: '${s}'는 쓸 수 없음(${allowedOf(f).join('/')}), 기본값 ${f.def}`); continue; }
    states[id] = s;
  }
  return {states, problems};
}

// 주소 덮어쓰기(점검용): ?rel_<id>=<state>
export function applyOverrides(states, search) {
  const out = {...states}, p = new URLSearchParams(search || '');
  for (const [k, v] of p) { if (!k.startsWith('rel_')) continue; const f = BY_ID.get(k.slice(4)); if (f && allowedOf(f).includes(v)) out[f.id] = v; }
  return out;
}

// 실제로 쓰는 상태: 개발 모드(?dev=1)·개발 설정에서는 hidden을 보인다
export function effective(state, f, {dev = false, devConfig = false} = {}) {
  if (f.kind === 'fixed') return 'live';
  if (state !== 'hidden') return state;
  if (dev) return f.kind === 'ui' ? 'live' : 'experimental';   // #36: ?dev=1에서는 숨김 기능도 지금처럼 보인다
  if (devConfig) return 'experimental';
  return 'hidden';
}

// 서버의 release.json·release.local.json을 읽는다. 실패하면 기본값(지금 화면)
export async function loadRelease({search = '', dev = false, fetchImpl = globalThis.fetch} = {}) {
  const mode = new URLSearchParams(search).get('release');   // 'live' | 'dev' | null
  const get = async url => { try { const r = await fetchImpl(url, {cache: 'no-store'}); if (!r.ok) return undefined; return await r.json(); } catch { return null; } };
  const [main, local] = await Promise.all([get('/app/release.json'), mode ? Promise.resolve(undefined) : get('/app/release.local.json')]);
  const parsed = parseRelease(main === null ? {} : main);
  if (main === undefined) parsed.problems.push('release.json 없음: 모두 기본값');
  if (main === null) parsed.problems.push('release.json을 읽지 못함: 모두 기본값');
  const devConfig = mode === 'dev' || (mode !== 'live' && !!local && typeof local === 'object' && local.apply === false);
  const states = applyOverrides(parsed.states, search);
  return {states, devConfig, problems: parsed.problems, dev, source: main ? 'file' : 'default'};
}

// 상태 묶음 → 질의 함수. optIn: 실험(ui) 기능의 켜기 칸 상태(id → bool)
export function createFeatureGate(rel) {
  const optIn = new Map();
  const eff = id => { const f = BY_ID.get(id); return f ? effective(rel.states[id] ?? f.def, f, rel) : 'live'; };
  return {
    state: eff,
    // 화면·단축키·자료 받기를 써도 되는가(ui: live 또는 실험 켜기 칸을 켬 / toggle: hidden만 아니면 칸이 보인다)
    on: id => { const s = eff(id), f = BY_ID.get(id); if (s === 'hidden') return false; if (f?.kind === 'ui' && s === 'experimental') return !!optIn.get(id); return true; },
    setOptIn: (id, v) => optIn.set(id, !!v),
    features: FEATURES,
    rel,
  };
}
