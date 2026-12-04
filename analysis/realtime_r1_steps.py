"""#56 실시간 R1 측정 단계 파일 만들기(scripts/tab_capture_spike.py steps 입력).

  python3 -m analysis.realtime_r1_steps '<phases JSON>' <시작 초> <출력 steps.json>
  예: python3 -m analysis.realtime_r1_steps '[{"name":"capture","seconds":15},{"name":"p560","seconds":30,"person":560}]' 150 /tmp/steps.json
  → python3 scripts/tab_capture_spike.py steps /tmp/steps.json --serve realtime --allow-youtube --out analysis/work/tab-capture/<폴더>

단계: 앱(?dev=1) 열기 → 링크 재생(1Q, laD1_TPChw8) → 재생 진행 확인 → 이 탭 화면 공유(사용자 동작) → 측정 → 결과(r1.json).
화면 캡처(shot) 단계는 넣지 않는다(프레임을 디스크에 남기지 않는다).
"""
import json
import sys
OPEN_YT = """(async () => {
  const $ = id => document.getElementById(id), v = $('video'), sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, n = 600) => { for (let i = 0; i < n; i++) { try { if (p()) return true; } catch {} await sleep(50); } return false; };
  await wait(() => v.readyState >= 2 && v.duration > 0);
  const yt = window.__yt; $('yt-link').closest('details').open = true;
  $('yt-link').value = 'https://youtu.be/laD1_TPChw8?t=%d'; $('yt-quarter').value = 'auto'; $('yt-play').click();
  const ready = await wait(() => yt.active() && v.readyState === 4 && v.duration > 1000 && !v.seeking);
  // 공유 전에 실제로 재생이 진행되는지 확인한다(멈춘 채 공유를 시작하면 헤드리스에서 프레임이 오지 않았다)
  const t0 = v.currentTime; let playing = false;
  for (let k = 0; k < 8 && !playing; k++) { try { await v.play(); } catch {} playing = await wait(() => v.currentTime > t0 + 1, 60); }
  const w = document.querySelector('.video-wrap');
  Object.assign(w.style, {position: 'fixed', left: '0', top: '0', width: '1280px', height: '720px', zIndex: '60', background: '#000', margin: '0', maxWidth: 'none'});
  await sleep(1500);
  const r = yt.holder.querySelector('iframe')?.getBoundingClientRect();
  return JSON.stringify({ready, playing, t0, t: v.currentTime, quarter: $('quarter').value, inner: [innerWidth, innerHeight], iframe: r && [r.x, r.y, r.width, r.height], state: yt.player?.getPlayerState?.()});
})()"""
share = """navigator.mediaDevices.getDisplayMedia({video: {frameRate: 30, width: {ideal: 1280}, height: {ideal: 720}}, audio: false, preferCurrentTab: true, selfBrowserSurface: 'include'})
  .then(s => { self.__r1stream = s; return JSON.stringify(s.getVideoTracks()[0].getSettings()); }, e => 'share failed: ' + e)"""
# 공유 뒤 재생 시각을 구간 시작으로 맞추고 진행을 확인한 다음 잰다(#58: 실행마다 구간이 어긋나지 않게)
ALIGN = """(async () => {
  const v = document.getElementById('video'), sleep = ms => new Promise(r => setTimeout(r, ms));
  v.currentTime = %d; for (let i = 0; i < 200 && v.seeking; i++) await sleep(50);
  try { await v.play(); } catch {}
  const t0 = v.currentTime; for (let i = 0; i < 200 && v.currentTime < t0 + 0.5; i++) await sleep(50);
  return JSON.stringify({t: v.currentTime});
})()"""
finish = "self.__r1p.then(r => JSON.stringify(r), e => 'run failed: ' + (e && e.stack || e))"


def open_yt(start):
    return OPEN_YT % start


def align(start):
    return ALIGN % start


if __name__ == '__main__':
    phases, start, out = json.loads(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    start_run = "import('/analysis/browser/realtime_r1.mjs').then(m => { self.__r1p = m.run(%s); return 'started'; }, e => 'import failed: ' + e)" % json.dumps({'phases': phases})
    steps = [{'nav': 'http://127.0.0.1:8768/?dev=1'}, {'eval': open_yt(start), 'out': 'open.json'}, {'sleep': 10000},
             {'eval': share, 'out': 'share.json', 'gesture': True}, {'eval': align(start), 'out': 'align.json'}, {'eval': start_run, 'out': 'start.json'},
             {'eval': finish, 'out': 'r1.json'}]
    json.dump(steps, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
