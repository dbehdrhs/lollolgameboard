# 사고 기록: 점검이 사용자 정답 1건을 덮어씀 (#36, 2026-12-02)

## 무엇이
- **언제:** 2026-12-02 01:19:45Z(저장 시각). 복원은 약 1분 뒤 같은 작업 중에 했다.
- **누가·왜:** dev가 #36 수락 기준 AC8('개발 모드로 기존 점검이 돈다')을 확인하면서 `tests/app_label_check.js`를 실제 앱 서버에 돌렸다(`--app-query dev=1`).
- **무엇이 바뀌었나:** 이 점검은 판정자 `dev-test`로 첫 프레임을 판정해 저장한다. 서버(`scripts/label_api.py`)는 실제 정답 폴더 `analysis/work/labels`에 저장한다. 그래서 다음 1건이 바뀌었다.
  - 파일: `analysis/work/labels/q1_000360.json`(1Q 프레임 360 = 14.4초, holdout-v2 평가 프레임, pass 1)
  - 바뀌기 전: rater `user`, revision 1, saved_at 2026-11-20T07:34:46Z, md5 `cc0a3d8deb76ee31c570e51accf11cbd`
  - 바뀐 뒤: rater `dev-test`, revision 2, note `dev-test 자기 확인(지울 파일)`. 이 판의 md5는 남기지 않았다.
- **다른 영향:** 없다.
  - 다른 정답 파일, `second/`, `agreement.json`은 바뀌지 않았다.
  - 이 사이에 평가·학습 스크립트를 돌리지 않았다. 오염된 판을 읽은 결과물은 없다.

## 복원 방법
1. `analysis/labels.py save_label`은 덮어쓰기 전 파일을 `labels/history/<이름>-p1-<시각>.json`에 **바이트 그대로** 남긴다.
2. `history/q1_000360-p1-20261202011945.json`을 `q1_000360.json`으로 복사했다. `cmp`로 같음을 확인했고, md5가 `cc0a3d8d…`로 돌아왔다.
3. 이 실행이 만든 history 파일은 지웠다. 11-20의 `history/q2_035845-…` 파일은 원래 있던 것이라 그대로 두었다.
4. `dev-test` 흔적을 찾아보니 정답 폴더에 0건이다.

## 다시 생기지 않게 (PM 결정 12-02 01:22Z, #36 후속 수정)
- **`scripts/label_api.py`**
  - 환경변수 `LOLLOLFC_LABELS_DIR`로 시험 정답 폴더를 줄 수 있다.
  - 그 폴더에는 `TEST_LABELS` 표식이 있어야 한다. 실제 폴더 자체나 그 안이면 거절한다. 거절하면 읽기·쓰기 모두 503이다.
  - 시험 폴더에 없는 그림·자동 검출(`frames/`, `det/`)은 실제 폴더에서 **읽기만** 한다.
  - `/api/labels/status`에 `test_folder`를 더했다.
  - 기본(환경변수 없음)은 예전 그대로 실제 폴더다. 사용자의 채점 화면은 바뀌지 않는다. `serve_local.py`는 고치지 않았다(165행 유지).
- **`scripts/analysis_probe.py appcheck --labels-test`**
  - `--out/labels-test`에 시험 폴더를 만든다. `TEST_LABELS` 표식을 두고 holdout만 복사한다.
  - 그 폴더로 서버를 띄운다.
- **`tests/app_label_check.js`:** 시작하기 전에 `/api/labels/status`의 `test_folder`를 본다. `true`가 아니면 아무것도 저장하지 않고 `aborted`로 멈춘다.
- **확인**
  - 플래그 없이 실행: `aborted: true`, 저장 0
  - `--labels-test`로 실행: 시험 폴더에만 `q1_000360.json`(dev-test, revision 1)이 생겼다. 그림·검출 표시는 정상이다.
  - 두 실행 모두 실제 정답 `analysis/work/labels/*.json` 전체 md5가 `45945946…` 그대로이고, history도 그대로다.
  - 실행 전에 실제 정답 사본을 떠 두었다(작업용 임시 폴더).
- **단위 시험:** `tests/analysis/test_labels.py`의 `LabelsFolderGuardTests`(표식 없음·실제 폴더·그 안은 거절, 표식 있는 임시 폴더는 허용)

## 실제 사용자 자료에 쓰는 다른 점검·도구 (grep 전수, 2026-12-02)
| 파일 | 쓰는 곳 | 판단 |
|---|---|---|
| `analysis/labels.py save_label` | 정답 파일 | 채점 화면 API만 부른다. 위 보호가 적용된다 |
| `analysis/labels_prepare.py` | `frames/`, `det/`, 새 `holdout*.json` | 정답 파일은 쓰지 않는다. 같은 이름 holdout이 있으면 아무것도 쓰기 전에 멈춘다(이미 있음) |
| `analysis/labels_score.py` | `agreement.json`, `score-*.json/md` | 보고서만 쓴다. 정답은 읽기만 한다 |
| `analysis/ball_eval_holdout.py` 등 평가·학습 스크립트 | 자기 출력 폴더 | 정답은 읽기만 한다. `dev-test`는 평가에서 뺀다 |
| `tests/analysis/test_labels.py` | 임시 폴더 | 실제 폴더를 쓰지 않는다 |
| `analysis/work/labels-check/check-expr.js` | (예전 점검 실행이 남긴 생성 사본) | 보호 문구가 없는 옛 사본이다. 다시 돌리지 않는다. 지금 점검은 `tests/app_label_check.js`를 쓴다 |
| 프로젝트 JSON·명단 | 브라우저 localStorage | 앱 점검은 매번 새 임시 프로필이라 사용자 브라우저 자료에 닿지 않는다. 명단 파일은 아직 없다 |

## 규칙 (PM)
실제 사용자 자료(정답, 프로젝트 JSON, 명단)에 쓰는 점검은 실행 전에 반드시 사본을 쓴다.
