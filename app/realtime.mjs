// #60 실시간 분석(실험): 링크 재생 중인 이 탭을 화면 공유로 받아(재생기만 잘라) 사람·공을 검출하고 작전판에 팀 점으로 그린다.
// 프레임은 메모리에서만 쓰고 바로 닫는다. 추적 번호는 만들지 않는다(#58: 팀·위치 중심). 규칙은 docs/research/realtime-r5-60.md.
import {indexPlayers, hAt, FPS} from './player_core.mjs';
import {toBoard} from './field_view.mjs';
import {invertH, footGround, torsoHist, teamOf, statusLine, median, nextTurn, advance} from './realtime_core.mjs';
import {boardY} from './topview_core.mjs';

const ENGINE = '/analysis/browser/realtime_r1.mjs', CORE = '/analysis/browser/detect_core.mjs';
const PERSON_SIZE = 560, PERSON_MS = 200, BALL_MS = 500;   // #56–#57 결정: 사람 5 fps, 공 4칸 2 fps(2판: 마감 기준, docs/research/realtime-r5-60.md 2.1절)
const now = () => performance.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));

export function createRealtime({video, yt, pitch, button, statusEl, getQuarter, dev = false, calOverride = null, base = '/app/'}) {
  const layer = document.createElement('div');
  layer.className = 'rt-layer';
  layer.setAttribute('aria-hidden', 'true');
  pitch.append(layer);
  let engine = null, core = null, run = null;
  const data = new Map();   // 쿼터 → {ix, ym, shift, dims, centers}

  async function quarterData(q) {
    if (data.has(q)) return data.get(q);
    const get = url => fetch(url).then(r => (r.ok ? r.json() : null)).catch(() => null);
    const index = await get(base + 'auto-v5/index.json');
    const clip = index?.clips?.find(c => c.quarter === q);
    const [players, field, teams] = await Promise.all([get(base + `auto-v5/players-q${q}.json`), clip ? get(base + 'auto-v5/' + clip.file) : null, get(base + `auto/teams-q${q}.json`)]);
    const d = {ix: players ? indexPlayers(players) : null, ym: field?.y_map || null, shift: +field?.y_shift || 0, dims: field?.dims_assumed || null, centers: teams?.centers || null};
    data.set(q, d);
    return d;
  }

  function draw(points, ball, d) {
    const els = points.filter(p => p.g).map(p => {
      const [u, v] = toBoard(p.g[0], boardY(p.g[1], d.ym, d.shift), d.dims);
      const el = document.createElement('span');
      el.className = `auto-marker person field-marker team team-${p.team}`;
      el.style.left = `${u * 100}%`; el.style.top = `${v * 100}%`;
      return el;
    });
    if (ball?.g) {
      const [u, v] = toBoard(ball.g[0], boardY(ball.g[1], d.ym, d.shift), d.dims);
      const el = document.createElement('span');
      el.className = 'auto-marker ball field-marker';
      el.style.left = `${u * 100}%`; el.style.top = `${v * 100}%`;
      els.push(el);
    }
    layer.replaceChildren(...els);
  }

  async function loop(r) {
    let points = [], ball = null, nextP = now(), nextB = now();
    while (!r.stopped) {
      const kind = nextTurn(nextP, nextB), due = kind === 'b' ? nextB : nextP;
      if (due > now()) { await sleep(due - now()); continue; }
      const got = r.reader.take();
      if (!got) { await sleep(5); continue; }
      const t0 = now();
      // 프레임 시각: 꺼낸 시각이 아니라 도착 시각에 맞춘다(1판은 약 1프레임 앞섰다, 2.1절)
      const vt = video.currentTime - (t0 - got.at) / 1000, q = getQuarter(), f = Math.round(vt * FPS);
      engine.drawFrame(got.f);
      got.f.close();
      const d = await quarterData(q);
      const h = r.cal === 'offline' && d.ix ? hAt(d.ix, f) : null, hInv = h && invertH(h);
      const ms = {};
      if (kind === 'b') {
        nextB = advance(nextB, BALL_MS, t0);
        const b = engine.ball(await engine.detect('tile2x2', core.MODEL_INPUT));
        ms.det = now() - t0;
        r.ballAt.push(now());
        ball = b && hInv && d.dims ? {g: footGround([b[0], b[1], b[0], b[1]], hInv)} : null;
      } else {
        nextP = advance(nextP, PERSON_MS, t0);
        const P = engine.persons(await engine.detect('full', PERSON_SIZE));
        ms.det = now() - t0;
        r.personAt.push(now());
        const t1 = now();
        points = P.map(b => {
          const w = b[2] - b[0], hh = b[3] - b[1];
          const px = engine.regionPixels(b[0] + 0.25 * w, b[1] + 0.18 * hh, b[0] + 0.75 * w, b[1] + 0.48 * hh);
          return {team: teamOf(px && torsoHist(px), d.centers), g: hInv && d.dims ? footGround(b, hInv) : null};
        });
        ms.col = now() - t1;
      }
      if (r.stopped) break;
      const t2 = now();
      draw(points, ball, d);
      ms.draw = now() - t2;
      const lat = (now() - got.at) / 1000, r2 = x => Math.round(x * 100) / 100;
      r.log.push({t: Math.round(now() - r.startedAt), k: kind, vt: r2(vt), q, f, lat: Math.round(lat * 1000) / 1000, cal: h ? r.cal : 'none',
        ms: Object.fromEntries(Object.entries(ms).map(([k, v]) => [k, Math.round(v * 10) / 10])),
        p: kind === 'p' ? points.map(p => [p.team, p.g && p.g.map(r2)]) : undefined, b: kind === 'b' ? ball?.g?.map(r2) ?? null : undefined});
      if (r.log.length % 5 === 0) status(r);
    }
  }

  function fps(times) {
    const w = times.filter(t => t > now() - 10000);
    return w.length > 1 ? (w.length - 1) / ((w.at(-1) - w[0]) / 1000) : null;
  }

  function status(r) {
    const lats = r.log.slice(-25).map(x => x.lat), cal = r.log.at(-1)?.cal || 'none';
    statusEl.textContent = statusLine({latencyS: median(lats), personFps: fps(r.personAt), ballFps: fps(r.ballAt), cal, dev,
      detail: `프레임 ${r.log.length} · 지연 최대 ${Math.max(...lats).toFixed(2)}초`});
  }

  async function start() {
    if (run) return;
    if (!yt?.active()) { statusEl.textContent = '링크 재생 중일 때만 쓸 수 있습니다'; return; }
    statusEl.textContent = '공유 창에서 이 탭을 고르세요. 화면은 저장하지 않습니다.';
    let stream;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({video: {frameRate: 30, width: {ideal: 1280}, height: {ideal: 720}}, audio: false, preferCurrentTab: true, selfBrowserSurface: 'include'});
    } catch (error) {
      statusEl.textContent = '화면 공유를 시작하지 못했습니다';
      return;
    }
    const track = stream.getVideoTracks()[0];
    try { await track.cropTo(await CropTarget.fromElement(yt.holder.querySelector('iframe'))); } catch {}
    try { await track.applyConstraints({width: {ideal: 1280}, height: {ideal: 720}, frameRate: 30}); } catch {}
    if (!engine) {
      statusEl.textContent = '검출 모델을 불러오는 중';
      try {
        [engine, core] = await Promise.all([import(ENGINE), import(CORE)]);
        await engine.load();
      } catch (error) {
        engine = null;
        track.stop();
        statusEl.textContent = '검출 모델을 불러오지 못했습니다';
        return;
      }
    }
    const r = run = {track, reader: engine.startReader(track), stopped: false, log: [], personAt: [], ballAt: [], cal: calOverride || 'offline', startedAt: now()};
    track.addEventListener('ended', stop);
    pitch.classList.add('rt-on');
    button.textContent = '실시간 분석 멈춤';
    button.setAttribute('aria-pressed', 'true');
    loop(r).catch(error => { statusEl.textContent = '실시간 분석이 멈췄습니다'; console.warn(error); stop(); });
  }

  function stop() {
    const r = run;
    if (!r) return;
    run = null;
    r.stopped = true;
    r.reader.stop();
    r.track.stop();
    layer.replaceChildren();
    pitch.classList.remove('rt-on');
    button.textContent = '실시간 분석 시작';
    button.setAttribute('aria-pressed', 'false');
    statusEl.textContent = r.log.length ? '멈췄습니다. 다시 시작할 수 있습니다.' : '';
    last = r;
  }

  let last = null;
  button.addEventListener('click', () => (run ? stop() : start()));
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  return {start, stop, running: () => !!run, log: () => (run || last)?.log || []};
}
