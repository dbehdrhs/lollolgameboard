// #60 실시간 분석의 계산(화면 없이 시험할 수 있는 부분): 영상 좌표 → 지면 → 판 좌표, 상체 색 → 팀, 상태 줄 글.
import {applyH} from './field_view.mjs';

// 3×3(9칸) 역행렬. 행렬식이 0에 가까우면 null
export function invertH(h) {
  const [a, b, c, d, e, f, g, i, k] = h;
  const A = e * k - f * i, B = -(d * k - f * g), C = d * i - e * g;
  const det = a * A + b * B + c * C;
  if (Math.abs(det) < 1e-12) return null;
  return [A / det, -(b * k - c * i) / det, (b * f - c * e) / det,
          B / det, (a * k - c * g) / det, -(a * f - c * d) / det,
          C / det, -(a * i - b * g) / det, (a * e - b * d) / det];
}

// 사람 상자 아래 가운데 → 지면(m). field_export.ground와 같이 너무 먼 값은 버린다
export function footGround(box, hInv) {
  const [X, Y] = applyH(hInv, [(box[0] + box[2]) / 2, box[3]]);
  return Number.isFinite(X) && Math.abs(X) < 150 && Math.abs(Y) < 100 ? [X, Y] : null;
}

// 지면 Y → 판 Y. analysis/field_export.py by()와 같은 식(흰 선 기준 폭 정규화 + y_shift)
export function boardY(y, ym, shift = 0) {
  if (!ym?.touch_obs || !ym?.touch_board) return y + shift;
  const a = Math.abs(y), sg = y < 0 ? -1 : 1, bh = ym.box_half, to = ym.touch_obs, hw = ym.touch_board;
  const m = a <= bh ? a : a <= to ? bh + (a - bh) * (hw - bh) / (to - bh) : hw + (a - to);
  return sg * m + shift;
}

// 상체 색 특징: 색상 12칸 + 무채색 3칸 비율(잔디색 제외). analysis/browser/frame_probe.js torsoFeat와 같은 식
export function torsoHist(rgba) {
  const hist = new Array(15).fill(0);
  let k = 0;
  for (let i = 0; i < rgba.length; i += 4) {
    const r = rgba[i] / 255, g = rgba[i + 1] / 255, b = rgba[i + 2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), v = mx, s = mx ? (mx - mn) / mx : 0;
    let hu = 0;
    if (mx > mn) { hu = mx === r ? 60 * (((g - b) / (mx - mn)) % 6) : mx === g ? 60 * ((b - r) / (mx - mn) + 2) : 60 * ((r - g) / (mx - mn) + 4); if (hu < 0) hu += 360; }
    if (hu >= 60 && hu <= 170 && s > .18 && v > .15) continue;
    k++;
    if (s < .22 || v < .2) hist[v < .3 ? 12 : v < .65 ? 13 : 14]++; else hist[Math.min(11, Math.floor(hu / 30))]++;
  }
  return k ? hist.map(x => x / k) : null;
}

// 가장 가까운 팀 군집(teams-qN.json centers, 제곱근 특징 거리). 1·2위 여유가 margin 미만이면 unknown(team_colors.py와 같은 기준)
export function teamOf(hist, centers, margin = 0.08) {
  if (!hist || !centers) return 'unknown';
  const v = hist.map(Math.sqrt);
  const ds = Object.entries(centers).map(([team, c]) => [Math.hypot(...c.center_hist.map((x, j) => Math.sqrt(x) - v[j])), team]).sort((a, b) => a[0] - b[0]);
  if (!ds.length) return 'unknown';
  if (ds.length > 1 && (ds[1][0] - ds[0][0]) / Math.max(1e-9, ds[1][0] + ds[0][0]) < margin) return 'unknown';
  return ds[0][1].startsWith('other') ? 'other' : ds[0][1];
}

const CAL_TEXT = {offline: '위치 보정: 분석 자료', r2b: '위치 보정: 학습형', none: '위치 보정 없음: 화면 좌표만'};

// 상태 줄 한 줄. dev면 자세한 수치를 붙인다
export function statusLine({latencyS = null, personFps = null, ballFps = null, cal = 'none', dev = false, detail = null}) {
  const parts = [];
  if (latencyS != null) parts.push(`지연 ${latencyS.toFixed(1)}초`);
  if (personFps != null) parts.push(`사람 ${personFps.toFixed(1)}·공 ${(ballFps ?? 0).toFixed(1)} fps`);
  parts.push(CAL_TEXT[cal] || CAL_TEXT.none);
  if (dev && detail) parts.push(detail);
  return parts.join(' · ');
}

export function median(xs) {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  return s[s.length >> 1];
}

// #60 2판 스케줄러: 사람·공 마감 중 이른 쪽(같으면 공). 1판은 공 차례를 회차 시작에만 봐서 공 간격이 660 ms로 늘었다
export const nextTurn = (personAt, ballAt) => (ballAt <= personAt ? 'b' : 'p');
// 밀린 마감은 한 주기까지만 따라잡는다(몰아서 돌지 않게)
export const advance = (deadline, period, t) => Math.max(deadline + period, t - period);
