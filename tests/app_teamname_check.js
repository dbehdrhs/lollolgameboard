// 팀색 마무리 실제 앱 확인: 공 바깥 빛 색(하늘색), 팀 설정 패널 이름(롤롤FC/상대, 사용자 지정 이름 우선). 임시 프로필의 localStorage만 쓴다.
(async () => {
  const ARG = __CHECK_ARG__ || {};
  const KEY = 'lollolfc-local-mvp-v1', T = ARG.t || 179;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(30); } throw Error('timeout ' + label); };
  const M = await import('/app/model.mjs');
  const states = {
    default: null,
    named: (() => { const p = M.freshProject(); p.teams.names = {team1: '우리FC', team2: '원스FC'}; M.putFrame(p.quarters[1], 30, [{id: 'home-6', team: 'home', number: '6', x: .4, y: .5}]); return {project: p, quarter: 1, time: 77.7, viewMode: '2d'}; })(),
  };
  const out = {width: innerWidth};
  for (const [name, st] of Object.entries(states)) {
    try { if (st) localStorage.setItem(KEY, JSON.stringify(st)); else localStorage.removeItem(KEY); } catch (e) { out[name] = {error: 'storage ' + e.message}; continue; }
    document.getElementById('tn-frame')?.remove();
    const fr = Object.assign(document.createElement('iframe'), {id: 'tn-frame', src: '/?tn=' + name});
    fr.style.cssText = `position:fixed;inset:0;width:${innerWidth}px;height:${innerHeight}px;z-index:99999;border:0;background:#10191e`;
    document.body.append(fr);
    await wait(() => fr.contentDocument?.getElementById('video')?.readyState >= 2, name + ' video');
    const d = fr.contentDocument, W = fr.contentWindow, $ = id => d.getElementById(id), v = $('video');
    const saved = (() => { try { return JSON.parse(W.localStorage.getItem(KEY) || 'null'); } catch { return 'blocked'; } })();
    const panel = $('auto-team-panel');
    const r = {
      panelNames: [...panel.querySelectorAll('[data-team-name]')].map(e => `${e.tagName.toLowerCase()}:${e.textContent}`),
      oursOptions: [...$('team-ours').options].map(o => `${o.value}=${o.textContent}`),
      leftoverTeam12: [...panel.querySelectorAll('button,option,label')].filter(e => /팀[12](?!\()/.test(e.textContent)).map(e => e.textContent.slice(0, 30)),
      legendBall: ['.auto-marker.ball.legend:not(.low):not(.interp)', '.auto-marker.ball.low.legend', '.auto-marker.ball.interp.legend'].map(s => { const e = d.querySelector('.position-legend ' + s); return e ? W.getComputedStyle(e).boxShadow : null; }),
      savedNames: saved?.project?.teams?.names ?? null, savedTime: saved?.time ?? null, savedFrames: saved?.project?.quarters?.[1]?.frames?.length ?? null,
    };
    if (!$('auto-team').checked) $('auto-team').click();
    $('time-input').value = T; $('seek').click();
    await wait(() => !v.seeking && Math.abs(v.currentTime - T) < .06, 'seek');
    await sleep(700);
    const balls = [...d.querySelectorAll('#pitch .auto-marker.ball:not(.legend)')];
    r.pitchBalls = balls.slice(0, 3).map(b => W.getComputedStyle(b).boxShadow);
    r.pitchBallCount = balls.length;
    r.panelHidden = panel.hidden;
    r.trackOptions = [...$('team-fix-id').options].slice(1, 4).map(o => o.textContent);
    r.layout = {docW: d.documentElement.scrollWidth, viewW: W.innerWidth};
    out[name] = r;
  }
  return out;
})()
