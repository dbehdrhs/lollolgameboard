// #38 영상 전체 화면 + 미니맵. 영상 칸(.video-wrap)을 전체 화면으로 만들고, 그동안 작전판(#pitch) 노드를 미니맵 칸으로 옮겨 그대로 쓴다(다시 그리지 않음).
// 나오면 원래 자리로 돌려놓는다. 위치·크기·보이기는 이 브라우저(localStorage)에 기억한다.

export const SIZES = {small: 0.22, normal: 0.28, large: 0.36};   // 영상 칸 너비 대비
export const SIZES_TALL = {small: 0.45, normal: 0.6, large: 0.8}; // 세로 화면(휴대폰 세로): 영상이 가운데 띠만 차지해 아래가 비므로 크게
export const SIZE_ORDER = ['small', 'normal', 'large'];
export const SIZE_NAME = {small: '작게', normal: '보통', large: '크게'};
export const SAFE_BOTTOM = 88;   // 아래쪽 영상 기본 컨트롤 띠(재생·탐색 막대) 자리: 미니맵이 들어가지 않는다
export const EDGE = 8, BAR_H = 26, MIN_W = 150, STEP = 16, BIG_STEP = 64;
export const STORE_KEY = 'lollolfc.minimap.v1';

// 미니맵 크기(px). 판은 105:68, 위에 끌기 띠. 세로가 모자라면(가로 휴대폰) 줄인다
export function sizeFor(size, W, H, barH = BAR_H, top = EDGE) {
  const table = H > W ? SIZES_TALL : SIZES;
  let w = Math.max(MIN_W, W * (table[size] || table.normal));
  w = Math.min(w, W - 2 * EDGE);
  const maxH = H - SAFE_BOTTOM - top - EDGE;
  if (w * 68 / 105 + barH > maxH) w = Math.max(80, (maxH - barH) * 105 / 68);
  return {w: Math.round(w), h: Math.round(w * 68 / 105 + barH)};
}
// 화면 안·컨트롤 띠 위로 가둔다. top = 위쪽 전체 화면 도구(끝내기 등) 아래(겹쳐서 잘못 누르지 않게)
export function clampRect(r, W, H, top = EDGE) {
  const x = Math.min(Math.max(EDGE, r.x), Math.max(EDGE, W - EDGE - r.w));
  const y = Math.min(Math.max(top, r.y), Math.max(top, H - SAFE_BOTTOM - r.h));
  return {...r, x, y};
}
// 기본 자리: 가운데 아래(컨트롤 띠 바로 위)
export const defaultRect = (w, h, W, H, top = EDGE) => clampRect({x: (W - w) / 2, y: H - SAFE_BOTTOM - h, w, h}, W, H, top);
// 저장값 {fx, fy}(미니맵 가운데의 화면 비율) → 자리. 없으면 기본
export function placeFor(saved, w, h, W, H, top = EDGE) {
  if (!saved || !Number.isFinite(saved.fx) || !Number.isFinite(saved.fy)) return defaultRect(w, h, W, H, top);
  return clampRect({x: saved.fx * W - w / 2, y: saved.fy * H - h / 2, w, h}, W, H, top);
}
export const toSaved = (r, W, H) => ({fx: +((r.x + r.w / 2) / W).toFixed(4), fy: +((r.y + r.h / 2) / H).toFixed(4)});
export function readStore(storage) {
  try { const v = JSON.parse(storage?.getItem(STORE_KEY) || 'null'); return v && typeof v === 'object' ? v : {}; } catch { return {}; }
}

