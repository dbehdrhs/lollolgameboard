// #40 YouTube 링크 바로 재생: 링크 해석·영상 ID ↔ 쿼터(분석 자료) 대응표·시각 변환(순수 함수). 설계 docs/design/youtube-link-40.md
// 미디어 시각(앱·작전판이 쓰는 원본 파일 시각) = YouTube 재생기 시각 + offset
export const ID_RE = /^[A-Za-z0-9_-]{11}$/;
// 알려진 대응(이 경기). 1Q는 #11절 spike 측정(docs/tab-capture-spike.md 11절): 같은 파일, 오프셋 +0.014–0.016초
export const KNOWN_LINKS = [
  {id: 'laD1_TPChw8', quarter: 1, offset: 0.015, source: 'docs/tab-capture-spike.md 11절 측정'},
];
export const MAX_OFFSET = 30;
export const YT_RATES = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];

export function parseYouTubeId(text) {
  const s = String(text || '').trim();
  if (ID_RE.test(s)) return s;
  let u;
  try { u = new URL(s); } catch { return null; }
  const host = u.hostname.replace(/^www\.|^m\.|^music\./, '');
  let id = null;
  if (host === 'youtu.be') id = u.pathname.slice(1).split('/')[0];
  else if (host === 'youtube.com' || host === 'youtube-nocookie.com') {
    if (u.pathname === '/watch') id = u.searchParams.get('v');
    else { const m = u.pathname.match(/^\/(?:embed|shorts|live|v)\/([^/?#]+)/); id = m ? m[1] : null; }
  }
  return id && ID_RE.test(id) ? id : null;
}
// 링크의 시작 시각(t=90, t=1m30s, start=90)
export function parseStart(text) {
  let u; try { u = new URL(String(text).trim()); } catch { return 0; }
  const v = u.searchParams.get('t') || u.searchParams.get('start');
  if (!v) return 0;
  if (/^\d+(\.\d+)?$/.test(v)) return +v;
  const m = v.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/);
  return m ? (+(m[1] || 0)) * 3600 + (+(m[2] || 0)) * 60 + (+(m[3] || 0)) : 0;
}
// 프로젝트 저장 링크(project.youtube.links) + 알려진 대응. 프로젝트 쪽이 먼저
export function allLinks(project) {
  const own = project?.youtube?.links || [];
  return [...own, ...KNOWN_LINKS.filter(k => !own.some(o => o.id === k.id))];
}
export const linkFor = (project, id) => allLinks(project).find(l => l.id === id) || null;
export const linkForQuarter = (project, q) => allLinks(project).find(l => l.quarter === q) || null;
export const toMedia = (ytTime, offset = 0) => ytTime + offset;
export const toYouTube = (mediaTime, offset = 0) => Math.max(0, mediaTime - offset);
// 배속: YouTube가 허용하는 값 가운데 가장 가까운 것
export function nearestRate(r, rates = YT_RATES) {
  return rates.reduce((a, b) => (Math.abs(b - r) < Math.abs(a - r) ? b : a), rates[0]);
}
// 프로젝트 JSON youtube 필드 검사(선택 필드, 하위 호환). 잘못되면 Error
export function validateYouTube(value) {
  if (value == null) return undefined;
  if (typeof value !== 'object' || !Array.isArray(value.links)) throw Error('YouTube 링크 정보가 잘못됐습니다.');
  if (value.links.length > 40) throw Error('YouTube 링크는 40개까지 저장할 수 있습니다.');
  const seen = new Set();
  const links = value.links.map(l => {
    if (!l || !ID_RE.test(l.id) || seen.has(l.id)) throw Error('YouTube 영상 ID가 잘못됐거나 겹칩니다.');
    seen.add(l.id);
    if (l.quarter != null && ![1, 2, 3, 4].includes(l.quarter)) throw Error('YouTube 링크의 쿼터는 1–4여야 합니다.');
    const offset = l.offset == null ? 0 : Number(l.offset);
    if (!Number.isFinite(offset) || Math.abs(offset) > MAX_OFFSET) throw Error(`YouTube 오프셋은 ±${MAX_OFFSET}초 안이어야 합니다.`);
    return {id: l.id, quarter: l.quarter ?? null, offset: Math.round(offset * 1000) / 1000};
  });
  return {links};
}
