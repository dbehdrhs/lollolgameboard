# 사람 판정 도구 독립 점검 (사용자 안내 전)

- 작성: `product-reviewer@lollolfc`, 2026-11-16
- row: `qitem-20261116122056-37d9ac01` / dev 결과 `qitem-20261116122020-99517755`
- 대상: `analysis/judge/`, `scripts/analysis_serve.py`, `docs/human-judgment-guide.md`, `analysis/judge/start-judge.cmd`
- 결론: 항목 정확성, 편향 방지, 표시 위치, 저장·재개는 **통과**. **결함 1건(높음): 설명서와 실행기에 적힌 주소가 404**라서 사용자에게 안내하기 전에 고쳐야 한다. 그 밖에는 제안 수준이다.

## 결함

| # | 심각도 | 안내 전 수정 | 내용 | 재현 |
|---|---|---|---|---|
| D1 | 높음 | **필요** | 설명서 1절 2항과 `start-judge.cmd`가 안내하는 `http://127.0.0.1:8766/analysis/judge/`는 404 Not Found를 돌려준다. `/analysis/judge`, `/analysis/judge/?bundle=A`도 404다. `/analysis/judge/index.html`만 200이다. 원인은 `resolve_static`이 빈 상대경로(`rel==''`)를 None으로 처리하는 것이다. 테스트(`tests/analysis/test_judge.py` 149행, `judge_browser_check.js`)는 `index.html` 주소만 확인해서 이 문제를 잡지 못했다. 사용자가 설명서대로 하면 첫 화면이 오류다. | 서버 실행 후 `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8766/analysis/judge/` → `404`. Windows `start-judge.cmd`로 실행해도 같다(아래 6절). |

수정 방향(제안): 서버가 `/analysis/judge/`를 `index.html`로 처리하게 하거나, 설명서와 실행기 문구를 `…/analysis/judge/index.html`로 바꾼다. 어느 쪽이든 그 주소 자체를 테스트에 넣는다.

## 1. 항목 정확성 — 통과

독립 대조 스크립트: `qa/judge-check/verify_items.py`(항목 생성 코드를 쓰지 않고 원본에서 다시 계산). 결과: `qa/judge-check/items-verify-result.json`.

- **고정 라벨 무결성**: `tuning-full-freeze.json`(06:08:55Z)의 sha256 31개가 모두 일치한다. 라벨은 수정되지 않았다.
- **A (17)**: 고정 라벨에서 `ball_frame_status`가 `visible`이 아닌 샘플을 직접 뽑으니 18장이었고, 하드코딩된 `A_SAMPLES`와 같다. exp4 `predictions_tuningpts_q*_full+sq420ball+{B2,B2t}.json`에서 선택된 공은 B2 5개, B2t 17개다. 같은 bbox 기준으로 합치면 17개이고 항목과 정확히 일치한다(누락 0, 초과 0). 규칙 메타 불일치 0건, 선택 없는 샘플은 `q2-tuning-36` 하나다. 항목의 `pts_ticks`는 라벨의 `decoded_pts_s × 12800`과 18장 모두 같다. 샘플당 항목이 하나라 같은 장면이 두 번 나오지 않는다.
- **B (15)**: `exp5/…/tracks/reassociations.json`에서 상체색 거리 60 이상인 것을 뽑으면 15건(R5, R11–R15, R17, R18, R20, R22, R23, R26, R29, R33, R34)이다. 항목 15개의 전/후 프레임, bbox, review_id가 모두 일치한다. 맥락 박스의 끊기기 전 마지막 프레임과 이어진 후 첫 프레임도 원본 bbox와 같다. 끊긴 간격은 3–17프레임으로, 모두 이동 제한(±25) 안에 든다.
- **C (30)**: 플래그 풀(near_person_feet 159, world_static_long 119, off_turf 103)을 다시 만들고 시드 20261116으로 다시 표본을 뽑으면 항목 30개와 집합이 같다. 플래그별 10개이고 서로 겹치지 않는다. 표본을 뽑은 이유가 된 플래그는 메타에서 모두 참이다. 시드는 `items-report.json`에 기록돼 있다.

## 2. 편향 방지 — 통과 (참고 1건)

