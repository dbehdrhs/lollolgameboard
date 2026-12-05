// #39 경기 이벤트 1판(규칙 기반, 실험): events-qN.json(analysis/events.py)을 화면 글로 바꾸는 순수 함수. 규칙은 docs/research/events-39.md
export const EVENT_KIND = {
  pass: {glyph: '●', name: '패스'},
  // #39 뺏김은 정확도 50%(E1 6/12)라 개발 모드(?dev=1)에서만 보인다. 자료에는 남긴다
  turnover: {glyph: '✕', name: '공 뺏김', devOnly: true, devNote: '정확도 50%(사용자 확인 6/12), 2판 개선 대상'},
  shot: {glyph: '▲', name: '슛 후보'},
};
export const DEFAULT_NAMES = {team1: '롤롤FC', team2: '상대'};
export const SEEK_LEAD = 1.0;   // 이벤트를 누르면 1초 앞에서 보여 준다(일어나는 순간을 보게)
const ARROW = {left: '←', right: '→'};

export const teamName = (team, names = {}) => names[team] || DEFAULT_NAMES[team] || '팀 모름';
// 0.1초로 먼저 반올림한 뒤 분·초로 나눈다(59.97초가 00:60.0이 되지 않게)
export const mmss = t => {
  const tenths = Math.round(Math.max(0, t) * 10);
  return `${String(Math.floor(tenths / 600)).padStart(2, '0')}:${(tenths % 600 / 10).toFixed(1).padStart(4, '0')}`;
};
// 초 + 분·초(이슈 시각 표기)
export const secText = t => { const m = Math.floor(t / 60), s = +(t - m * 60).toFixed(1); return `${+t.toFixed(1)}초(${m ? `${m}분 ` : ''}${s}초)`; };

// 시각 t의 소유 조각(없으면 null). possession: [t0, t1, team|null, key] 시간순
export function possessionAt(doc, t) {
  const p = doc?.possession || [];
  let lo = 0, hi = p.length - 1;
  while (lo <= hi) {
    const m = (lo + hi) >> 1;
    if (p[m][1] <= t) lo = m + 1; else if (p[m][0] > t) hi = m - 1; else return {t0: p[m][0], t1: p[m][1], team: p[m][2], key: p[m][3]};
  }
  return null;
}
// 화면에 쓸 자료: 서비스 모드에서는 devOnly 종류(공 뺏김)를 뺀다. 원 자료는 바꾸지 않는다
export function viewDoc(doc, {dev = false} = {}) {
  if (!doc || dev || !Array.isArray(doc.events)) return doc;
  return {...doc, events: doc.events.filter(e => !EVENT_KIND[e.type]?.devOnly)};
}
// 개발 모드 표식·상태에 붙이는 근거 글(신뢰도·공 근거·종류 안내)
export const devDetail = e => `신뢰도 ${e.conf} · 공 ${e.ball === 'obs' ? '실측' : '추정 포함'}${EVENT_KIND[e.type]?.devNote ? ` · ${EVENT_KIND[e.type].devNote}` : ''}`;
// t 이전(같거나) within초 안의 마지막 이벤트
export function lastEvent(doc, t, within = 8) {
  const ev = doc?.events || [];
  for (let i = ev.length - 1; i >= 0; i--) { if (ev[i].t <= t + 1e-6) return t - ev[i].t <= within ? ev[i] : null; }
  return null;
}
export function nextEvent(doc, t, dir) {
  const ev = doc?.events || [];
  if (dir > 0) return ev.find(e => e.t > t + 0.05) || null;
  for (let i = ev.length - 1; i >= 0; i--) if (ev[i].t < t - 0.05) return ev[i];
  return null;
}
export function directionText(doc, names = {}) {
  const d = doc?.attack?.board_direction;
  if (!d || !d.team1 || !d.team2) return '공격 방향 모름';
  return `공격 방향 ${teamName('team1', names)} ${ARROW[d.team1]} · ${teamName('team2', names)} ${ARROW[d.team2]}`;
}
export function eventText(e, names = {}, format = mmss) {
  const k = EVENT_KIND[e.type]; if (!k) return '';
  const who = e.type === 'turnover' ? `${teamName(e.lost, names)} → ${teamName(e.team, names)}` : teamName(e.team, names);
  return `${k.glyph} ${k.name} ${who} ${format(e.t)}`;
}
// 서비스 화면 한 줄: 경기 자료만(소유 팀·최근 이벤트·공격 방향). 신뢰도·근거는 dev만
export function statusText(doc, t, names = {}, {dev = false, format = mmss} = {}) {
  if (!doc) return '';
  const p = possessionAt(doc, t), e = lastEvent(doc, t);
  const parts = [`공 소유 ${p ? (p.team ? teamName(p.team, names) : '팀 모름') : '—'}`];
  if (e) parts.push(`최근 ${eventText(e, names, format)}`);
  parts.push(directionText(doc, names));
  if (dev && e) parts.push(devDetail(e));
  if (dev && doc.params) parts.push(`r ${doc.params.r} m · v ${doc.params.v} m/s`);
  return parts.join(' · ');
}
// 확인 페이지 주장 문장(3절). 팀은 색 이름으로
export const CHECK_NAMES = {team1: '빨강 팀(롤롤FC, 분홍 조끼 포함)', team2: '흰 팀(상대)'};
const SIDE = {left: '화면 왼쪽', right: '화면 오른쪽'};
export function claimText(it, names = CHECK_NAMES) {
  if (it.type === 'direction') return `${it.quarter}Q 동안 ${teamName(it.team, names)}은 ${SIDE[it.dir]} 골문 쪽으로 공격한다`;
  if (it.type === 'pass') return `${teamName(it.team, names)}이 같은 팀에게 패스한다`;
  if (it.type === 'turnover') return `${teamName(it.lost, names)}이 공을 잃고 ${teamName(it.team, names)}이 공을 가진다`;
  if (it.type === 'shot') return `${teamName(it.team, names)}이 골문 쪽으로 슛(또는 강한 크로스)을 한다`;
  return '';
}
export const resultString = (marks, prefix = 'E1') => prefix + ':' + marks.map(m => m || '_').join('');
// 결과 문자열 → 종류별 정밀도(맞음/(맞음+아님))
export function precision(items, code) {
  const s = String(code).replace(/^[A-Z]+\d*:/, '');
  const out = {};
  items.forEach((it, i) => {
    const m = s[i], r = out[it.type] || (out[it.type] = {o: 0, x: 0, q: 0, n: 0});
    r.n++; if (m === 'o') r.o++; else if (m === 'x') r.x++; else if (m === '?') r.q++;
  });
  for (const r of Object.values(out)) r.precision = r.o + r.x ? +(r.o / (r.o + r.x)).toFixed(3) : null;
  return out;
}
