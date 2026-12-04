// #59 3판 5.4절: 1초마다 400 ms 계산을 주 스레드/워커에서 돌릴 때 requestAnimationFrame 간격(판정에 쓰지 않음)
const busy = 'const spin = ms => { const t = performance.now(); while (performance.now() - t < ms); };';
const worker = () => new Worker(URL.createObjectURL(new Blob([busy + 'setInterval(() => spin(400), 1000);'], {type: 'text/javascript'})));
const spin = new Function(busy + 'return spin;')();

function measure(seconds) {
  return new Promise(done => {
    const gaps = [];
    let last = performance.now();
    const end = last + seconds * 1000;
    const tick = now => {
      gaps.push(now - last);
      last = now;
      if (now < end) requestAnimationFrame(tick); else done(gaps);
    };
    requestAnimationFrame(tick);
  });
}

function summary(gaps) {
  const s = [...gaps].sort((a, b) => a - b);
  return {frames: gaps.length, p50_ms: +s[Math.floor(s.length * 0.5)].toFixed(1), p95_ms: +s[Math.floor(s.length * 0.95)].toFixed(1),
          max_ms: +s[s.length - 1].toFixed(1), over50: gaps.filter(g => g > 50).length};
}

export async function run(seconds = 20) {
  const out = {};
  out.idle = summary(await measure(seconds));
  const timer = setInterval(() => spin(400), 1000);
  out.main_400ms = summary(await measure(seconds));
  clearInterval(timer);
  const w = worker();
  out.worker_400ms = summary(await measure(seconds));
  w.terminate();
  return out;
}
