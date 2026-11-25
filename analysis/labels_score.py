"""사람 정답(analysis/work/labels/q*_*.json)으로 검출 모델을 채점한다. WSL python3로 실행 가능(cv2·GPU 불필요).

  python3 analysis/labels_score.py                           # B2(채점 화면에 보인 것과 같은 det/ 묶음)
  python3 analysis/labels_score.py --dets 파일.json --name trial --contaminated   # 다른 모델 출력
  python3 analysis/labels_score.py --agreement               # 두 번째 판정자 일치율

--dets 형식: {"q1_012345": {"ball": [[x, y, score], ...], "persons": [[x0, y0, x1, y1, score], ...]}, ...}
결과: analysis/work/labels/score-<name>.json, score-<name>.md(요약 표). 'dev-test' 판정은 채점에서 뺀다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import labels as L  # noqa: E402

LABELS = ROOT / 'analysis/work/labels'


def b2_dets(folder: Path):
    out = {}
    for p in sorted((folder / 'det').glob('q*_*.json')):
        d = json.loads(p.read_text(encoding='utf-8'))
        ball = [[*d['ball']['xy'], d['ball']['score']]] if d['ball'] else []
        out[(d['quarter'], d['frame'])] = {'ball': ball, 'persons': [[*p['bbox'], p['score']] for p in d['persons']]}
    return out


def ext_dets(path: Path):
    raw = json.loads(path.read_text(encoding='utf-8'))
    out = {}
    for k, v in raw.items():
        q, f = k[1:].split('_')
        out[(int(q), int(f))] = {'ball': v.get('ball', []), 'persons': v.get('persons', [])}
    return out


def table(name, r, contaminated):
    b, p = r['ball'], r['person']
    pct = lambda v: '-' if v is None else f'{v * 100:.1f}%'
    lines = [f'# 채점 결과: {name}' + (' (오염 가능: holdout 전에 만든 데이터로 학습)' if contaminated else ''), '',
             f'정답 프레임 {r["frames_scored"]}장 채점 · 못 채움(skip) {r["frames_skipped"]} · 검출 없음 {r["frames_without_dets"]} · '
             f'기준 {r["params"]}', '',
             '| 항목 | 정밀도 | 재현율 | 맞음 | 오검출 | 놓침 | 불확실 |', '|---|---|---|---|---|---|---|',
             f'| 공 | {pct(b["precision"])} | {pct(b["recall"])} | {b["tp"]} | {b["fp"]} | {b["fn"]} | 정답 불확실 {b["uncertain_frames"]}프레임(그중 검출 {b["uncertain_with_pred"]}) |',
             f'| 선수 | {pct(p["precision"])} | {pct(p["recall"])} | {p["tp"]} | {p["fp"]} | {p["fn"]} | 불확실 박스와 겹친 검출 {p["uncertain_preds"]} · 불확실 정답 {p["uncertain_truth"]} |',
             '', f'공 없음 프레임에서 검출 없음(맞게 비움): {b["tn"]}']
    if 'buttons' in r:
        bt = r['buttons']
        lines += ['', f'채점 화면 버튼 집계(B2 화면 기준): 공 {bt["ball"]} · 선수 {bt["person"]} · 추가한 선수 {bt["person_added"]} · '
                      f'검출과 다른 위치로 찍은 공 {bt["ball_clicked_new"]}']
    lines += ['', '주의: 선수 정답 박스는 대부분 B2 화면의 자동 박스를 "맞음"으로 확인한 것이다(박스 모양은 자동 검출 그대로). '
                  '그래서 같은 사람 검출 모델(full 입력)은 IoU에서 유리하다. 다른 모델과 비교할 때는 IoU 0.5 기준이라 영향이 작지만 남겨 둔다.']
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--labels', default=str(LABELS))
    ap.add_argument('--dets', help='다른 모델 출력 JSON(없으면 B2)')
    ap.add_argument('--name', default=None)
    ap.add_argument('--contaminated', action='store_true', help='holdout 근처를 학습에 썼을 수 있는 모델(시범 학습 등)')
    ap.add_argument('--ball-thr', type=float, default=0.3)
    ap.add_argument('--person-thr', type=float, default=0.3)
    ap.add_argument('--ball-r', type=float, default=12.0)
    ap.add_argument('--include-dev-test', action='store_true')
    ap.add_argument('--agreement', action='store_true')
    a = ap.parse_args(argv)
    folder = Path(a.labels)
    keep = lambda d: {k: v for k, v in d.items() if a.include_dev_test or v['rater'] != 'dev-test'}
    first = keep(L.load_labels(folder, 1))
    if a.agreement:
        r = L.agreement(first, keep(L.load_labels(folder, 2)), ball_r=a.ball_r)
        (folder / 'agreement.json').write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps(r, ensure_ascii=False)); return r
    name = a.name or ('b2' if not a.dets else Path(a.dets).stem)
    dets = ext_dets(Path(a.dets)) if a.dets else b2_dets(folder)
    r = L.score(first, dets, a.ball_thr, a.person_thr, a.ball_r)
    r['model'] = name; r['contaminated'] = bool(a.contaminated)
    r['source'] = a.dets or 'analysis/work/labels/det (B2 공 sq420 선택 + full 사람 ≥0.3, 채점 화면과 같은 묶음)'
    if not a.dets:
        r['buttons'] = L.button_counts(first)
    (folder / f'score-{name}.json').write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
    md = table(name, r, a.contaminated)
    (folder / f'score-{name}.md').write_text(md, encoding='utf-8')
    print(md)
    return r


if __name__ == '__main__':
    main()
