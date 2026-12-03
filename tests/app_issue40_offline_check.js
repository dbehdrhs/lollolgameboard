// #40 인터넷(외부 이름 풀이)이 막힌 상태에서 링크 재생 → 안내 후 로컬 파일로 돌아감. analysis_probe 기본(외부 차단)으로 실행.
// __CHECK_ARG__ = {}
(async () => {
  const $ = id => document.getElementById(id), v = $('video'), sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, n = 600) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(50); } return false; };
  const fails = [], ok = (c, m) => { if (!c) fails.push(m); };
  await wait(() => v.readyState >= 2 && v.duration > 0); await sleep(500);
  $('yt-link').closest('details').open = true; $('yt-link').value = 'https://youtu.be/laD1_TPChw8'; $('yt-play').click();
  const t0 = performance.now();
  const back = await wait(() => !window.__yt.active() && /오류|못했|시간|연결/.test($('notice').textContent) && $('yt-stop').hidden && v.readyState >= 2, 600);
  const out = {back, ms: Math.round(performance.now() - t0), notice: $('notice').textContent, src: decodeURIComponent(v.currentSrc).split('/').pop(), controls: v.hasAttribute('controls'), holderHidden: window.__yt.holder.hidden};
  ok(back && /1Q/.test(out.src) && out.controls && out.holderHidden, '로컬 파일로 돌아가고 안내');
  out.fails = fails; out.pass = !fails.length; return out;
})()
