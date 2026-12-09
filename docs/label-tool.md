# 채점·정답 체크 화면 (2026-11-20)

요청: `analysis/work/req-label-tool.md`(PM 확정 선정 기준 포함). 사람이 확인한 정답으로 공·선수 검출을 채점한다. 학습에는 쓰지 않는다.

## 사용법(사람)
1. 앱 서버를 평소처럼 켠다(`python3 scripts/serve_local.py`) → 개발 모드(`?dev=1`)의 개발 패널 **채점** 버튼이나 경기 서랍의 개발 도구, 또는 `/app/dev/label.html`.
2. **판정자**(user / reviewer)를 고른다. **차례**: 첫 판정 100장, 두 번째 판정자는 20장(일치율용).
3. 프레임마다
   - 공: 주황 원(자동 B2 공)이 있으면 맞음/틀림/불확실. 실제 공이 다른 곳에 있으면 **공 위치 찍기(B)** 로 공 중심 클릭. 공이 없으면 **공 없음(0)**.
   - 선수 박스: 고른 판정(맞음 1 / 틀림 2 / 불확실 3)으로 박스를 클릭. 노란 점선 = 미판정. **남은 박스 모두 맞음**으로 나머지를 한 번에.
   - 놓친 선수: **선수 박스 추가(A)** 로 끌어 그리기(파란 박스, 다시 클릭하면 지움).
   - 확대/축소, "맞음 박스 숨기기", "영상으로 앞뒤 보기"(그 시각으로 이동)가 있다.
   - 채울 수 없는 프레임은 "채울 수 없음" 체크 + 메모에 이유.
4. **저장하고 다음(Enter)** → 다음 미저장 프레임으로 넘어간다. 다시 저장하면 이전 판은 `history/`에 남는다.

## 파일 (`analysis/work/labels/`, git 제외 폴더, 이 PC 안에만)
- `holdout.json`(v1), `holdout-v2.json`(현재): 선정 기록(seed 20261120, 칸별 후보·뽑은 수, 장면, 프레임·초, 그림·검출·영상 sha256, 두 번째 판정 20장). 만든 뒤 고치지 않는다. 각 `.sha256` 파일.
  - v2 이유: v1의 `frames[].scene` 기록 버그(1Q 장면을 2Q 경기장 자료로 계산). 선정 프레임·그림은 v1과 동일.
- `frames/q{q}_f{frame}.jpg`, `det/q{q}_{frame}.json`(화면에 겹치는 B2 공 + 사람 ≥0.3, 채점 B2 입력과 동일)
- 정답: `q{q}_{frame}.json`(첫 판정), `second/…`(두 번째), `history/`(수정 전 판)
- 채점 결과: `score-<모델>.json`·`.md`, `agreement.json`

## 선정 결과(holdout-v2)
- 1Q 50: 왼쪽 골 15 · 하프라인 17 · 오른쪽 골 18 · 판단 불가 0(후보 중 1%라 실제 비율대로 0)
- 2Q 50: 왼쪽 골 9 · 하프라인 13 · 오른쪽 골 22 · 판단 불가 6
- 5프레임 격자(B2 공 검출 간격), 최소 간격 20초, 보호 300–310·600–610초 ±10초·dev 900–960초 ±10초·tuning ±10초·처음/끝 10초 제외
- 장면 = 경기장 맞춤(v5.5) 시야를 판 안으로 자른 무게중심 X. 흐림은 따로 판정하지 않는다.

## 도구(dev)
- 선정·생성: `analysis/train/.venv/Scripts/python.exe analysis/labels_prepare.py [--version v3 --reason …]`(`--dry-run` 가능)
- 채점: `python3 analysis/labels_score.py`(B2) · `--dets 파일 --name trial --contaminated` · `--agreement`
  - 공: 프레임당 최고 점수 1개(≥0.3), 정답 점에서 12 px 안이면 맞음. 정답 공 '불확실' 프레임은 따로 센다.
  - 선수: IoU ≥0.5 탐욕 매칭, 불확실 정답 박스와 겹친 검출은 오검출이 아니라 '불확실'로 따로.
  - 한계: 선수 정답 박스 대부분이 B2 화면의 자동 박스를 "맞음"으로 확인한 것이라 박스 모양은 자동 검출 그대로다.
  - 'dev-test' 판정은 채점에서 뺀다.
- 서버: `scripts/label_api.py`(127.0.0.1만, 같은 출처만, JSON만, holdout 프레임만, `analysis/work/labels` 안 정해진 이름만 읽기). `serve_local.py`는 클래스 끝(원래 165행 뒤)에 위임 메서드만 추가했고 165행 `except ConnectionError:pass`는 내용·줄 번호 그대로.
- 학습 제외: `analysis/work/train/build_dataset.py`가 최신 holdout ±10초를 train·valid에서 뺀다(holdout 파일 없으면 멈춤). `--check-only`는 영상을 읽지 않고 결과만 출력.

## 확인 결과
- `build_dataset.py --check-only`: 고른 프레임 중 holdout ±10초 안 = 0(1–4Q). 1Q 후보 1646→348, 2Q 1618→415(3·4Q 영향 없음).
  - **주의:** 50장 × 20초가 1·2Q 시간의 약 70%를 덮어 1·2Q 학습 후보가 74–79% 줄어든다. ±10초 유지 여부는 PM·사용자 판단.
- 시범 학습 데이터(train 2030장) 중 758장이 holdout ±10초 안, 9장은 holdout과 같은 프레임 → 시범 모델 점수는 오염됨(채점 시 `--contaminated`).
- 실제 앱(headless Chrome, 1440·480): 판정자 미선택 시 저장 막힘, 판정·추가·저장·다음 이동, JSON 생성, localStorage 미사용, 외부 요청 0, 480 가로 넘침 없음. dev-test 2장은 확인 후 지움.
- 테스트: node 87/87, python `tests/analysis` 152 OK(새 `test_labels.py` 15), `tests/` 3 OK.
