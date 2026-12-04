// #46 탑뷰 영상(영상을 경기장 바닥 기준으로 펴서 보기) 계산. 화면·WebGL은 topview.mjs.
// field-q*-*.json 프레임의 v(영상 테두리 16점을 지면에 투영한 판 좌표, analysis/field_export.py view_of n=4)로
// 프레임마다 '지면(m) → 영상(px)' 호모그래피를 다시 맞춘다. 판 Y에는 흰 선 기준 폭 정규화(y_map)가 들어 있어 먼저 되돌린다.
export const IW = 1280, IH = 720, BOARD_W = 105, BOARD_H = 68, MAX_DIST = 90;

// view_of(n=4)와 같은 순서: 아래 변(왼→오) 5, 오른쪽 변(아래→위) 4, 위 변(오→왼) 4, 왼쪽 변(위→아래) 3
export function borderPoints(n = 4) {
  const p = [];
  for (let k = 0; k <= n; k++) p.push([IW * k / n, IH]);
  for (let k = 1; k <= n; k++) p.push([IW, IH - IH * k / n]);
  for (let k = 1; k <= n; k++) p.push([IW - IW * k / n, 0]);
  for (let k = 1; k < n; k++) p.push([0, IH * k / n]);
  return p;
}

// 판 Y → 지면 Y(field_export.by의 역). ym = {box_half, touch_obs, touch_board}, shift = y_shift
export function groundY(yb, ym, shift = 0) {
  const y = yb - shift;
  if (!ym) return y;
  const a = Math.abs(y), s = y < 0 ? -1 : 1, bh = ym.box_half, to = ym.touch_obs, hw = ym.touch_board;
  if (a <= bh) return y;
  if (a <= hw) return s * (bh + (a - bh) * (to - bh) / (hw - bh));
  return s * (to + (a - hw));
}
export function boardY(y, ym, shift = 0) {   // 지면 Y → 판 Y(field_export.by), 시험용
  if (!ym) return y + shift;
  const a = Math.abs(y), s = y < 0 ? -1 : 1, bh = ym.box_half, to = ym.touch_obs, hw = ym.touch_board;
  const m = a <= bh ? a : a <= to ? bh + (a - bh) * (hw - bh) / (to - bh) : hw + (a - to);
  return s * m + shift;
}

export const applyH = (H, x, y) => { const w = H[6] * x + H[7] * y + H[8]; return [(H[0] * x + H[1] * y + H[2]) / w, (H[3] * x + H[4] * y + H[5]) / w, w]; };

function solve(A, b) {   // 가우스 소거(부분 피벗)
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    if (Math.abs(M[p][c]) < 1e-12) return null;
    [M[c], M[p]] = [M[p], M[c]];
    for (let r = 0; r < n; r++) if (r !== c) { const f = M[r][c] / M[c][c]; for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k]; }
  }
  return M.map((r, i) => r[n] / r[i]);
}
const norm = pts => {   // 하틀리 정규화(평균 0, 평균 거리 √2)
  const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length, cy = pts.reduce((s, p) => s + p[1], 0) / pts.length;
  const d = pts.reduce((s, p) => s + Math.hypot(p[0] - cx, p[1] - cy), 0) / pts.length || 1, k = Math.SQRT2 / d;
  return {T: [k, 0, -k * cx, 0, k, -k * cy, 0, 0, 1], Ti: [1 / k, 0, cx, 0, 1 / k, cy, 0, 0, 1], p: pts.map(([x, y]) => [k * (x - cx), k * (y - cy)])};
};
const mul = (A, B) => { const C = []; for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) C.push(A[3 * i] * B[j] + A[3 * i + 1] * B[3 + j] + A[3 * i + 2] * B[6 + j]); return C; };

// 최소제곱 호모그래피 src → dst(h33 = 1), 4점 이상
export function fitH(src, dst) {
  if (src.length < 4) return null;
  const s = norm(src), d = norm(dst), A = Array.from({length: 8}, () => Array(8).fill(0)), b = Array(8).fill(0);
  s.p.forEach(([x, y], i) => {
    const [u, v] = d.p[i];
    for (const [row, rhs] of [[[x, y, 1, 0, 0, 0, -u * x, -u * y], u], [[0, 0, 0, x, y, 1, -v * x, -v * y], v]])
      for (let r = 0; r < 8; r++) { b[r] += row[r] * rhs; for (let c = 0; c < 8; c++) A[r][c] += row[r] * row[c]; }
  });
  const h = solve(A, b); if (!h) return null;
  const H = mul(d.Ti, mul([...h, 1], s.T));
  return H.map(v => v / H[8]);
}

// 프레임 하나: 판 좌표 v + 머리말(y_map, y_shift, camera) → {H: 지면→영상, n, resid(px), sus}. 지평선 너머(카메라에서 90 m에서 자른 점)는 뺀다
export function frameMapping(frame, hdr, minPts = 6) {
  if (!frame?.v || frame.v.length !== 16) return null;
  const ym = hdr.y_map || null, shift = +hdr.y_shift || 0, cam = hdr.camera;
  const cx = cam.X, cy = groundY(cam.Y, ym, shift), B = borderPoints(4), src = [], dst = [];
  frame.v.forEach(([X, Yb], k) => {
    const Y = groundY(Yb, ym, shift);
    if (Math.hypot(X - cx, Y - cy) >= MAX_DIST - 1) return;
    src.push([X, Y]); dst.push(B[k]);
  });
  if (src.length < minPts) return null;
  const H = fitH(src, dst); if (!H) return null;
  const resid = Math.max(...src.map(([X, Y], k) => { const [u, v] = applyH(H, X, Y); return Math.hypot(u - dst[k][0], v - dst[k][1]); }));
  return {H, n: src.length, resid, sus: !!frame.sus};
}

// 판 비율(0–1) → 경기장 X·판 Y (field_view.toBoard의 역)
export function boardScale(d) { return Math.min(0.94 * BOARD_W / d.length, 0.9 * BOARD_H / d.width); }
export function fromBoard(u, v, d) { const k = boardScale(d); return [d.length / 2 - (u - 0.5) * BOARD_W / k, (v - 0.5) * BOARD_H / k]; }