export function createMinimap({wrap, video, pitch, fsBtn, notice = () => {}, storage = globalThis.localStorage, enabled = () => true}) {   // enabled: #47 기능 스위치
  const doc = wrap.ownerDocument;
  const supported = !!(wrap.requestFullscreen || wrap.webkitRequestFullscreen) && doc.fullscreenEnabled !== false;
  const fsEl = () => doc.fullscreenElement || doc.webkitFullscreenElement || null;
  let state = {size: 'normal', pos: null, hidden: false, ...readStore(storage)};
  if (!SIZES[state.size]) state.size = 'normal';
  const save = () => { try { storage?.setItem(STORE_KEY, JSON.stringify(state)); } catch {} };

  if (!supported) { if (fsBtn) fsBtn.hidden = true; return {supported, toggle() {}, active: () => false, state: () => ({...state})}; }
  // 영상 기본 컨트롤의 전체 화면은 영상만 띄워 미니맵을 겹칠 수 없다 → 숨기고 같은 진입(단추·두 번 누르기·F)으로 모은다
  video.setAttribute('controlslist', [video.getAttribute('controlslist'), 'nofullscreen'].filter(Boolean).join(' '));

  const box = doc.createElement('div');
  box.className = 'minimap'; box.hidden = true; box.tabIndex = 0;
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', '미니맵(작전판). 방향키로 옮기기, Shift+방향키는 크게 옮기기');
  box.innerHTML = '<div class="mm-bar"><span class="mm-grip" aria-hidden="true">⠿ 미니맵</span><button type="button" data-act="size" title="미니맵 크기 바꾸기(작게·보통·크게)"></button><button type="button" data-act="reset" title="가운데 아래로 되돌리기">가운데로</button></div><div class="mm-slot"></div>';
  const bar = box.querySelector('.mm-bar'), slot = box.querySelector('.mm-slot'), sizeBtn = box.querySelector('[data-act=size]');
  const fsBar = doc.createElement('div');
  fsBar.className = 'fs-bar'; fsBar.hidden = true;
  fsBar.setAttribute('role', 'group'); fsBar.setAttribute('aria-label', '전체 화면 도구');
  fsBar.innerHTML = '<button type="button" data-act="mm" aria-keyshortcuts="M"></button><button type="button" data-act="exit" aria-keyshortcuts="F Escape">전체 화면 끝내기</button>';
  const mmBtn = fsBar.querySelector('[data-act=mm]');
  wrap.append(box, fsBar);
  const home = doc.createComment('pitch-home');   // 작전판 원래 자리 표시

  let rect = null, on = false;
  const dims = () => { const r = wrap.getBoundingClientRect(); return [r.width, r.height]; };
  const topOf = () => (fsBar.hidden ? EDGE : fsBar.offsetTop + fsBar.offsetHeight + 6);
  function layout() {
    if (!on) return;
    box.hidden = state.hidden;
    const [W, H] = dims(), top = topOf(), {w, h} = sizeFor(state.size, W, H, bar.offsetHeight || BAR_H, top);
    box.style.width = `${w}px`;
    const realH = box.hidden ? h : box.getBoundingClientRect().height || h;   // 테두리·띠 실제 높이까지(컨트롤 띠 자리 0 px 침범)
    rect = placeFor(state.pos, w, realH, W, H, top);
    Object.assign(box.style, {left: `${rect.x}px`, top: `${rect.y}px`});
    sizeBtn.textContent = SIZE_NAME[state.size]; sizeBtn.setAttribute('aria-label', `미니맵 크기: ${SIZE_NAME[state.size]}`);
    mmBtn.textContent = state.hidden ? '미니맵 보이기' : '미니맵 숨기기';
  }
  function moveTo(x, y, persist = true) {
    const [W, H] = dims();
    rect = clampRect({...rect, x, y}, W, H, topOf());
    box.style.left = `${rect.x}px`; box.style.top = `${rect.y}px`;
    if (persist) { state.pos = toSaved(rect, W, H); save(); }
  }
  function enter() {
    if (on) return; on = true;
    pitch.before(home); slot.append(pitch);
    wrap.classList.add('fs-on'); fsBar.hidden = false; layout();
  }
  function leave() {
    if (!on) return; on = false;
    home.replaceWith(pitch);
    wrap.classList.remove('fs-on'); box.hidden = true; fsBar.hidden = true;
  }
  function onChange() {
    const el = fsEl();
    if (el === wrap) enter(); else leave();
    // 브라우저가 영상 자체를 전체 화면으로 띄운 경우(controlslist를 모르는 브라우저): 영상 칸으로 바꿔 본다
    if (el === video) (doc.exitFullscreen?.() || Promise.resolve()).then(() => request()).catch(() => {});
    fsBtn?.setAttribute('aria-pressed', String(el === wrap));
    if (fsBtn) fsBtn.textContent = el === wrap ? '전체 화면 끝내기' : '전체 화면';
  }
  function request() {
    const p = (wrap.requestFullscreen || wrap.webkitRequestFullscreen).call(wrap);
    return Promise.resolve(p).catch(err => { notice('전체 화면으로 들어가지 못했습니다. 브라우저가 막았을 수 있습니다.'); throw err; });
  }
  const exit = () => (doc.exitFullscreen || doc.webkitExitFullscreen)?.call(doc);
  const toggle = () => (fsEl() === wrap ? exit() : request().catch(() => {}));
  const toggleMap = () => { if (!on) return false; state.hidden = !state.hidden; save(); layout(); if (!state.hidden) box.focus({preventScroll: true}); return true; };

  doc.addEventListener('fullscreenchange', onChange);
  doc.addEventListener('webkitfullscreenchange', onChange);
  new ResizeObserver(() => layout()).observe(wrap);
  fsBtn?.addEventListener('click', toggle);
  video.addEventListener('dblclick', e => { if (!enabled() && fsEl() !== wrap) return; e.preventDefault(); toggle(); });
  fsBar.addEventListener('click', e => {
    const act = e.target.closest('button')?.dataset.act;
    if (act === 'exit') exit(); else if (act === 'mm') toggleMap();
  });
  bar.addEventListener('click', e => {
    const act = e.target.closest('button')?.dataset.act;
    if (act === 'size') { state.size = SIZE_ORDER[(SIZE_ORDER.indexOf(state.size) + 1) % SIZE_ORDER.length]; save(); layout(); }
    else if (act === 'reset') { state.pos = null; save(); layout(); notice('미니맵을 가운데 아래로 되돌렸습니다.'); }
  });
  // 끌어서 옮기기: 위 띠(단추 제외)를 마우스·터치로. 판 위 조작(수동 기록 등)과 겹치지 않게 띠에서만 시작
  let drag = null;
  bar.addEventListener('pointerdown', e => {
    if (e.target.closest('button') || e.button > 0) return;
    e.preventDefault(); bar.setPointerCapture?.(e.pointerId);
    drag = {id: e.pointerId, dx: e.clientX - rect.x, dy: e.clientY - rect.y, moved: false};
    box.classList.add('mm-dragging');
  });
  bar.addEventListener('pointermove', e => {
    if (!drag || e.pointerId !== drag.id) return;
    moveTo(e.clientX - drag.dx, e.clientY - drag.dy, false); drag.moved = true;   // dx = 누른 점 − 시작 자리이므로 영상 칸 기준 좌표가 된다
  });
  const endDrag = e => {
    if (!drag || (e && e.pointerId !== drag.id)) return;
    if (drag.moved) moveTo(rect.x, rect.y, true);
    drag = null; box.classList.remove('mm-dragging');
  };
  bar.addEventListener('pointerup', endDrag); bar.addEventListener('pointercancel', endDrag);
  // 미니맵 안의 누르기가 영상 칸(선수 링·지시 그리기)으로 번지지 않게
  for (const t of ['pointerdown', 'click', 'dblclick']) box.addEventListener(t, e => e.stopPropagation());
  // 키보드: 미니맵 틀(띠 포함, 판 안 토큰 제외)에 초점이 있을 때 방향키로 옮긴다. 재생 단축키(←/→)로 번지지 않는다
  box.addEventListener('keydown', e => {
    if (e.target !== box && !bar.contains(e.target)) return;
    if (e.target.closest?.('button') && (e.key === 'Enter' || e.key === ' ')) return;
    const d = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key];
    if (!d || e.ctrlKey || e.altKey || e.metaKey) return;
    e.preventDefault(); e.stopPropagation();
    const s = e.shiftKey ? BIG_STEP : STEP;
    moveTo(rect.x + d[0] * s, rect.y + d[1] * s, true);
  });

  return {supported, toggle, toggleMap, active: () => on, rect: () => rect && {...rect}, state: () => ({...state}), box, fsBar};
}
