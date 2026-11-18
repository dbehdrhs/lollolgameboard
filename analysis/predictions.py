"""자동 분석 출력(predictions) 형식과 검증기. reviewer 평가 계약 초안의 필드 정의를 따른다.

이 모듈은 형식만 정의·검증한다. 검출 결과를 만들지 않는다.
한 파일 = 한 영상 구간 실행 결과. 프레임마다 실제 디코드 PTS(tick)와 time_base를 기록한다.
"""
from __future__ import annotations

import json
import math
import sys
from fractions import Fraction

SCHEMA_VERSION = 'lollolfc-predictions/0.1'
# person = 모델의 사람 후보로 역할(선수/심판/기타)이 아직 지정되지 않은 것. 선수 지표 분모에 넣지 않는다.
CLASSES = {'player', 'ball', 'referee', 'other', 'person'}
SUPPORT = {'ground', 'airborne', 'uncertain', None}
FIELD_UNITS = {'pitch-normalized', None}   # 실제 치수 확인 전에는 미터 단위를 허용하지 않는다.

RUN_REQUIRED = ['schema_version', 'video_path', 'quarter', 'width', 'height', 'time_base', 'frame_ticks',
                'model_version', 'preprocess_version', 'calibration_version', 'tracker_version', 'frames']
FRAME_REQUIRED = ['decoded_pts_ticks', 'frame_index', 'objects']
OBJ_REQUIRED = ['class', 'observed', 'confidence', 'bbox_px', 'footpoint_px', 'center_px', 'support_state',
                'field_xy', 'field_unit', 'calibration_id', 'estimate_field_xy', 'local_track_id', 'team']


def _point_ok(p, w, h):
    # 연속 영상 좌표: 원점 = 프레임 왼쪽 위 모서리, 범위 [0,w]x[0,h] (박스 가장자리와 점에 같은 기준).
    return (isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p)
            and 0 <= p[0] <= w + 1e-9 and 0 <= p[1] <= h + 1e-9)


