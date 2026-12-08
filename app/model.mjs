import {validateYouTube} from './yt_core.mjs';
export const VERSION = 1;
export const MAX_INTERPOLATION_GAP = 2.5;
export const clone = value => JSON.parse(JSON.stringify(value));
export const stamp = time => Math.round(time * 25) / 25;
export const clamp = value => Math.max(0, Math.min(1, value));
// 자동 팀 구분 설정(사용자 지정): 우리 팀이 어느 색 군집인지, 팀 색. teamFix(쿼터별)는 자동 추적 ID 단위 수동 팀 지정.
export const TEAM_VALUES = ['team1', 'team2', 'gk', 'other', 'unknown'];
export const TEAM_FIX_KEY = /^[a-z0-9-]{1,30}\|\d{1,4}:\d{1,6}$/;   // '자료 버전|좌표 구간:추적 ID' (예: auto-board-v4|3:17)
// 팀 색 기본값: 롤롤FC(team1) = 분홍, 상대(team2) = 실제 상의색 흰색. palette 2 = 이 기본값으로 이전을 마친 자료.
export const TEAM_PALETTE = 2;
export const OLD_TEAM_DEFAULTS = {team1: '#4fc3f7', team2: '#ff7043'};   // palette 1(이전 기본색: 파랑·주황)
export function freshTeams() { return {ours: null, palette: TEAM_PALETTE, colors: {team1: '#ff5fa2', team2: '#ffffff', gk: '#ffe14d', other: '#c9c9c9'}}; }
// 사용자가 아는 실제 구장 치수(m, 선택). 입력하면 dev가 경기장 보정을 그 값으로 고정해 다시 맞춘다(앱은 저장·표시만).
export const FIELD_KEYS = ['length', 'width', 'box_depth', 'box_width', 'circle_r'];
export function freshField() { return Object.fromEntries(FIELD_KEYS.map(k => [k, null])); }
// #23 경기 구분: 기본 경기(원스FC 2026.11.01, 1–4Q)는 인자 없이 지금과 같은 자료를 만든다. 다른 경기는 경기 목록(app/auto/matches.json)에서 온다
export const DEFAULT_MATCH = Object.freeze({id: 'lollolfc-wons-2026-11-01', quarters: Object.freeze([1, 2, 3, 4])});
export function freshProject(match = DEFAULT_MATCH) {
  return {version: VERSION, match: match.id, teams: freshTeams(), field: freshField(),
      quarters: Object.fromEntries(match.quarters.map(q => [q, {frames: [], scenes: [], tactics: [], camera: {enabled: true, x: .5, y: .5, width: .82, height: .72},
      cameraFrames: [], teamFix: {}, fieldCalib: []}]))};
}
export function frameAt(quarter, time) {
  time = stamp(time);
  const frames = [...quarter.frames].sort((a,b) => a.time-b.time);
  const exact = frames.find(f => Math.abs(f.time-time) < .021);
  const previous = [...frames].reverse().find(f => f.time < time-.021);
  const next = frames.find(f => f.time > time+.021);
  const result = exact ? clone(exact.positions) : [];
  const present = new Set(result.map(position => position.id));
  const interpolate = (left,right) => {
    if (!left || !right || right.time-left.time > MAX_INTERPOLATION_GAP) return;
    const rightById = new Map(right.positions.map(position => [position.id,position]));
    const ratio = (time-left.time)/(right.time-left.time);
    for (const start of left.positions) {
      const end = rightById.get(start.id);
      if (!end || present.has(start.id) || start.team !== end.team || start.number !== end.number) continue;
      result.push({...clone(start),x:start.x+(end.x-start.x)*ratio,y:start.y+(end.y-start.y)*ratio,predicted:true});
      present.add(start.id);
    }
  };
  if (exact) interpolate(previous,next); else interpolate(previous,next);
  if (result.length) return {kind: result.some(position => position.predicted) ? (exact ? 'recorded-with-prediction' : 'interpolated') : 'recorded', positions: result, time: exact?.time ?? time};
  return {kind: 'empty', positions: [], time};
}
export function putFrame(quarter, time, positions) {
  const t = stamp(time);
  const next = quarter.frames.filter(f => Math.abs(f.time-t) >= .021);
  next.push({time:t, positions:clone(positions)});
  quarter.frames = next.sort((a,b) => a.time-b.time);
}
export function makeTactic(quarter, time, positions, name, id) {
  if (!positions.length) throw Error('먼저 이 시각에 위치를 기록해 주세요.');
  const tactic = {id, name, anchor:stamp(time), positions:clone(positions), arrows:[]};
  quarter.tactics.push(tactic);
  return tactic;
}
export class History {
  constructor(limit=60) { this.limit=limit; this.past=[]; this.future=[]; }
  push(value) { this.past.push(clone(value)); if(this.past.length>this.limit)this.past.shift(); this.future=[]; }
  undo(value) { if(!this.past.length)return null; this.future.push(clone(value)); return this.past.pop(); }
  redo(value) { if(!this.future.length)return null; this.past.push(clone(value)); return this.future.pop(); }
  clear() {this.past=[];this.future=[];}
}
const object = value => value && typeof value==='object' && !Array.isArray(value);
const check = (value, message) => { if(!value) throw Error(message); };
function text(value, max, name, empty=true) {
  check(typeof value==='string' && value.length<=max && (empty || value.trim()), `${name} 형식이 잘못됐습니다.`);
  return value;
}
function id(value) { check(typeof value==='string' && /^[a-zA-Z0-9_-]{1,80}$/.test(value), 'ID 형식이 잘못됐습니다.'); return value; }
function number(value,min,max,label) { check(typeof value==='number' && Number.isFinite(value) && value>=min && value<=max, `${label} 범위를 확인해 주세요.`);return value; }
function angle(value,label) { return value == null ? null : number(value,0,360,label); }
function list(value,max,label) {check(Array.isArray(value)&&value.length<=max,`${label} 개수/형식이 잘못됐습니다.`);return value;}
function unique(items, field) {check(new Set(items.map(v=>v[field])).size===items.length,'중복된 ID 또는 시각이 있습니다.');return items;}
function positions(value) {
  return unique(list(value,60,'위치').map(p=>{
    check(object(p),'위치 항목이 잘못됐습니다.');
    check(['home','away','ball'].includes(p.team),'팀을 확인해 주세요.');
    const label=text(p.number,3,'번호',false);
    check(p.team==='ball'?label==='공':/^\d{1,2}$/.test(label),'선수 번호는 두 자리 숫자여야 합니다.');
    return {id:id(p.id),team:p.team,number:label,x:number(p.x,0,1,'가로 좌표'),y:number(p.y,0,1,'세로 좌표'),predicted:p.predicted===true,heading:angle(p.heading,'진행 방향'),gaze:angle(p.gaze,'시야 방향')};
  }),'id');
}
export function camera(value) {
  const source = value || {};
  return {enabled: source.enabled !== false, x: number(source.x ?? .5, 0, 1, '카메라 가로 위치'), y: number(source.y ?? .5, 0, 1, '카메라 세로 위치'),
      width: number(source.width ?? .82, .1, 1, '카메라 가로 범위'), height: number(source.height ?? .72, .1, 1, '카메라 세로 범위')};
}
function teams(value) {
  const t = freshTeams();
  if (value == null) return t;
  check(object(value), '팀 설정 형식이 잘못됐습니다.');
  check(value.ours == null || ['team1', 'team2'].includes(value.ours), '우리 팀 지정이 잘못됐습니다.');
  t.ours = value.ours ?? null;
  // 이전(한 번만): palette 표시가 없는 자료에서 이전 기본색과 정확히 같은 색만 새 기본색으로 바꾼다. 사용자가 고른 다른 색은 그대로.
  const migrate = value.palette !== TEAM_PALETTE;
  for (const k of ['team1', 'team2', 'gk', 'other']) {
    const c = value.colors?.[k];
    if (c == null) continue;
    check(typeof c === 'string' && /^#[0-9a-fA-F]{6}$/.test(c), '팀 색 형식이 잘못됐습니다.');
    if (!(migrate && OLD_TEAM_DEFAULTS[k] && c.toLowerCase() === OLD_TEAM_DEFAULTS[k])) t.colors[k] = c;
  }
  // 사용자가 지정한 팀 이름(선택). 없으면 화면 기본 이름(롤롤FC/상대)을 쓴다. 자료 키(team1/team2)는 그대로다.
  if (value.names != null) {
    check(object(value.names), '팀 이름 형식이 잘못됐습니다.');
    for (const k of ['team1', 'team2']) {
      const n = value.names[k];
      if (n == null) continue;
      check(typeof n === 'string' && n.trim().length > 0 && n.trim().length <= 40, '팀 이름은 1–40자여야 합니다.');
      (t.names ??= {})[k] = n.trim();
    }
  }
  return t;
}
function teamFix(value) {
  if (value == null) return {};
  check(object(value) && Object.keys(value).length <= 20000, '팀 지정 기록 형식이 잘못됐습니다.');
  const out = {};
  for (const [k, v] of Object.entries(value)) { check(TEAM_FIX_KEY.test(k) && TEAM_VALUES.includes(v), '팀 지정 기록 항목이 잘못됐습니다.'); out[k] = v; }
  return out;
}
// #34 선수 신원 사람 보정(선택 필드, 하위 호환): quarters[q].identityFixes = [{key, fromFrame, toFrame, number, position, team, at, ms}]
// key = 'auto-board-v4|좌표 구간:추적 ID'(teamFix와 같은 꼴). fromFrame–toFrame(포함) 동안 그 추적에만 적용한다.
// toFrame은 저장할 때의 추적 끝으로 고정한다(자료를 다시 만들어도 사람 보정 범위가 몰래 늘지 않게). 없으면 필드를 만들지 않는다.
export const POSITIONS = ['GK', 'DF', 'MF', 'FW', 'LB', 'CB', 'RB', 'LWB', 'RWB', 'DM', 'CM', 'AM', 'LM', 'RM', 'LW', 'RW', 'CF', 'ST'];
export function identityFixes(value) {
  return list(value, 5000, '선수 보정 기록').map(f => {
    check(object(f) && TEAM_FIX_KEY.test(f.key), '선수 보정 기록 형식이 잘못됐습니다.');
    const from = number(f.fromFrame, 0, 200000, '보정 시작 프레임'), to = number(f.toFrame, 0, 200000, '보정 끝 프레임');
    check(Number.isInteger(from) && Number.isInteger(to) && to >= from, '보정 범위가 잘못됐습니다.');
    check(f.number == null || (Number.isInteger(f.number) && f.number >= 0 && f.number <= 99), '등번호는 0–99입니다.');
    check(f.position == null || POSITIONS.includes(f.position), '포지션 값이 잘못됐습니다.');
    check(f.team == null || f.team === 'team1' || f.team === 'team2', '팀 값이 잘못됐습니다.');
    const out = {key: f.key, fromFrame: from, toFrame: to, number: f.number ?? null, position: f.position ?? null, team: f.team ?? null, at: number(f.at, 0, 1e14, '보정 시각')};
    if (f.ms != null) out.ms = number(f.ms, 0, 600000, '보정 소요 시간');
    return out;
  });
}
// #33(#28 결정) 저장한 A–B 구간(선택 필드, 하위 호환): quarters[q].ranges = [{id, name, a, b, color}]. color = 색 번호 0–5.
// 없으면 필드를 만들지 않는다(예전 프로젝트·내보내기 그대로). version은 올리지 않는다.
export function ranges(value, duration = 7200) {
  return unique(list(value, 200, '저장 구간').map(r => {
    check(object(r), '저장 구간 형식이 잘못됐습니다.');
    const a = number(r.a, 0, duration + .1, '구간 시작'), b = number(r.b, 0, duration + .1, '구간 끝');
    check(b > a, '구간 끝은 시작보다 뒤여야 합니다.');
    check(Number.isInteger(r.color) && r.color >= 0 && r.color <= 5, '구간 색 번호는 0–5입니다.');
    return {id: id(r.id), name: text(r.name, 100, '구간 이름', false), a, b, color: r.color};
  }), 'id');
}
// #26 코치 지시(선택 필드, 하위 호환): quarters[q].notes = [{id, name, t0, t1, follow:[{key, from}], items:[{kind:'ring'}|{kind:'move', pts:[[X,Y],[X,Y]], link}], color, at}]
// 좌표는 경기장 지면 m(선수 자료 ground_X_m·ground_Y_m과 같은 원점·방향). follow.key는 선수 자료 추적 키('좌표 구간:추적 ID'). 분석 원본은 바꾸지 않는다.
export const NOTE_TRACK_KEY = /^\d{1,4}:\d{1,6}$/;
export function notes(value, duration = 7200) {
  return unique(list(value, 200, '코치 지시').map(n => {
    check(object(n), '코치 지시 형식이 잘못됐습니다.');
    const t0 = number(n.t0, 0, duration + .1, '지시 시작'), t1 = number(n.t1, 0, duration + .1, '지시 끝');
    check(t1 > t0 && t1 - t0 <= 120, '지시 표시 구간을 확인해 주세요.');
    const follow = list(n.follow || [], 50, '지시 따라가기').map(f => {
      check(object(f) && typeof f.key === 'string' && NOTE_TRACK_KEY.test(f.key), '따라가기 추적 형식이 잘못됐습니다.');
      return {key: f.key, from: number(f.from, 0, duration + .1, '이어 붙인 시각')};
    });
    const items = list(n.items, 20, '지시 그림').map(it => {
      check(object(it) && (it.kind === 'ring' || it.kind === 'move'), '지시 그림 종류가 잘못됐습니다.');
      if (it.kind === 'ring') return {kind: 'ring'};
      const pts = list(it.pts, 2, '화살표 점'); check(pts.length === 2, '화살표 점은 2개입니다.');
      return {kind: 'move', pts: pts.map(p => {
        check(Array.isArray(p) && p.length === 2, '화살표 점 형식 오류');
        return [number(p[0], -100, 250, '화살표 좌표'), number(p[1], -150, 150, '화살표 좌표')];
      }), link: it.link === true};
    });
    check(items.length > 0, '지시에 그림이 없습니다.');
    check(typeof n.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(n.color), '지시 색 형식이 잘못됐습니다.');
    // #53 사용자가 끊은 자동 이음(그 추적 키로는 자동으로 넘어가지 않음). 없으면 필드를 만들지 않는다
    const autoSkip = list(n.autoSkip || [], 50, '끊은 자동 이음').map(k => { check(typeof k === 'string' && NOTE_TRACK_KEY.test(k), '끊은 자동 이음 형식이 잘못됐습니다.'); return k; });
    return {id: id(n.id), name: text(n.name ?? '', 100, '지시 이름'), t0, t1, follow, items, color: n.color, at: number(n.at, 0, 1e14, '지시 저장 시각'), ...(autoSkip.length ? {autoSkip} : {})};
  }), 'id');
}
export function validateProject(raw, videos, match = DEFAULT_MATCH) {
  const dflt=match.id===DEFAULT_MATCH.id;
  check(object(raw)&&raw.version===VERSION&&raw.match===match.id&&object(raw.quarters),dflt?'이 예제의 프로젝트 JSON이 아닙니다.':'이 경기의 프로젝트 JSON이 아닙니다.');
  const project=freshProject(match);
  project.teams=teams(raw.teams);
  if(raw.youtube!=null)project.youtube=validateYouTube(raw.youtube); // #40 YouTube 링크 ↔ 쿼터 대응(선택 필드, 하위 호환)
  project.field=freshField();
  if(raw.field!=null){check(object(raw.field),'구장 치수 형식이 잘못됐습니다.');for(const k of FIELD_KEYS){const v=raw.field[k];if(v!=null)project.field[k]=number(v,1,200,'구장 치수');}}
  check(Object.keys(raw.quarters).length===match.quarters.length,dflt?'쿼터 1–4 정보가 필요합니다.':`쿼터 ${match.quarters.join('·')} 정보가 필요합니다.`);
  for(const q of match.quarters) {
    const source=raw.quarters[q];check(object(source),'쿼터 정보가 없습니다.');
    const duration=videos.find(v=>v.quarter===q)?.duration || 7200;
    const time=v=>number(v,0,duration+.1,'영상 시각');
    project.quarters[q]={
      camera: camera(source.camera),
      teamFix: teamFix(source.teamFix),
      ...(source.identityFixes != null ? {identityFixes: identityFixes(source.identityFixes)} : {}),
      ...(source.ranges != null ? {ranges: ranges(source.ranges, duration)} : {}),
      ...(source.notes != null ? {notes: notes(source.notes, duration)} : {}),
      fieldCalib: list(source.fieldCalib || [], 200, '재보정 기록').map(c => {
        check(object(c), '재보정 기록 형식 오류');
        return {time: time(c.time), points: list(c.points, 30, '재보정 점').map(p => {
          check(object(p), '재보정 점 형식 오류');
          return {name: text(p.name, 60, '기준점 이름', false), x: number(p.x, 0, 1280, '화면 x'), y: number(p.y, 0, 720, '화면 y')};
        })};
      }),
      cameraFrames: unique(list(source.cameraFrames || [], 5000, '카메라 기록').map(frame => {
        check(object(frame), '카메라 기록 형식 오류');
        return {time: time(frame.time), ...camera(frame)};
      }), 'time').sort((a,b) => a.time-b.time),
      frames:unique(list(source.frames,5000,'위치 기록').map(f=>{check(object(f),'키프레임 형식 오류');return {time:time(f.time),positions:positions(f.positions)};}),'time').sort((a,b)=>a.time-b.time),
      scenes:unique(list(source.scenes,1000,'장면').map(s=>{
        check(object(s),'장면 형식 오류');
        return {id:id(s.id),time:time(s.time),title:text(s.title,100,'장면 이름',false),tag:text(s.tag,30,'태그'),note:text(s.note,2000,'메모')};
      }),'id'),
      tactics:unique(list(source.tactics,200,'작전').map(t=>{
        check(object(t),'작전 형식 오류');
        return {id:id(t.id),name:text(t.name,100,'작전 이름',false),anchor:time(t.anchor),positions:positions(t.positions),arrows:list(t.arrows,200,'동선').map(a=>{
          check(object(a),'동선 형식 오류');return {x1:number(a.x1,0,1,'동선'),y1:number(a.y1,0,1,'동선'),x2:number(a.x2,0,1,'동선'),y2:number(a.y2,0,1,'동선')};
        })};
      }),'id')
    };
  }
  return project;
}
