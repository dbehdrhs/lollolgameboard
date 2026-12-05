// #40 YouTube 링크 재생기를 기존 <video>처럼 쓰게 하는 덮개(shim). 설계 docs/design/youtube-link-40.md
// YouTube 모드일 때만 video 요소의 미디어 속성(currentTime·duration·paused·playbackRate·readyState·seeking·ended·play·pause·
// requestVideoFrameCallback)을 공식 IFrame Player API 값으로 바꾸고, 같은 이름의 이벤트(loadedmetadata·play·pause·timeupdate·seeking·seeked·
// ratechange·ended)를 video 요소에 보낸다. 그래서 작전판·타임라인·A–B·단축키·오버레이 코드는 그대로 동작한다.
// 파일 모드에서는 원래 동작 그대로다. 외부 요청은 YouTube 모드를 켤 때만 생긴다(iframe_api 스크립트와 youtube-nocookie 재생기).
import {toMedia, toYouTube, nearestRate} from './yt_core.mjs';

const API_SRC = 'https://www.youtube.com/iframe_api';
const PLAYER_HOST = 'https://www.youtube-nocookie.com';
const TICK_MS = 250;
let apiPromise = null;
function loadApi(doc) {
  if (globalThis.YT?.Player) return Promise.resolve(globalThis.YT);
  if (apiPromise) return apiPromise;
  apiPromise = new Promise((resolve, reject) => {
    const prev = globalThis.onYouTubeIframeAPIReady;
    globalThis.onYouTubeIframeAPIReady = () => { prev?.(); resolve(globalThis.YT); };
    const s = doc.createElement('script'); s.src = API_SRC; s.async = true;
    s.onerror = () => { apiPromise = null; reject(Error('YouTube 재생기를 불러오지 못했습니다(인터넷 연결 확인).')); };
    doc.head.append(s);
    setTimeout(() => { if (!globalThis.YT?.Player) { apiPromise = null; reject(Error('YouTube 재생기 준비 시간이 지났습니다.')); } }, 20000);
  });
  return apiPromise;
}

