// RF-DETR 검출 전·후처리의 순수 함수. 브라우저와 node 테스트에서 같이 쓴다.
// 좌표는 원본 프레임 픽셀(1280x720, 원점 왼쪽 위). 모델 입력은 560x560 늘려 맞춤(패딩 없음).

export const MODEL_INPUT = 560;
export const PERSON_ID = 1;       // config.json id2label (COCO 1..90 체계)
export const BALL_ID = 37;
// 화면 고정 요소(촬영 시계, 워터마크). 결과에 표시만 하고 지우지 않는다. 0단계 프레임 관찰 기준.
export const IGNORE_REGIONS = [
  {name: 'camera_clock', box: [50, 670, 170, 712]},
  {name: 'watermark', box: [1085, 640, 1265, 705]},
];

// 입력 방식별 원본 영역 목록. full = 전체 프레임 1개, tile2x2 = 겹침 없는 4개.
export function inputRegions(mode, width = 1280, height = 720) {
  if (mode === 'full') return [{id: 'full', x: 0, y: 0, w: width, h: height}];
  if (mode === 'tile2x2') {
    const w = width / 2, h = height / 2, out = [];
    for (let r = 0; r < 2; r++) for (let c = 0; c < 2; c++) out.push({id: `t${r}${c}`, x: c * w, y: r * h, w, h});
    return out;
  }
  if (mode === 'sq560') return gridRegions(560, 3, 2, width, height);
  if (mode === 'sq420') return gridRegions(420, 4, 3, width, height);
  throw new Error('unknown input mode ' + mode);
}

// 실험 2: 겹치는 정사각 타일. 모델 입력 560으로 늘릴 때 가로세로 비율이 유지되고 배율 = 560/tile ≥ 1.
export const TILED_MODES = new Set(['tile2x2', 'sq560', 'sq420']);
export function gridRegions(tile, cols, rows, width = 1280, height = 720) {
  const pos = (n, total) => n === 1 ? [0] : Array.from({length: n}, (_, i) => Math.round(i * (total - tile) / (n - 1)));
  const out = [];
  pos(rows, height).forEach((y, r) => pos(cols, width).forEach((x, c) => out.push({id: `g${r}${c}`, x, y, w: tile, h: tile})));
  return out;
}

// 이웃 타일과의 최소 겹침 비율(가로, 세로)과 배율. 테스트·보고용.
export function gridStats(regions, input = MODEL_INPUT) {
  const xs = [...new Set(regions.map(r => r.x))].sort((a, b) => a - b), ys = [...new Set(regions.map(r => r.y))].sort((a, b) => a - b);
  const w = regions[0].w, h = regions[0].h;
  const ov = (p, size) => p.length < 2 ? null : Math.min(...p.slice(1).map((v, i) => (size - (v - p[i])) / size));
  return {tiles: regions.length, overlapX: ov(xs, w), overlapY: ov(ys, h), scaleX: input / w, scaleY: input / h};
}

// 타일 내부 경계(프레임 가장자리가 아닌 변)에 닿은 후보는 잘렸을 가능성이 커서 버린다.
// 겹침이 대상 크기보다 크면 이웃 타일에 온전한 후보가 있다.
export function dropTruncated(cands, regions, width = 1280, height = 720, margin = 2) {
  const byId = Object.fromEntries(regions.map(r => [r.id, r]));
  return cands.filter(c => {
    const r = byId[c.region]; if (!r) return true;
    const [l, t, rt, b] = c.bbox_px;
    if (r.x > 0 && l <= r.x + margin) return false;
    if (r.x + r.w < width && rt >= r.x + r.w - margin) return false;
    if (r.y > 0 && t <= r.y + margin) return false;
    if (r.y + r.h < height && b >= r.y + r.h - margin) return false;
    return true;
  });
}

// 원본 좌표 전역 NMS. 사람은 IoU>0.5, 공은 IoU>0.3 또는 중심 거리 ≤ max(3px, 큰 변의 절반).
export function globalNms(cands) {
  const kept = [];
  const same = (a, c) => {
    if (a.raw_class !== c.raw_class) return false;
    if (a.raw_class === 'person') return iou(a.bbox_px, c.bbox_px) > 0.5;
    const [ax, ay] = center(a.bbox_px), [cx, cy] = center(c.bbox_px);
    const size = Math.max(a.bbox_px[2] - a.bbox_px[0], a.bbox_px[3] - a.bbox_px[1], c.bbox_px[2] - c.bbox_px[0], c.bbox_px[3] - c.bbox_px[1]);
    return iou(a.bbox_px, c.bbox_px) > 0.3 || Math.hypot(ax - cx, ay - cy) <= Math.max(3, size / 2);
  };
  for (const c of [...cands].sort((a, b) => b.score - a.score)) if (!kept.some(k => same(k, c))) kept.push(c);
  return kept;
}

export const sigmoid = v => 1 / (1 + Math.exp(-v));