- 공개 항목 키는 A `id, bundle, video_path, quarter, frame_index, pts_ticks, sample_id, sample_image, target`, B `… before, after, context_boxes`, C `… target`이다. 점수·규칙·플래그·모델·출처 필드는 없다.
- 화면 텍스트(DOM)와 페이지가 실제로 불러온 자원은 `judge.mjs`, `judge_core.mjs`, `items-public-A.json`, `/api/judgments`, 영상뿐이다. 점수나 출처 정보는 나오지 않는다.
- 서버 거부(404) 확인: `items-meta-A.json`, `items-report.json`, `build_items.py`, `judgments.py`, `__pycache__/*.pyc`, `start-judge.cmd`, `../`·`%2e%2e`·`%2f`·`./` 우회, `qa/vision-accuracy/annotations/**`, `frames/q1-validation-300.png`, `frames/q1-holdout-600.png`, `evidence/validation.json`, `analysis/work/**`. 허용(200): `items-public-A.json`, `frames/q*-tuning-*.png`.
- 참고(결함 아님): A 공개 항목에 `sample_id`(예: `q1-tuning-44`)와 `sample_image`가 들어 있다. 화면에는 나오지 않고 판정 단서도 아니지만, 필요 없다면 빼는 편이 깔끔하다.

## 3. 표시 프레임·위치 — 통과

Windows Chrome 157 headless에 CDP로 신뢰된 클릭·키 입력을 보냈다. 스크립트: `qa/judge-check/judge-check.mjs`, 결과: `qa/judge-check/judge-browser-result.json`. 각 묶음의 첫 항목과 마지막 항목, 즉 A·B·C마다 2개씩 확인했다.

| 항목 | 확인 | 결과 |
|---|---|---|
| A 1/17 (`q1-tuning-44`), A 17/17 (`q2-tuning-34`) | 화면 영상 프레임과 고정 샘플 PNG의 픽셀 평균 차 | **0**. +1프레임에서는 19.2 / 11.2라서, 정확히 그 프레임임을 구분한다 |
| | 노란 박스 네 변이 bbox±6px 위치에 그려지는지 | 4/4. +1프레임에서는 0/4(기준 프레임에만 표시) |
| C 1/30, 30/30 | rVFC mediaTime과 PTS 일치(`화면 프레임 확인됨`), 노란 박스 위치 | 일치, 4/4 |
| B 1/15, 15/15 | `끊기기 전` 버튼 → before 프레임, 빨간 박스 4/4. `이어진 후` 버튼 → after 프레임, 파란 박스 4/4. 두 경우 모두 PTS 확인됨 | 통과 |

## 4. 저장·재개 — 통과 (시험 판정은 임시 폴더에만)

- 서버를 `--judgments-dir <임시 폴더>`로 띄우고 A 첫 항목에서 키 `1`, `q`를 눌렀다. 이 판정은 사용자 판정이 아닌 형식 시험이다.
- 저장 파일 `A-ball-selection-2026-11-16.json`의 내용: `schema=lollolfc-human-judgment/1`, `annotator=user`, `annotator_kind=human`, `human_verified=true`, `tool_version=judge-1.0`, `items_file_sha256`이 `items-public-A.json`의 실제 sha256(`f7719365…`)과 같고, 판정은 `{choice: ball, ball_state: ground, note: '', judged_at}`이다.
- 재개: 브라우저 저장소를 지우고 다시 열자 서버 기록에서 판정 1/17을 복원했다. 상태 문구 "이전 판정을 불러왔습니다"가 나오고, 판정하지 않은 다음 항목이 열렸다.
- 형식이 틀린 POST(annotator_kind=ai 등)는 400으로 거부되고 거부 사유가 나열된다.
- 정리: `qa/human-judgments/`는 점검 전후 모두 **존재하지 않는다**(시험 판정이 남지 않음). 시험 저장 파일은 프로젝트 밖 임시 폴더에만 있다. human_verified=true 표기 때문에 오해를 살 수 있어 프로젝트로 복사하지 않았다.
- 키 충돌 확인: `다음 항목`을 마우스로 누른 뒤 Space를 눌러도 항목이 넘어가지 않았다(버튼 이중 동작 없음). Enter는 설계대로 다음 항목으로 넘어간다.

## 5. 설명서 (`docs/human-judgment-guide.md`) — 제안만 (dev 문서는 수정하지 않음)

