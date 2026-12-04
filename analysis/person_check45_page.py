"""#45 선수 40개 사람 확인 페이지(정적, 서버 없이 더블클릭). check/person-items.json + check/img/ → check/person-check.html.
결과 문자열 F45:(40자, o/x/?/_)를 사용자가 GitHub #45 댓글로 옮긴다. 외부 요청 없음.
사용: python3 analysis/person_check45_page.py"""
import json
from pathlib import Path

C = Path(__file__).resolve().parents[1] / 'analysis/work/issue45/check'
items = json.loads((C / 'person-items.json').read_text(encoding='utf-8'))['items']
rows = [{'id': it['id'], 't': it['t'], 'score': it['score'], 'off': bool(it['off_pitch'])} for it in items]
html = '''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>먼 영역 선수 검출 확인 #45</title>
<style>body{margin:0;background:#0f1a20;color:#e8f1f4;font:15px/1.5 system-ui,"Malgun Gothic",sans-serif}header{position:sticky;top:0;z-index:2;background:#0b141a;border-bottom:1px solid #2e434d;padding:10px 16px}
h1{font-size:18px;margin:0 0 4px}header p{margin:0;color:#c5d4da;font-size:13px}main{max-width:1000px;margin:0 auto;padding:12px 16px}
.card{background:#16242c;border:1px solid #2e434d;border-radius:12px;padding:10px 14px;margin:0 0 14px}.card h2{font-size:15px;margin:0 0 6px;color:#c5d4da;font-weight:600}
.imgs{display:grid;grid-template-columns:3fr 2fr;gap:8px}@media(max-width:700px){.imgs{grid-template-columns:1fr}}img{width:100%;border-radius:6px;display:block}
.off{display:inline-block;margin-left:6px;padding:0 6px;border-radius:6px;background:#5a3b16;color:#ffd9a0;font-size:12px}
.btns{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}button{min-height:44px;min-width:110px;font:inherit;border:1px solid #2e434d;border-radius:8px;background:#22343d;color:#e8f1f4;cursor:pointer;padding:0 12px}
button[aria-pressed=true][data-m=o]{background:#2e9e5b}button[aria-pressed=true][data-m=x]{background:#c0453a}button[aria-pressed=true][data-m="?"]{background:#6b7b84}
footer{max-width:1000px;margin:0 auto;padding:16px}#code{width:100%;box-sizing:border-box;font:15px Consolas,monospace;padding:10px;background:#0b141a;color:#e8f1f4;border:1px solid #2e434d;border-radius:8px}</style></head>
<body><header><h1>먼 영역 선수 검출 확인 (#45, 40개) <span id="progress"></span></h1>
<p>노란 상자가 '멀리 있는 사람'으로 새로 찾은 것입니다(왼쪽 확대, 오른쪽 전체 화면). 상자 안이 <b>경기 중인 선수(심판 포함)</b>면 <b>선수 맞음</b>, 사람이 아니거나(선·그림자·골대 등) 벤치·관중이면 <b>아님</b>, 알 수 없으면 <b>모르겠음</b>. 판정은 이 컴퓨터에만 저장되고, 아래 결과 문자열을 GitHub #45 댓글에 붙여 주세요.</p></header>
<main id="list"></main>
<footer><label for="code">결과 문자열 (GitHub #45 댓글에 붙여 넣기)</label><input id="code" readonly><p><button id="copy" type="button">복사</button> <span id="copied" role="status"></span></p></footer>
<script>
const ITEMS = __ITEMS__, KEY = 'lollolfc-person-check-f45';
let marks = (() => { try { const s = JSON.parse(localStorage.getItem(KEY) || 'null'); return s && s.length === ITEMS.length ? s : ITEMS.map(() => ''); } catch { return ITEMS.map(() => ''); } })();
const sec = t => `${t.toFixed(1)}초(${Math.floor(t / 60)}분 ${(t % 60).toFixed(1)}초)`;
function render() { document.getElementById('progress').textContent = `${marks.filter(Boolean).length} / ${ITEMS.length}`; document.getElementById('code').value = 'F45:' + marks.map(m => m || '_').join('');
  document.querySelectorAll('[data-m]').forEach(b => b.setAttribute('aria-pressed', String(marks[+b.dataset.k] === b.dataset.m))); try { localStorage.setItem(KEY, JSON.stringify(marks)); } catch {} }
const list = document.getElementById('list');
ITEMS.forEach((it, k) => { const n = String(it.id).padStart(2, '0'), c = document.createElement('section'); c.className = 'card';
  c.innerHTML = `<h2>${it.id}. 1Q ${sec(it.t)}${it.off ? '<span class="off">경기장 밖 추정</span>' : ''}</h2><div class="imgs"><img src="img/${n}-zoom.jpg" alt="${it.id}번 확대"><img src="img/${n}-ctx.jpg" alt="${it.id}번 전체 화면"></div>`;
  const b = document.createElement('div'); b.className = 'btns';
  for (const [m, l] of [['o', '선수 맞음'], ['x', '아님'], ['?', '모르겠음']]) { const x = document.createElement('button'); x.type = 'button'; x.dataset.m = m; x.dataset.k = k; x.textContent = l; x.onclick = () => { marks[k] = marks[k] === m ? '' : m; render(); }; b.append(x); }
  c.append(b); list.append(c); });
document.getElementById('copy').onclick = async () => { try { await navigator.clipboard.writeText(document.getElementById('code').value); document.getElementById('copied').textContent = '복사했습니다'; } catch { document.getElementById('code').select(); document.getElementById('copied').textContent = '선택했습니다. Ctrl+C로 복사하세요'; } };
render();
</script></body></html>'''.replace('__ITEMS__', json.dumps(rows, ensure_ascii=False))
(C / 'person-check.html').write_text(html, encoding='utf-8')
print(C / 'person-check.html', len(rows))