def validate(run):
    """오류 문자열 목록을 돌려준다(빈 목록 = 형식 통과). 정확도 판정이 아니다."""
    errs = []
    for k in RUN_REQUIRED:
        if k not in run:
            errs.append(f'run.{k} 없음')
    if errs:
        return errs
    if run['schema_version'] != SCHEMA_VERSION:
        errs.append(f"schema_version {run['schema_version']} != {SCHEMA_VERSION}")
    w, h = run['width'], run['height']
    try:
        tb = Fraction(run['time_base'])
    except (ValueError, ZeroDivisionError):
        errs.append('time_base 형식 오류(예: "1/12800")'); tb = None
    ft = run['frame_ticks']
    seen = set()
    last = None
    for i, fr in enumerate(run['frames']):
        where = f'frames[{i}]'
        for k in FRAME_REQUIRED:
            if k not in fr:
                errs.append(f'{where}.{k} 없음')
        if any(k not in fr for k in FRAME_REQUIRED):
            continue
        pts = fr['decoded_pts_ticks']
        if not isinstance(pts, int):
            errs.append(f'{where}.decoded_pts_ticks는 정수 tick이어야 한다(초 값 아님)')
            continue
        if pts in seen:
            errs.append(f'{where} PTS {pts} 중복')
        seen.add(pts)
        if last is not None and pts < last:
            errs.append(f'{where} PTS가 표시 순서가 아니다')
        last = pts
        # 프레임 번호는 컨테이너 표에서 확인된 고정 간격(frame_ticks)일 때만 PTS로 계산한다.
        if fr['frame_index'] is not None and ft and fr['frame_index'] * ft != pts:
            errs.append(f'{where}.frame_index {fr["frame_index"]} != PTS {pts}/{ft}')
        for j, o in enumerate(fr['objects']):
            ow = f'{where}.objects[{j}]'
            miss = [k for k in OBJ_REQUIRED if k not in o]
            if miss:
                errs.append(f'{ow} 필드 없음: {miss}'); continue
            cls = o['class']
            if cls not in CLASSES:
                errs.append(f'{ow}.class {cls}')
            if o['support_state'] not in SUPPORT:
                errs.append(f'{ow}.support_state {o["support_state"]}')
            if not isinstance(o['observed'], bool):
                errs.append(f'{ow}.observed는 bool')
            c = o['confidence']
            if c is not None and not (isinstance(c, (int, float)) and 0 <= c <= 1):
                errs.append(f'{ow}.confidence 범위 0..1')
            b = o['bbox_px']
            if b is not None:
                if not (isinstance(b, (list, tuple)) and len(b) == 4 and b[0] < b[2] and b[1] < b[3]):
                    errs.append(f'{ow}.bbox_px는 [left,top,right,bottom]')
                elif not (_point_ok(b[:2], w, h) and _point_ok(b[2:], w, h)):
                    errs.append(f'{ow}.bbox_px가 프레임 밖')
            for key in ('footpoint_px', 'center_px'):
                if o[key] is not None and not _point_ok(o[key], w, h):
                    errs.append(f'{ow}.{key}가 프레임 밖이거나 형식 오류')
            if cls == 'ball' and o['footpoint_px'] is not None:
                errs.append(f'{ow} 공에는 footpoint_px가 없다(center_px 사용)')
            if cls == 'person' and o['field_xy'] is not None:
                errs.append(f'{ow} 역할 미지정 person에는 field_xy를 주지 않는다')
            if cls in ('player', 'referee') and o['center_px'] is not None and o['footpoint_px'] is None and o['support_state'] == 'ground':
                errs.append(f'{ow} 접지 선수 위치는 footpoint_px로 낸다(bbox 중심 대체 금지)')
            if o['observed'] is False and (o['footpoint_px'] is not None or o['center_px'] is not None or o['field_xy'] is not None):
                errs.append(f'{ow} 관측되지 않은 객체에 관측 좌표가 있다(추정은 estimate_field_xy에만)')
            if o['field_unit'] not in FIELD_UNITS:
                errs.append(f'{ow}.field_unit {o["field_unit"]}: 실제 치수 확인 전 미터 등 단위 금지')
            if o['field_xy'] is not None:
                if o['calibration_id'] is None or o['field_unit'] is None:
                    errs.append(f'{ow}.field_xy에는 calibration_id와 field_unit이 필요하다')
                if o['support_state'] != 'ground':
                    errs.append(f'{ow} 지면 접지가 확인되지 않은 객체(공중/불명)에 field_xy를 줄 수 없다')
                if cls == 'player' and o['footpoint_px'] is None:
                    errs.append(f'{ow} 선수 field_xy는 관측된 footpoint_px에서만 나온다')
                if cls == 'ball' and o['center_px'] is None:
                    errs.append(f'{ow} 공 field_xy는 관측된 center_px에서만 나온다')
            if 'bbox_bottom_center_px_approx' in o:
                # 근사값(approximation, not footpoint): bbox 하단 중앙. 발 접점 필드에 넣거나 발 접점이라 부르지 않는다.
                bc = o['bbox_bottom_center_px_approx']
                if cls not in ('person', 'player', 'referee'):
                    errs.append(f'{ow} bbox_bottom_center_px_approx는 사람 객체에만 둔다')
                elif not _point_ok(bc, w, h):
                    errs.append(f'{ow}.bbox_bottom_center_px_approx가 프레임 밖이거나 형식 오류')
                elif o['bbox_px'] is None or abs(bc[0] - (o['bbox_px'][0] + o['bbox_px'][2]) / 2) > 1e-6 or abs(bc[1] - o['bbox_px'][3]) > 1e-6:
                    errs.append(f'{ow}.bbox_bottom_center_px_approx는 bbox 하단 중앙과 같아야 한다(근사 정의)')
                if 'not footpoint' not in str(o.get('bbox_bottom_center_note', '')):
                    errs.append(f'{ow} bbox_bottom_center_note에 "approximation, not footpoint" 명시 필요')
                if o['footpoint_px'] is not None and o['footpoint_px'] == bc:
                    errs.append(f'{ow} 박스 하단 중앙을 footpoint_px로 쓰지 않는다')
            if o['estimate_field_xy'] is not None and o['calibration_id'] is None:
                errs.append(f'{ow}.estimate_field_xy에도 calibration_id가 필요하다')
    return errs


if __name__ == '__main__':
    problems = validate(json.load(open(sys.argv[1], encoding='utf-8')))
    print('\n'.join(problems) if problems else 'OK')
    sys.exit(1 if problems else 0)