export function createYouTubeMedia(video, {wrap = video.parentElement, notice = () => {}, onFail = null} = {}) {
  const doc = video.ownerDocument, P = HTMLMediaElement.prototype, V = HTMLVideoElement.prototype;
  const native = name => Object.getOwnPropertyDescriptor(P, name) || Object.getOwnPropertyDescriptor(V, name);
  const S = {on: false, player: null, id: null, offset: 0, ready: false, duration: 0, rate: 1, paused: true, ended: false, seeking: false, seekTarget: null, seekStarted: 0,
    timer: 0, lastState: -1, muted: false, holdPaused: false, seekRetried: false, playTry: 0, wantControls: video.hasAttribute('controls'), frames: 0};
  const holder = doc.createElement('div'); holder.className = 'yt-holder'; holder.hidden = true;
  const slot = doc.createElement('div'); holder.append(slot);
  let slotEl = doc.createElement('div'); slot.append(slotEl);
  wrap.insertBefore(holder, wrap.firstChild);
  const fire = type => video.dispatchEvent(new Event(type));
  const ytTime = () => { try { return S.player?.getCurrentTime?.() || 0; } catch { return 0; } };

  // ---- 속성 덮기(YouTube 모드에서만 다른 값) ----
  const def = (name, get, set) => {
    const d = native(name);
    Object.defineProperty(video, name, {configurable: true, enumerable: true,
      get() { return S.on ? get() : d.get ? d.get.call(video) : d.value; },
      set(v) { if (S.on && set) set(v); else if (d.set) d.set.call(video, v); }});
  };
  def('currentTime', () => (S.seeking && S.seekTarget != null ? S.seekTarget : toMedia(ytTime(), S.offset)), v => seek(Number(v)));
  def('duration', () => (S.ready && S.duration > 0 ? S.duration + S.offset : NaN));
  def('paused', () => S.paused);
  def('ended', () => S.ended);
  def('seeking', () => S.seeking);
  def('readyState', () => (S.ready && S.duration > 0 ? 4 : 0));
  def('playbackRate', () => S.rate, v => setRate(Number(v)));
  def('defaultPlaybackRate', () => S.rate, () => {});
  def('videoWidth', () => 1280);
  def('videoHeight', () => 720);
  def('currentSrc', () => `https://www.youtube.com/watch?v=${S.id}`);
  // 기본 컨트롤: YouTube 모드에서는 늘 꺼 두고(투명한 video가 위에 있으므로), 앱이 바라는 값은 기억했다가 파일 모드로 돌아갈 때 쓴다
  def('controls', () => false, v => { S.wantControls = !!v; });
  const nativePlay = P.play, nativePause = P.pause;
  video.play = function () {
    if (!S.on) return nativePlay.call(video);
    if (!S.player) return Promise.reject(Error('YouTube 재생기가 준비되지 않았습니다.'));
    S.holdPaused = false; S.playTry = 0; S.player.playVideo(); setTimeout(retryPlay, 1500); return Promise.resolve();
  };
  // 아직 한 번도 재생하지 않은 재생기(-1·5)가 첫 명령을 놓치는 일이 있다(점검에서 5번 중 1번) → 1.5초마다 최대 3번 다시
  function retryPlay() {
    if (!S.on || S.holdPaused || !S.player) return;
    if (S.playTry >= 3) {
      const st = S.player.getPlayerState?.();
      if (st !== 1 && st !== 3) notice('재생이 시작되지 않으면 영상을 한 번 눌러 주세요(휴대폰 브라우저는 재생기를 직접 눌러야 할 때가 있습니다).');
      return;
    } const st = S.player.getPlayerState?.();
    if (st === -1 || st === 5 || st === 2) {
      S.playTry++;
      if (st !== 2) unblock();
      S.player.playVideo();
      setTimeout(retryPlay, 1500);
    }
  }
  // 브라우저가 소리 있는 자동 재생을 막으면 재생기가 '시작 전'(-1)에 머물고 탐색·재생 명령을 받지 않는다 → 음소거로 시작(자동 재생 허용 조건)하고 알린다
  function unblock() {
    if (S.muted) return; S.muted = true;
    try { S.player.mute(); } catch {}
    notice('브라우저가 소리 있는 자동 재생을 막아 음소거로 재생합니다. 소리는 YouTube 재생기 설정이나 다시 재생으로 켤 수 있습니다.');
  }
  video.pause = function () { if (!S.on) return nativePause.call(video); S.holdPaused = true; S.player?.pauseVideo(); };
  // 화면 갱신 콜백: 파일 모드는 원래 rVFC, YouTube 모드는 rAF(metadata.mediaTime = 현재 미디어 시각). 모드를 바꿀 때 기다리던 콜백을 옮긴다
  const nativeRVFC = V.requestVideoFrameCallback, nativeCancel = V.cancelVideoFrameCallback;
  const pending = new Map(); let nextId = 1;
  const runner = (id, cb) => (now, meta) => { if (!pending.has(id)) return; pending.delete(id); cb(now, meta); };
  function schedule(id, cb) {
    const run = runner(id, cb);
    if (S.on || !nativeRVFC) {
      const h = requestAnimationFrame(now => run(now, {mediaTime: video.currentTime, presentedFrames: ++S.frames, presentationTime: now, expectedDisplayTime: now, width: 1280, height: 720}));
      pending.set(id, {cb, kind: 'raf', h});
    }
    else { const h = nativeRVFC.call(video, run); pending.set(id, {cb, kind: 'rvfc', h}); }
  }
  if (nativeRVFC) {
    video.requestVideoFrameCallback = cb => { const id = nextId++; schedule(id, cb); return id; };
    video.cancelVideoFrameCallback = id => { const p = pending.get(id); if (!p) return; pending.delete(id); if (p.kind === 'raf') cancelAnimationFrame(p.h); else nativeCancel?.call(video, p.h); };
  }
  function moveCallbacks() {
    for (const [id, p] of [...pending]) { if (p.kind === 'raf') cancelAnimationFrame(p.h); else nativeCancel?.call(video, p.h); pending.delete(id); schedule(id, p.cb); }
  }

  // ---- 재생기 상태 → video 이벤트 ----
  function onState(e) {
    const st = e.data;   // -1 시작 전, 0 끝, 1 재생, 2 정지, 3 버퍼링, 5 대기
    if (st === 1 && S.holdPaused) {
      setTimeout(() => {
        if (S.holdPaused) S.player.pauseVideo();
      }, 250);
      return;
    } // 정지 중 탐색이 재생을 시작시키면(YouTube 동작) 다시 멈춘다. 곧바로 멈추면 처음 재생기가 '시작 전'에 굳는다(점검 실측) → 0.25초 뒤
    if (st === 1) { S.ended = false; if (S.paused) { S.paused = false; fire('play'); } fire('playing'); }
    else if (st === 2 || st === 5) { if (!S.paused) { S.paused = true; fire('pause'); } }
    else if (st === 0) { if (!S.paused) { S.paused = true; fire('pause'); } S.ended = true; fire('ended'); }
    S.lastState = st;
    if (!S.duration) { const d = S.player.getDuration?.() || 0; if (d > 0) { S.duration = d; fire('durationchange'); } }
  }
  function tick() {
    if (!S.on || !S.player) return;
    if (S.seeking) {
      const t = toMedia(ytTime(), S.offset);
      if (!S.seekRetried && Math.abs(t - S.seekTarget) >= 1.0 && performance.now() - S.seekStarted > 1200) {   // 첫 탐색을 놓치면 한 번 더(시작 전에 굳었으면 음소거로 깨운 뒤)
        S.seekRetried = true; const st = S.player.getPlayerState?.(); if (st === -1 || st === 5) { unblock(); S.player.playVideo(); } S.player.seekTo(toYouTube(S.seekTarget, S.offset), true); }
      else if (Math.abs(t - S.seekTarget) < 1.0 || performance.now() - S.seekStarted > 4000) { S.seeking = false; S.seekTarget = null; fire('timeupdate'); fire('seeked'); }
    } else if (!S.paused) fire('timeupdate');
  }
  function seek(t) {
    if (!S.player || !Number.isFinite(t)) return;
    const d = video.duration, target = Math.max(0, Number.isFinite(d) ? Math.min(d, t) : t);
    S.seeking = true; S.seekTarget = target; S.seekStarted = performance.now(); S.ended = false; S.seekRetried = false;
    { const st = S.player.getPlayerState?.(); if (S.paused && (st === -1 || st === 5)) S.holdPaused = true; }   // 한 번도 재생하지 않은 재생기만 탐색이 재생을 시작시킨다(YouTube 동작) → 그때만 다시 멈춤
    fire('seeking');
    S.player.seekTo(toYouTube(target, S.offset), true);
  }
  function setRate(r) {
    if (!Number.isFinite(r) || r <= 0) return;
    const n = nearestRate(r); S.rate = n; S.player?.setPlaybackRate?.(n); fire('ratechange');
  }

  async function useYouTube(id, {offset = 0, start = 0} = {}) {
    const YT = await loadApi(doc);
    nativePause.call(video);
    if (!S.on) { S.wantControls = video.hasAttribute('controls'); video.removeAttribute('controls'); video.removeAttribute('src'); video.load(); }
    S.on = true; S.id = id; S.offset = offset; S.ready = false; S.duration = 0; S.paused = true; S.ended = false; S.seeking = false; S.seekTarget = null; S.holdPaused = false;
    wrap.classList.add('yt-on'); doc.documentElement.classList.add('yt-mode'); holder.hidden = false;
    moveCallbacks();
    clearInterval(S.timer); S.timer = setInterval(tick, TICK_MS);
    await new Promise((resolve, reject) => {
      const ready = () => {
        S.ready = true; S.rate = 1;
        const wait = Date.now(), poll = () => {
          S.duration = S.player.getDuration?.() || 0;
          if (S.duration > 0 || Date.now() - wait > 8000) { fire('loadedmetadata'); fire('loadeddata'); fire('canplay'); if (start > 0) seek(start); resolve(); }
          else setTimeout(poll, 100);
        };
        poll();
      };
      const onError = e => {
        const msg = {2: '링크의 영상 ID가 잘못됐습니다.', 5: '이 브라우저에서 재생할 수 없는 영상입니다.', 100: '영상이 없거나 비공개입니다.', 101: '영상 주인이 다른 사이트 재생을 막았습니다.',
            150: '영상 주인이 다른 사이트 재생을 막았습니다.'}[e.data] || `YouTube 재생 오류(${e.data})`;
        const err = Object.assign(Error(msg), {code: e.data});
        if (S.ready && onFail) onFail(err);
        reject(err);
      }; // 준비 뒤 오류(재생 중)도 부른 쪽이 처리(다시 시도·로컬 파일)
      if (S.player) { S.player.cueVideoById({videoId: id, startSeconds: 0}); S._onError = onError; ready(); return; }
      S._onError = onError;
      S.player = new YT.Player(slotEl, {videoId: id, host: PLAYER_HOST, width: '100%', height: '100%',
        playerVars: {controls: 0, disablekb: 1, fs: 0, rel: 0, playsinline: 1, iv_load_policy: 3, enablejsapi: 1, origin: location.origin},
        events: {onReady: ready, onStateChange: onState, onError: e => S._onError?.(e), onPlaybackRateChange: e => { S.rate = e.data; fire('ratechange'); }}});
    });
  }
  function useFile() {
    if (!S.on) return;
    try { S.player?.pauseVideo(); } catch {}
    S.on = false; clearInterval(S.timer); holder.hidden = true; wrap.classList.remove('yt-on'); doc.documentElement.classList.remove('yt-mode');
    video.toggleAttribute('controls', S.wantControls);
    moveCallbacks(); fire('pause');
  }
  // 재생기를 버리고 새로 만든다(오류 5 같은 일시 오류 뒤 다시 시도)
  function reset() { try { S.player?.destroy(); } catch {} S.player = null; slot.replaceChildren(); const n = doc.createElement('div'); slot.append(n); slotEl = n; S.ready = false; }
  return {useYouTube, useFile, reset, active: () => S.on, id: () => S.id, offset: () => S.offset, rawTime: ytTime, player: () => S.player, holder};
}
