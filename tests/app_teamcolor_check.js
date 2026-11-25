// 팀 색(롤롤 분홍·상대 흰색) 실제 앱 확인: 기본 / 이전 기본색 저장 / 사용자 지정색 세 경우. 임시 프로필의 localStorage만 쓴다.
(async () => {
  const ARG = __CHECK_ARG__ || {};
  const KEY = 'lollolfc-local-mvp-v1', T = ARG.t || 179;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const M = await import('/app/model.mjs');
  const rgb = c => c;
  const states = {
    default: null,
    oldDefault: (() => { const p = M.freshProject(); M.putFrame(p.quarters[1], 30, [{id: 'home-6', team: 'home', number: '6', x: .4, y: .5}]); p.teams = {ours: 'team1', colors: {team1: '#4fc3f7', team2: '#ff7043', gk: '#ffe14d', other: '#c9c9c9'}}; return {project: p, quarter: 1, time: 123.4, viewMode: '2d'}; })(),
    custom: (() => { const p = M.freshProject(); p.teams = {palette: 2, ours: null, colors: {team1: '#00c853', team2: '#3949ab', gk: '#ffe14d', other: '#c9c9c9'}}; return {project: p, quarter: 1, time: 50, viewMode: '2d'}; })(),
  };
  const out = {width: innerWidth};
  for (const [name, st] of Object.entries(states)) {
    try { if (st) localStorage.setItem(KEY, JSON.stringify(st)); else localStorage.removeItem(KEY); } catch (e) { out[name] = {error: 'storage ' + e.message}; continue; }
    document.getElementById('tc-frame')?.remove();
    const fr = Object.assign(document.createElement('iframe'), {id: 'tc-frame', src: '/?tc=' + name});
    fr.style.cssText = `position:fixed;inset:0;width:${innerWidth}px;height:${innerHeight}px;z-index:99999;border:0;background:#10191e`;
    document.body.append(fr);
    await wait(() => fr.contentDocument?.getElementById('video')?.readyState >= 2, name + ' video');
    const d = fr.contentDocument, W = fr.contentWindow, $ = id => d.getElementById(id), v = $('video');
    const saved = (() => { try { return JSON.parse(W.localStorage.getItem(KEY) || 'null'); } catch { return 'blocked'; } })();
    const cs = (sel, prop) => { const e = d.querySelector(sel); return e ? W.getComputedStyle(e)[prop] : null; };
    const r = {savedPalette: saved?.project?.teams?.palette ?? null, savedColors: saved?.project?.teams?.colors ?? null, savedTime: saved?.time ?? null,
      savedFrames: saved?.project?.quarters?.[1]?.frames?.length ?? null,
      legend: {team1: cs('#team-legend .team-team1', 'backgroundColor'), team2: cs('#team-legend .team-team2', 'backgroundColor'), border2: cs('#team-legend .team-team2', 'borderTopColor'),
        team2Radius: cs('#team-legend .team-team2', 'borderTopLeftRadius'), team1Radius: cs('#team-legend .team-team1', 'borderTopLeftRadius'),
        est: [cs('#team-legend .est', 'borderTopStyle'), cs('#team-legend .est', 'backgroundColor')], sus: cs('#team-legend .field-sus', 'opacity'), unknown: cs('#team-legend .team-unknown', 'borderTopStyle')},
      inputs: {team1: $('team-color-team1').value, team2: $('team-color-team2').value},
      buttons: [$('add-home').textContent, $('add-away').textContent]};
    const tk = d.createElement('button'); tk.className = 'token'; const ta = d.createElement('button'); ta.className = 'token away';
    $('pitch').append(tk, ta); r.tokens = {home: W.getComputedStyle(tk).backgroundColor, away: W.getComputedStyle(ta).backgroundColor, awayBorder: W.getComputedStyle(ta).borderTopColor}; tk.remove(); ta.remove();
    if (!$('auto-team').checked) $('auto-team').click();
    $('time-input').value = T; $('seek').click();
    await wait(() => !v.seeking && Math.abs(v.currentTime - T) < .06, 'seek');
    await wait(() => d.querySelectorAll('.field-layer .field-marker.person').length > 0, 'markers', 400).catch(() => {});
    await sleep(400);
    const ms = [...d.querySelectorAll('.field-layer .field-marker.person')];
    const by = {}; for (const m of ms) { const c = [...m.classList].find(x => x.startsWith('team-') && x !== 'team-manual') || 'none'; (by[c] ||= {n: 0, bg: W.getComputedStyle(m).backgroundColor, border: W.getComputedStyle(m).borderTopColor, est: 0}).n++; if (m.classList.contains('est')) by[c].est++; }
    r.field = {t: T, markers: ms.length, byTeam: by, status: $('field-status').textContent.slice(0, 50)};
    r.layout = {docW: d.documentElement.scrollWidth, viewW: W.innerWidth, legendH: $('team-legend').getBoundingClientRect().height};
    out[name] = r;
  }
  return out;
})()
