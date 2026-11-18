// 2번 방식 spike 시험 순서(확인 페이지·node 요약 공용).
// 1Q 비교 구간은 300–310·600–610초를 피한다(시작 위치·대응 창 모두 그 밖).
export const PLAN = [
  {phase: 'base', seek: 30}, {play: 1}, {wait: 15000},
  {phase: 'pause', pause: 1}, {wait: 3000},
  {phase: 'resume', play: 1}, {wait: 5000},
  {phase: 'seek-back', seek: 40}, {wait: 6000},
  {phase: 'rate2', rate: 2}, {wait: 5000},
  {phase: 'rate05', rate: .5}, {wait: 5000},
  {phase: 'rate1', rate: 1}, {wait: 4000},
  {phase: 'z150', seek: 150}, {wait: 6000},
  {phase: 'z450', seek: 450}, {wait: 6000},
  {phase: 'z775', seek: 775}, {wait: 6000},
  {phase: 'z1050', seek: 1050}, {wait: 6000},
  {phase: 'z1280', seek: 1280}, {wait: 6000},
];
export const PLAN_SEEKS = Object.fromEntries(PLAN.filter(s => s.phase && s.seek != null).map(s => [s.phase, s.seek]));
