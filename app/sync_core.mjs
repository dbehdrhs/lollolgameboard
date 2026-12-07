// #23 여러 시점 영상의 경기 시간 정렬. 화면 없이 계산만 한다.
// 자료 구조(경기 → 쿼터 → 영상 → 구간):
//   {match_id, quarters: [{q, ref, videos: [{id, file, fps, duration, segments: [{src_start, src_end, offset, method, status, score}]}]}]}
// 경기 시간 = 기준 영상(ref)의 영상 시각. 영상 시각 s의 경기 시간 = s + offset(그 구간). 편집 없는 영상은 구간 1개.
// status: 'ref'(기준 자신) | 'auto'(자동 확정) | 'manual'(사람 기준점) | 'uncertain'(자동 실패, 수동 기준점 필요)

export const FRAME_TOL = 1e-6;
const USABLE = new Set(['ref', 'auto', 'manual']);

/** 영상 1개 쿼터(지금 1–4Q 자료)를 같은 구조로 감싼다. 경기 시간 = 영상 시각. */
export function singleVideoQuarter(q, video) {
  const id = video.id ?? `q${q}`;
  return {q, ref: id, videos: [{...video, id, segments: [{src_start: 0, src_end: video.duration, offset: 0, method: 'ref', status: 'ref'}]}]};
}

/** 영상 시각 s → {t: 경기 시간, seg} | null(구간 밖). */
export function toMatch(video, s) {
  const seg = video.segments.find(g => s >= g.src_start - FRAME_TOL && s < g.src_end);
  return seg ? {t: s + seg.offset, seg} : null;
}

/** 경기 시간 t → {s: 영상 시각, seg, usable} | null(그 영상이 덮지 않음: 시작 전·끝난 뒤·편집으로 잘림). */
export function toVideo(video, t) {
  for (const seg of video.segments) {
    if (typeof seg.offset !== 'number') continue;   // offset 모르는 구간은 경기 시간에 놓을 수 없다
    const s = t - seg.offset;
    if (s >= seg.src_start - FRAME_TOL && s < seg.src_end) return {s, seg, usable: USABLE.has(seg.status)};
  }
  return null;
}

/** 시각 s에 가장 가까운 프레임 번호와 그 프레임 시각(고정 fps 가정. 가변 프레임률은 프레임 시각표가 있어야 한다). */
export function nearestFrame(video, s) {
  const i = Math.max(0, Math.round(s * video.fps));
  return {frame: i, s: i / video.fps};
}

/** 경기 시간 t에서 쓸 수 있는 시점 수: {n, N, missing:[{id, why}]}
 *  why: 'gap'(덮지 않음이 확실) | 'uncertain'(그 시각 구간이 불확실하거나, offset 모르는 구간이 남아 덮는지 모름) */
export function coverage(quarter, t) {
  const missing = [];
  for (const v of quarter.videos) {
    const r = toVideo(v, t);
    if (!r) missing.push({id: v.id, why: v.segments.some(g => typeof g.offset !== 'number') ? 'uncertain' : 'gap'});   // 못 놓은 구간이 덮을 수도 있다
    else if (!r.usable) missing.push({id: v.id, why: 'uncertain'});
  }
  return {n: quarter.videos.length - missing.length, N: quarter.videos.length, missing};
}

/** 자료 점검: 구간 순서·겹침·필수 값. 문제 목록(빈 배열이면 통과). */
export function validateQuarter(quarter) {
  const out = [];
  const ids = new Set();
  if (!quarter.videos?.length) out.push('영상 없음');
  for (const v of quarter.videos ?? []) {
    if (ids.has(v.id)) out.push(`영상 id 중복: ${v.id}`);
    ids.add(v.id);
    if (!(v.fps > 0)) out.push(`${v.id}: fps 없음`);
    const segs = v.segments ?? [];
    if (!segs.length) out.push(`${v.id}: 구간 없음`);
    segs.forEach((g, k) => {
      if (!(g.src_end > g.src_start)) out.push(`${v.id} 구간 ${k}: 끝 ≤ 시작`);
      if (k && g.src_start < segs[k - 1].src_end - FRAME_TOL) out.push(`${v.id} 구간 ${k}: 앞 구간과 겹침`);
      if (USABLE.has(g.status) && typeof g.offset !== 'number') out.push(`${v.id} 구간 ${k}: offset 없음`);
    });
  }
  if (!ids.has(quarter.ref)) out.push(`기준 영상 ${quarter.ref} 없음`);
  return out;
}

/** 이슈 표기: 152.4초(2분 32.4초). 60초 미만은 초만. */
export function fmtSec(s, digits = 1) {
  const neg = s < 0, a = Math.abs(s), r = a.toFixed(digits).replace(/\.0+$/, '');
  if (a < 60) return `${neg ? '−' : ''}${r}초`;
  const m = Math.floor(a / 60), rest = (a - m * 60).toFixed(digits).replace(/\.0+$/, '');
  return `${neg ? '−' : ''}${r}초(${m}분${Number(rest) ? ` ${rest}초` : ''})`;
}

/** sync23 segments.json(분석 출력) → 쿼터 자료. 기준 영상 구간은 영상 전체 1개. */
export function quarterFromSegments(res, {q = 1, refId = 'A', edtId = 'B', refFps, edtFps} = {}) {
  const m = res.meta;
  const segs = res.segments.map(g => ({src_start: g.src_start, src_end: g.src_end, offset: g.offset, method: g.method,
    status: g.status === 'auto' && typeof g.offset === 'number' ? 'auto' : 'uncertain', score: g.score ?? null}));
  return {q, ref: refId, videos: [
    {id: refId, file: m.ref, fps: refFps, duration: m.ref_len_s, segments: [{src_start: 0, src_end: m.ref_len_s, offset: 0, method: 'ref', status: 'ref'}]},
    {id: edtId, file: m.edt, fps: edtFps, duration: m.edt_len_s, segments: segs},
  ]};
}
