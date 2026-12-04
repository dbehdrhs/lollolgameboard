// 앱 점검 스크립트 공통 도우미. 점검 식의 __CHECK_LIB__ 자리에 analysis_probe appcheck가 이 식을 그대로 넣는다.
// 점검마다 새로 평가되므로 fails 배열은 점검 하나에만 쓰인다. 쓰는 이름만 꺼낸다: const {sleep, wait} = __CHECK_LIB__;
(() => {
  const $ = id => document.getElementById(id), v = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  // 대기 횟수(30 ms 단위)와 조건식 예외 삼킴은 점검마다 달라 고를 수 있게 한다
  const makeWait = (n0, swallow = false) => async (p, label, n = n0) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch (e) { if (!swallow) throw e; } await sleep(30); } throw Error('timeout ' + label); };
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  const vis = el => { if (!el || el.closest('[hidden]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const visLive = el => { if (!el || el.closest('[hidden]') || el.closest('[data-feat-off]')) return false; const d = el.closest('details:not([open])'); if (d && !el.closest('summary')) return false; const s = getComputedStyle(el); if (s.display === 'none' || s.visibility === 'hidden') return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const tabStops = () => [...document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]')].filter(el => el.tabIndex >= 0 && !el.disabled && vis(el) && el.id !== 'video' && !el.closest('#tokens') && !el.closest('[inert]')).length;
  const external = () => performance.getEntriesByType('resource').map(e => e.name).filter(n => !n.startsWith(location.origin));
  return {$, sleep, wait, makeWait, seek, fails, ok, vis, visLive, tabStops, external};
})()
