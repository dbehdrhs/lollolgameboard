"""사람 판정 기록 형식과 검증. 판정 기록은 human_verified=true, annotator_kind=human으로 표기되는 유일한 경로다.
AI 예비 라벨과 파일을 섞지 않는다(저장 위치 qa/human-judgments/, 파일명 <묶음 이름>-<세션 날짜>.json)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SCHEMA = 'lollolfc-human-judgment/1'
TOOL_VERSION = 'judge-1.0'
ROOT = Path(__file__).resolve().parents[2]
ITEMS_DIR = ROOT / 'analysis' / 'judge' / 'items'
DEFAULT_JUDGMENTS_DIR = ROOT / 'qa' / 'human-judgments'
DATE = re.compile(r'\d{4}-\d{2}-\d{2}')
MAX_NOTE = 2000


def load_items(bundle, items_dir=ITEMS_DIR):
    if bundle not in ('A', 'B', 'C'):
        raise ValueError('unknown bundle')
    path = Path(items_dir) / f'items-public-{bundle}.json'
    raw = path.read_bytes()
    return json.loads(raw.decode('utf-8')), hashlib.sha256(raw).hexdigest()


def target_path(doc, judgments_dir=DEFAULT_JUDGMENTS_DIR, items_dir=ITEMS_DIR):
    items, _ = load_items(doc['bundle'], items_dir)
    if not DATE.fullmatch(str(doc.get('session_date', ''))):
        raise ValueError('session_date 형식 오류')
    return Path(judgments_dir) / f"{items['bundle_name']}-{doc['session_date']}.json"


def validate(doc, items_dir=ITEMS_DIR):
    """오류 목록(빈 목록 = 통과)."""
    errs = []
    if not isinstance(doc, dict):
        return ['문서가 객체가 아니다']
    if doc.get('schema') != SCHEMA:
        errs.append('schema 불일치')
    if doc.get('bundle') not in ('A', 'B', 'C'):
        return errs + ['bundle은 A/B/C']
    items, sha = load_items(doc['bundle'], items_dir)
    if doc.get('bundle_name') != items['bundle_name']:
        errs.append('bundle_name 불일치')
    if doc.get('items_file_sha256') != sha:
        errs.append('항목 목록 버전(sha256) 불일치')
    if doc.get('annotator') != 'user' or doc.get('annotator_kind') != 'human' or doc.get('human_verified') is not True:
        errs.append('annotator=user, annotator_kind=human, human_verified=true 필요')
    if not DATE.fullmatch(str(doc.get('session_date', ''))):
        errs.append('session_date 형식 오류(YYYY-MM-DD)')
    ids = {it['id'] for it in items['items']}
    choices, states = set(items['choices']), set(items.get('ball_state') or [])
    js = doc.get('judgments')
    if not isinstance(js, dict):
        return errs + ['judgments는 {항목 ID: 판정} 객체']
    for iid, j in js.items():
        if iid not in ids:
            errs.append(f'모르는 항목 ID {iid}'); continue
        if not isinstance(j, dict) or j.get('choice') not in choices:
            errs.append(f'{iid}: choice는 {sorted(choices)} 중 하나'); continue
        st = j.get('ball_state')
        if st is not None and (not states or j['choice'] != 'ball' or st not in states):
            errs.append(f'{iid}: ball_state는 choice=ball일 때만 {sorted(states)} 중 하나')
        note = j.get('note', '')
        if not isinstance(note, str) or len(note) > MAX_NOTE:
            errs.append(f'{iid}: note는 {MAX_NOTE}자 이하 문자열')
        if not isinstance(j.get('judged_at'), str):
            errs.append(f'{iid}: judged_at 필요')
    return errs


def save(doc, judgments_dir=DEFAULT_JUDGMENTS_DIR, items_dir=ITEMS_DIR):
    errs = validate(doc, items_dir)
    if errs:
        raise ValueError('; '.join(errs))
    path = target_path(doc, judgments_dir, items_dir)
    base = Path(judgments_dir).resolve()
    if path.resolve().parent != base:
        raise ValueError('저장 경로가 판정 폴더 밖이다')
    base.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)
    return path


def latest(bundle, judgments_dir=DEFAULT_JUDGMENTS_DIR, items_dir=ITEMS_DIR):
    items, _ = load_items(bundle, items_dir)
    files = sorted(Path(judgments_dir).glob(f"{items['bundle_name']}-*.json")) if Path(judgments_dir).exists() else []
    files = [f for f in files if DATE.fullmatch(f.stem[len(items['bundle_name']) + 1:])]
    return json.loads(files[-1].read_text(encoding='utf-8')) if files else None