// RGBA(Uint8ClampedArray, size x size) → NCHW float32. normalize=true면 ImageNet mean/std 적용.
export function toTensorData(rgba, size = MODEL_INPUT, normalize = false) {
  const n = size * size, out = new Float32Array(3 * n);
  const mean = [0.485, 0.456, 0.406], std = [0.229, 0.224, 0.225];
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) {
    let v = rgba[4 * i + c] / 255;
    if (normalize) v = (v - mean[c]) / std[c];
    out[c * n + i] = v;
  }
  return out;
}

// 출력 텐서 판별: 마지막 차원이 4인 것이 박스, 나머지가 클래스 로짓.
export function pickOutputs(outputs) {
  const names = Object.keys(outputs);
  const boxes = names.find(k => outputs[k].dims.at(-1) === 4);
  const logits = names.find(k => k !== boxes && outputs[k].dims.length === 3);
  if (!boxes || !logits) throw new Error('출력 형식 불명: ' + names.map(k => `${k}[${outputs[k].dims}]`).join(', '));
  return {boxes, logits};
}

// 한 입력 영역의 출력 → 원본 좌표 후보. 박스는 정규화 cx,cy,w,h로 가정(DETR 계열 관례, 실행 결과로 확인).
// minScore 이상인 person/ball 점수만 남긴다(임계값 이전 원점수 기록 목적의 낮은 하한).
export function decodeCandidates({logits, boxes, numQueries, numClasses, region, minScore = 0.05, source = ''}) {
  if (numClasses <= BALL_ID) throw new Error(`클래스 차원 ${numClasses}: COCO id ${BALL_ID}를 직접 인덱싱할 수 없다`);
  const out = [];
  for (let q = 0; q < numQueries; q++) {
    for (const [cls, id] of [['person', PERSON_ID], ['sports_ball', BALL_ID]]) {
      const score = sigmoid(logits[q * numClasses + id]);
      if (score < minScore) continue;
      const [cx, cy, w, h] = [0, 1, 2, 3].map(k => boxes[q * 4 + k]);
      const left = region.x + (cx - w / 2) * region.w, right = region.x + (cx + w / 2) * region.w;
      const top = region.y + (cy - h / 2) * region.h, bottom = region.y + (cy + h / 2) * region.h;
      out.push({raw_class: cls, score: +score.toFixed(5), bbox_px: [left, top, right, bottom].map(v => +v.toFixed(2)), query: q, region: region.id, source});
    }
  }
  return out;
}

export function clipBox(b, width = 1280, height = 720) {
  const c = [Math.max(0, b[0]), Math.max(0, b[1]), Math.min(width, b[2]), Math.min(height, b[3])];
  return c[2] > c[0] && c[3] > c[1] ? c : null;
}

export function iou(a, b) {
  const w = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), h = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
  if (w <= 0 || h <= 0) return 0;
  const inter = w * h, area = x => (x[2] - x[0]) * (x[3] - x[1]);
  return inter / (area(a) + area(b) - inter);
}

// 클래스별 NMS. 같은 질의의 중복과 타일 사이 중복을 줄이기 위해 쓴다(타일 경계에서 잘린 대상은 합치지 못한다).
export function nms(cands, threshold = 0.5) {
  const kept = [];
  for (const c of [...cands].sort((a, b) => b.score - a.score)) {
    if (!kept.some(k => k.raw_class === c.raw_class && iou(k.bbox_px, c.bbox_px) > threshold)) kept.push(c);
  }
  return kept;
}

export function center(b) { return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]; }

export function ignoreRegionOf(b) {
  const [x, y] = center(b);
  const hit = IGNORE_REGIONS.find(r => x >= r.box[0] && x <= r.box[2] && y >= r.box[1] && y <= r.box[3]);
  return hit ? hit.name : null;
}

// B2 공 선택: 무시 영역 밖, 점수 ≥ minScore인 공 후보 중 직전 선택과 maxJump px 안에 있으면 가장 가까운 것,
// 아니면 최고 점수. 결과는 auto-unverified.
export const BALL_RULE = 'score>=0.3, outside ignore regions; nearest to previous selection within 80px else highest score';
export function selectBall(cands, previous, minScore = 0.3, maxJump = 80) {
  const pool = cands.filter(c => c.raw_class === 'sports_ball' && c.score >= minScore && !c.in_ignore_region);
  if (!pool.length) return null;
  if (previous) {
    const near = pool.map(c => ({c, d: Math.hypot(center(c.bbox_px)[0] - previous[0], center(c.bbox_px)[1] - previous[1])}))
      .filter(x => x.d <= maxJump).sort((a, b) => a.d - b.d);
    if (near.length) return near[0].c;
  }
  return pool.reduce((a, b) => (b.score > a.score ? b : a));
}

export function heightBucket(b) {
  const h = b[3] - b[1];
  return h < 40 ? '<40' : h <= 120 ? '40-120' : '>120';
}
