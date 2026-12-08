// #23 여러 경기: 경기 목록(app/auto/matches.json, python3 -m analysis.sync23 matches)과 경기별 저장 키·영상 목록. 화면 없이 계산만 한다.
// 경기 목록: {matches: [{id, title, quarters: [{q, sync}], data?}]}. sync = app/auto/ 안 시점 자료 파일(sync_core.mjs 구조의 quarter를 담음).
// data: true = 분석 자료가 app/auto/<id>/(작전판 v4·팀)와 app/auto/<id>/v5/(경기장 좌표)에 있다(#64). 시각·프레임은 기준 시점(A) 25fps 격자.
// 기본 경기(원스FC)는 목록에 없고, 저장 키·영상 목록(/api/videos)이 지금 그대로다.
import {DEFAULT_MATCH} from './model.mjs';

const ID = /^[A-Za-z0-9_-]{1,40}$/;
const FILE = /^[A-Za-z0-9_.-]{1,80}\.json$/;

/** 경기 목록 자료 → {matches, problems}. 틀린 항목은 빼고 알린다. */
export function parseMatches(doc) {
  const matches = [], problems = [], seen = new Set();
  const list = doc && typeof doc === 'object' && Array.isArray(doc.matches) ? doc.matches : null;
  if (!list) return {matches, problems: ['matches 없음']};
  for (const m of list) {
    const id = m?.id;
    if (typeof id !== 'string' || !ID.test(id) || id === DEFAULT_MATCH.id || seen.has(id)) { problems.push(`경기 id 오류: ${id}`); continue; }
    const qs = Array.isArray(m.quarters) ? m.quarters.filter(x => Number.isInteger(x?.q) && x.q >= 1 && x.q <= 9 && typeof x.sync === 'string' && FILE.test(x.sync)) : [];
    if (!qs.length || qs.length !== m.quarters.length || new Set(qs.map(x => x.q)).size !== qs.length) { problems.push(`${id}: 쿼터 오류`); continue; }
    seen.add(id);
    matches.push({id, title: typeof m.title === 'string' && m.title.trim() ? m.title.trim().slice(0, 100) : id,
      quarters: qs.map(x => ({q: x.q, sync: x.sync})).sort((a, b) => a.q - b.q), ...(m.data === true ? {data: true} : {})});
  }
  return {matches, problems};
}

/** 분석 자료 주소. 자료 없는 경기·기본 경기는 null(기본 경기는 지금 주소 그대로). */
export const matchBases = m => m?.data ? {auto: `/app/auto/${m.id}/`, v5: `/app/auto/${m.id}/v5/`} : null;

/** model.mjs의 경기 모양 {id, quarters}. */
export const matchModel = m => m ? {id: m.id, quarters: m.quarters.map(x => x.q)} : DEFAULT_MATCH;

/** 브라우저 저장 키. 기본 경기는 지금 키 그대로라 옛 저장 자료를 그대로 읽는다. */
export const storageKey = (base, id) => !id || id === DEFAULT_MATCH.id ? base : `${base}:match:${id}`;

/** 시점 자료의 기준 영상 → 영상 목록 항목(/api/videos와 같은 모양, name은 video/ 아래 경로). */
export function videoItem(q, quarter) {
  const v = quarter.videos.find(x => x.id === quarter.ref);
  return {quarter: q, name: v.file.replace(/^video\//, ''), duration: v.duration, fps: Math.round(v.fps * 1000) / 1000, width: null, height: null,
    views: quarter.videos.length};
}

/** 주소 검색 문자열에서 경기만 바꾼다(다른 인자는 그대로). 기본 경기면 match를 뺀다. */
export function matchSearch(search, id) {
  const p = new URLSearchParams(search || '');
  if (!id || id === DEFAULT_MATCH.id) p.delete('match'); else p.set('match', id);
  const s = p.toString();
  return s ? '?' + s : '';
}
