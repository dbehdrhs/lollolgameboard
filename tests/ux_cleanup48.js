// #48 UX 점검: 서비스 화면의 군더더기를 숫자로 잰다(글자, 색, 글자 단계, 장식, 꼬리표, 괄호 라벨, 조작 수).
// ARG.after: 제품 코드 대신 이 점검 페이지 안에서만 style-guide 시안을 덮어써 '후' 값을 잰다.
// 실행: python3 scripts/analysis_probe.py appcheck --release live --check-script tests/ux_cleanup48.js --check-arg '{}'
//       --widths 1440 --height 900 --out docs/previews/ux/cleanup-48/before-1440 --app-port 8791 --cdp-port 9341
// 시안 인자: docs/previews/ux/cleanup-48/after-arg.json
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id);
  const video = $('video');
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  async function waitFor(pred, tries = 600) {
    for (let i = 0; i < tries; i++) {
      if (pred()) return true;
      await sleep(30);
    }
    return false;
  }

  function rgbOf(css) {
    const m = css.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
    if (p.length > 3 && p[3] === 0) return null;   // 투명은 색으로 세지 않는다
    return p.slice(0, 3);
  }
  const hexOf = rgb => '#' + rgb.map(x => Math.round(x).toString(16).padStart(2, '0')).join('');
  const rgbOfHex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));

  function nearestToken(rgb, tokens) {
    let best = tokens[0], bestD = Infinity;
    for (const t of tokens) {
      const d = rgbOfHex(t).reduce((s, x, i) => s + (x - rgb[i]) ** 2, 0);
      if (d < bestD) { best = t; bestD = d; }
    }
    return best;
  }

  // 시안: 화면 틀(tk.skip 안쪽 제외)의 글자 크기·굵기·색을 style-guide 토큰 중 가장 가까운 값으로 바꾼다.
  function applyTokens(tk) {
    const stepOf = px => px <= 12.5 ? 12 : px <= 15 ? 14 : px <= 18 ? 16 : 20;
    for (const e of document.body.querySelectorAll('*')) {
      if (e.closest(tk.skip)) continue;
      const cs = getComputedStyle(e);
      e.style.fontSize = stepOf(parseFloat(cs.fontSize)) + 'px';
      e.style.fontWeight = +cs.fontWeight >= 600 ? '600' : '400';
      const fg = rgbOf(cs.color);
      const bg = rgbOf(cs.backgroundColor);
      const line = rgbOf(cs.borderTopColor);
      if (fg) e.style.color = nearestToken(fg, tk.text);
      if (bg) e.style.backgroundColor = nearestToken(bg, tk.bg);
      if (line && parseFloat(cs.borderTopWidth) > 0) e.style.borderColor = nearestToken(line, tk.line);
    }
  }

  async function applyAfter() {
    const style = document.createElement('style');
    style.textContent = ARG.afterCss || '';
    document.head.append(style);
    for (const [sel, text] of ARG.texts || []) {
      for (const el of document.querySelectorAll(sel)) el.textContent = text;
    }
    for (const sel of ARG.hide || []) {
      for (const el of document.querySelectorAll(sel)) el.style.display = 'none';
    }
    await sleep(300);
    if (ARG.normalize) applyTokens(ARG.normalize);
    await sleep(200);
  }

  // 닫힌 details 안(요약 줄 제외)은 보이지 않는 것으로 센다
  function isVisible(el) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    for (let p = el.parentElement; p; p = p.parentElement) {
      if (p.tagName !== 'DETAILS' || p.open) continue;
      const summary = p.querySelector(':scope>summary');
      if (!summary || !summary.contains(el)) return false;
    }
    return true;
  }

  function hueName(hex) {
    const [r, g, b] = rgbOfHex(hex).map(x => x / 255);
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    const l = (mx + mn) / 2;
    const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
    if (s < .18 || d < .08) return 'neutral';
    let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h = (h * 60 + 360) % 360;
    const names = ['red', 'orange', 'yellow', 'green', 'cyan', 'blue', 'purple', 'pink'];
    const bounds = [20, 45, 70, 160, 200, 255, 290, 345];
    return names[bounds.findIndex(x => h < x)] || 'red';
  }

  const bump = (map, key) => map.set(key, (map.get(key) || 0) + 1);

  await waitFor(() => video && video.readyState >= 2 && video.duration > 0);
  await sleep(1200);
  if (ARG.mode === 'tactics') {
    $('tactics-mode').click();
    await sleep(600);
  }
  for (const sel of ARG.open || []) {
    const d = document.querySelector(sel);
    if (d) d.open = true;
  }
  if (ARG.after) await applyAfter();
  scrollTo(0, 0);
  await sleep(200);
  const vh = innerHeight;

  const SKIP_TAGS = ['SCRIPT', 'STYLE', 'OPTION'];
  const shown = [...document.body.querySelectorAll('*')]
    .filter(e => !SKIP_TAGS.includes(e.tagName) && !e.closest('svg') && isVisible(e));
  const shownSet = new Set(shown);

  // 글자: 공백을 뺀 보이는 텍스트 노드. 첫 화면 = 처음 뷰포트 안
  let chars = 0, charsFold = 0;
  const blocks = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode());) {
    const compact = n.textContent.replace(/\s+/g, '');
    const el = n.parentElement;
    if (!compact || !shownSet.has(el)) continue;
    const range = document.createRange();
    range.selectNodeContents(n);
    const r = range.getBoundingClientRect();
    if (r.width < 1) continue;
    const fold = r.top < vh;
    chars += compact.length;
    if (fold) charsFold += compact.length;
    const cls = typeof el.className === 'string' ? el.className.slice(0, 40) : '';
    blocks.push({t: n.textContent.trim().slice(0, 140), len: compact.length, fold, id: el.id, cls});
  }

  // CSS content로 넣은 글자
  const pseudo = [];
  for (const e of shown) {
    for (const ps of ['::before', '::after']) {
      const c = getComputedStyle(e, ps).content;
      if (!/^["'].*[^\s"'].*["']$/.test(c)) continue;
      const cls = typeof e.className === 'string' && e.className ? '.' + e.className.split(' ')[0] : '';
      pseudo.push({sel: e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + cls, ps, text: c.slice(1, -1).slice(0, 80)});
    }
  }

  const textColors = new Map(), bgColors = new Map(), lineColors = new Map();
  const sizes = new Map(), weights = new Map(), radii = new Map();
  let shadows = 0, gradients = 0, blur = 0;
  for (const e of shown) {
    const cs = getComputedStyle(e);
    const hasText = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (hasText) {
      const fg = rgbOf(cs.color);
      if (fg) bump(textColors, hexOf(fg));
      bump(sizes, cs.fontSize);
      bump(weights, cs.fontWeight);
    }
    const bg = rgbOf(cs.backgroundColor);
    if (bg) bump(bgColors, hexOf(bg));
    const line = rgbOf(cs.borderTopColor);
    if (line && parseFloat(cs.borderTopWidth) > 0) bump(lineColors, hexOf(line));
    if (cs.boxShadow !== 'none') shadows++;
    if (/gradient/.test(cs.backgroundImage)) gradients++;
    if (cs.backdropFilter && cs.backdropFilter !== 'none') blur++;
    if (cs.borderTopLeftRadius !== '0px') bump(radii, cs.borderTopLeftRadius);
  }
  const allColors = new Set([...textColors.keys(), ...bgColors.keys(), ...lineColors.keys()]);
  const colorList = [...allColors].map(c =>
    `${c}:${hueName(c)}:${textColors.get(c) || 0}/${bgColors.get(c) || 0}/${lineColors.get(c) || 0}`);
  const hues = {};
  for (const c of allColors) hues[hueName(c)] = (hues[hueName(c)] || 0) + 1;

  const TAG = /(실험|추정|근사|후보|미확인|개발|참고용|자동|≈|✎|\?)/;
  const tags = blocks.filter(b => b.len <= 24 && TAG.test(b.t)).map(b => b.t);
  const allText = blocks.map(b => b.t).join(' ');
  const symbols = (allText.match(/[≈✎?※·~•▶◀★☆✓ⓘ]/g) || []).length;
  const parens = blocks.filter(b => /[(（].{2,}[)）]/.test(b.t)).map(b => b.t);

  const CONTROL = 'button,select,input:not([type=hidden]),summary,a[href],[role=button],[role=slider],textarea';
  const controls = shown.filter(e => e.matches(CONTROL));
  const controlNames = controls.map(e =>
    (e.getAttribute('aria-label') || e.textContent || e.tagName).trim().replace(/\s+/g, ' ').slice(0, 40));

  // 같은 동작을 다른 이름으로 부르는지 보려는 동사 수
  const verbs = {};
  for (const name of controlNames.concat(blocks.map(b => b.t))) {
    for (const w of ['해제', '끄기', '지우기', '삭제', '닫기', '취소', '초기화', '되돌리기']) {
      if (name.includes(w)) verbs[w] = (verbs[w] || 0) + 1;
    }
  }

  const bySize = [...sizes].sort((a, b) => parseFloat(a[0]) - parseFloat(b[0]));
  return {
    width: innerWidth, vh,
    pageH: document.documentElement.scrollHeight,
    overflowX: document.documentElement.scrollWidth - innerWidth,
    chars, charsFold,
    colorsDistinct: allColors.size, colorList, hues,
    fontSizes: Object.fromEntries(bySize), fontWeights: Object.fromEntries(weights),
    shadows, gradients, blur, radii: Object.fromEntries(radii),
    tagsCount: tags.length, tags, symbols, parens, pseudo,
    controls: controls.length,
    controlsFold: controls.filter(e => e.getBoundingClientRect().top < vh).length,
    ctrlNames: controlNames, verbs,
    longBlocks: blocks.filter(b => b.len >= 40),
    foldBlocks: blocks.filter(b => b.fold).map(b => b.t.slice(0, 60)),
  };
})()
