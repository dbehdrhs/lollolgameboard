"""#60 실시간 R5 측정 단계 파일(scripts/tab_capture_spike.py steps 입력). 규칙은 docs/research/realtime-r5-60.md 0.2절.

  python3 -m analysis.realtime_r5_steps <시작 초> <초> <출력 steps.json> [--none]
  → python3 scripts/tab_capture_spike.py steps <steps.json> --serve realtime --allow-youtube --out analysis/work/tab-capture/<폴더>

단계: 앱(?dev=1) → 실시간 분석 켜기 칸 → 링크 재생 → 표본기(rAF 간격·힙 10초마다) → '실시간 분석 시작'(사용자 동작) → 시작 시각 맞춤 → 대기 → 멈춤·결과(r5.json).
화면 캡처 단계는 넣지 않는다.
"""
import json
import sys

from analysis.realtime_r1_steps import open_yt, align

start, seconds, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
none = '--none' in sys.argv
url = 'http://127.0.0.1:8768/?dev=1' + ('&rtcal=none' if none else '')
enable = """(() => { const c = document.getElementById('feat-realtime-analysis'); if (c && !c.checked) c.click();
  return JSON.stringify({opt: !!c, checked: c?.checked, button: !document.getElementById('rt-start').closest('[data-feat-off]')}); })()"""
sampler = """(() => { const s = self.__samp = {gaps: [], heap: []}; let last = performance.now();
  const tick = t => { s.gaps.push(Math.round((t - last) * 10) / 10); last = t; if (!s.stop) requestAnimationFrame(tick); }; requestAnimationFrame(tick);
  s.timer = setInterval(() => s.heap.push([Math.round(performance.now()), performance.memory?.usedJSHeapSize ?? null]), 10000);
  return 'sampling'; })()"""
press = "(() => { document.getElementById('rt-start').click(); return 'clicked'; })()"
# 시작 버튼 뒤 모델을 불러오고 첫 결과가 나올 때까지 기다린다(최대 60초)
ready = """(async () => { for (let i = 0; i < 600 && !(self.__rt.log().length > 0); i++) await new Promise(r => setTimeout(r, 100));
  return JSON.stringify({running: self.__rt.running(), frames: self.__rt.log().length, status: document.getElementById('rt-status').textContent}); })()"""
mark = "(() => { self.__samp.gaps.length = 0; self.__samp.heap.length = 0; self.__mark = self.__rt.log().length; return String(self.__mark); })()"
finish = """(() => { const s = self.__samp; s.stop = true; clearInterval(s.timer); const status = document.getElementById('rt-status').textContent;
  const layerPoints = document.querySelectorAll('.rt-layer .auto-marker').length; self.__rt.stop();
  return JSON.stringify({status, layerPoints, mark: self.__mark, log: self.__rt.log().slice(self.__mark), gaps: s.gaps, heap: s.heap}); })()"""
steps = [{'nav': url}, {'sleep': 3000}, {'eval': enable, 'out': 'enable.json'}, {'eval': open_yt(start), 'out': 'open.json'}, {'sleep': 8000},
         {'eval': press, 'out': 'press.json', 'gesture': True}, {'eval': ready, 'out': 'ready.json'}, {'eval': align(start), 'out': 'align.json'},
         {'eval': sampler, 'out': 'sampler.json'}, {'eval': mark, 'out': 'mark.json'}, {'sleep': seconds * 1000}, {'eval': finish, 'out': 'r5.json'}]
json.dump(steps, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