1. **(D1과 연동, 필수)** 1절 2항의 주소를 실제로 열리는 주소로 바꾼다.
2. **(권장) 6절 문구가 판정을 한쪽으로 유도할 수 있다.** A "자동 선택된 공 후보", C "자동으로 고른 공 중 무작위 표본"이라고 쓰면, 판정자는 기계가 공이라고 골랐다는 것을 미리 안다. 그러면 "공 맞음" 쪽으로 기울 수 있다. 예: "A·C: 영상 속 표시된 물체가 공인지 보는 항목" 정도로 중립적으로 쓰는 것을 권한다. 화면은 이미 중립이다.
3. (권장) 판정을 마친 뒤 할 일: 끝났는지 어떻게 아는지(진행 `17/17`), 결과 파일을 누구에게 어떻게 알리는지를 한 줄 추가한다.
4. (권장) "공 맞음"이면 상태를 골라 달라고 하지만, 도구는 상태 없이 넘어가도 완료로 센다. 상태가 비어 있으면 표시하거나, 설명서에 "선택 사항"이라고 명시해 둘 중 하나로 맞춘다.
5. (참고) 확대 보기는 박스와 원이 그려진 화면을 확대한다. 그래서 작은 공은 박스 선에 주변이 가려진다(스크린샷 A 1/17에서 공 지름 약 10px, 노란 사각 선이 바로 옆을 지남). 확대 보기에서 표시를 끄는 키가 있으면 도움이 된다. 현재 Z는 확대 보기 전체를 끈다.
6. 나머지 절차(창 유지, 묶음 선택, 선택지 기준, 단축키, 저장 위치, 중단·재개, 서버 저장 실패 시 내보내기)는 실제 동작과 맞다. 단축키 표도 화면 도움말과 같다.

## 6. 실행기 `start-judge.cmd` — 이 PC에서는 동작, 다른 환경 위험 기록

- 이 PC에서 `cmd.exe /c …\start-judge.cmd`를 실행하면 `analysis server http://127.0.0.1:8766`이 뜨고 `index.html`은 200이다. 다만 화면에 출력하는 안내 주소(`/analysis/judge/`)는 D1 때문에 404다.
- 다른 환경에서 깨질 지점:
  - `wsl.exe -d Ubuntu -u userh`: 배포판 이름(`Ubuntu`)과 리눅스 사용자(`userh`)가 고정돼 있다. 배포판이 `Ubuntu-24.04` 등이거나 사용자 이름이 다르면 실패한다. 기본 배포판·기본 사용자를 쓰도록 `-d`/`-u`를 빼는 것을 제안한다.
  - WSL 안에 `python3`가 있다고 가정한다.
  - 8766 포트가 사용 중이면 실패한다(`errorlevel` 때문에 창이 pause로 멈추므로 오류는 보인다).
  - 브라우저를 자동으로 열지 않는다. 사용자가 주소를 직접 입력해야 한다(설명서에는 적혀 있음).
  - `%~dp0..\..`와 괄호·한글이 든 경로는 인용부호 안이라 이 PC에서는 문제없었다. 파일은 ASCII + CRLF다.
  - Ctrl+C를 누르면 cmd가 "일괄 작업을 끝내시겠습니까 (Y/N)?"를 물을 수 있다. 설명서에 한 줄 적어 두면 좋다.

## 실행·정리 기록

- 서버: `python3 scripts/analysis_serve.py --port 8766 --judgments-dir <scratchpad 임시 폴더>`. 점검 후 종료했다. 실행기로 띄운 서버도 확인 후 종료했다.
- Chrome 임시 프로필(`%TEMP%\lollolfc-judge-qa-<uuid>`)은 삭제했고, 남은 Chrome 프로세스는 0개다.
- 코드·dev 문서·고정 라벨은 수정하지 않았다. 추가한 파일은 `qa/judge-check/` 아래 4개와 이 문서다.
- 확인하지 못한 것: 헤드 있는 일반 Chrome 창에서 사람이 직접 하는 조작, `앞뒤 재생`의 재생 구간 정확도(재생 뒤 기준 프레임으로 돌아오는 것만 간접 확인), B 묶음의 저장(형식 검증 코드가 A와 같아 A로만 시험), 키 `n`/`p`/`z`/`Home`.
