# 영상 분석 0'단계 실제 수행·제한 보고

2026-11-15 · product-reviewer@lollolfc · qitem-20261115051509-95df4c4e

## 결과

**설치 없이 원본 크기 프레임 60장을 실제 추출했다.** 정답 스키마와 manifest, 소수 AI 예비 표시를 작성했다. 사람 정답 검수·전수 라벨·조건별 연속 시각 검토는 완료하지 않았으며 **evaluation_ready=false**다. 자동 검출·보정·추적·정확도 측정은 수행하지 않았다.

| 산출물 | 실제 상태 |
|---|---|
| qa/vision-accuracy/annotation.schema.json | JSON Schema Draft 2020-12, 기존 jsonschema로 check_schema 통과 |
| qa/vision-accuracy/manifest.json | 4쿼터×3split, 구간·선정 사유·조건 미확인·샘플 PTS/해시·라벨 완전성 기록 |
| qa/vision-accuracy/frames/*.png | 60장, 각 split 쿼터당 5장, 모두 1280×720 |
| qa/vision-accuracy/evidence/extraction.json | 12개 구간의 프레임 정보와 연속 재생 표시 콜백 기록 |
| qa/vision-accuracy/evidence/validation.json | PNG 헤더·해상도·60개 SHA256 일치, 요청/표시 PTS 불일치 0, 예비 파일 2개 schema 유효 |
| qa/vision-accuracy/evidence/sheet-*.png | tuning/validation/holdout 각 20장 시트, 직접 시각 열람 |
| qa/vision-accuracy/annotations/*.json | 원본 프레임 2장의 일부 객체만 AI 예비 표시. holdout 라벨 없음 |

## 구간과 조건

PM이 승인한 각 쿼터 tuning=[20,100), validation=[300,310), holdout=[600,610)초를 bootstrap 구간으로 기록했다. tuning 추출·연속 디코딩은 그중 [30,40)초이며 프레임 30/32/34/36/38초다. validation은 300/302/304/306/308초, holdout은 600/602/604/606/608초를 추출했다. 모두 원본 파일 내부 시각이다.

모델 출력을 보기 전에 구간을 기록했으며 자동 결과에 맞춰 고르지 않았다. 각 10초 후보는 실제 Chrome에서 재생됐고 구간별 250~251개 표시 프레임 콜백이 관측됐다. 그러나 **연속 디코딩과 연속 시각 판독은 다르다.** Reviewer가 실제 눈으로 본 범위는 2초 간격 시트 60장과 원해상도 1Q tuning 30초/validation 300초 두 장이다. 12개 클립을 사람이 연속 시청한 것으로 주장하지 않는다.

표본에서 먼 선수, 프레임 경계 인물 절단, 시각에 따른 경기장 화각 변화, 원본 validation 300초의 작은 공을 확인했다. 완전가림·공중공·흐림 분류·표본 사이 팬/줌/컷의 전 조건은 확정하지 못했다. 따라서 구간을 최종 조건충족 holdout으로 봉인하지 않았다. 추가 연속 시각 검토와 부족 조건의 보완 구간을 먼저 확정해야 한다. 개발자가 이미 사용한 구간 여부도 확인해야 한다.

validation/holdout 내용·좌표를 개발자에게 보내지 않았다. 팀 규약상 개발은 tuning만 읽는다. 공유 파일 시스템의 디렉터리 분리는 OS 권한 격리가 아니며 별도 권한 변경은 하지 않았다.

## 예비 표시 수와 제외

| split | 표시 프레임 | 선수 레코드 / 접점 후보 | 공 레코드 / 중심 후보 | 점 표시 제외 |
|---|---:|---:|---:|---:|
| tuning | 1 | 2 / 1 | 1 / 0 | 선수 발 화면밖 1, 공 위치 미확실 1 |
| validation | 1 | 1 / 1 | 1 / 1 | 영상상 중심 기준 제외 0 |
| holdout | 0 | 0 / 0 | 0 / 0 | 라벨 미착수 |

모든 표시는 **AI 시각 예비 판독**이며 사람 표시자나 검수자의 정답이 아니다. `annotator_kind=ai_visual_review`, `human_verified=false`, `annotation_status=provisional`이다. 시각상 좌표와 불확실성 반경은 최초 판독자의 예비 추정이며 측정된 사람 오차가 아니다. 각 프레임의 `coverage=partial-selected-objects`, `completed_rois_px=[]`, `unlabelled_policy=unknown-do-not-score`를 명시했다. 완료된 전체 프레임 또는 ROI는 0개다.

미표시 선수·공이 없다는 뜻이 아니므로 이 파일로 전체 TP/FP/FN, precision/recall, 위치 성능을 계산하면 안 된다. uncertain 공 레코드는 가시적 공 존재·화면밖을 확정한 것이 아니며 좌표 null이다. validation 공은 영상상 중심 후보가 있지만 접지가 불확실해 support_state=uncertain, field_xy=null이다. 경기장 좌표는 전 레코드 null이며 보정점 라벨도 0건이다.

## PTS·해상도·추출 재현

`extract.html`은 HTMLVideoElement의 requestVideoFrameCallback에서 mediaTime을 읽고 해당 프레임을 원본 크기 canvas에 그렸다. 요청 시각/currentTime과 decoded_pts_s를 따로 보존했다. presentedFrames는 이번 재생의 표시 카운터이지 원본 프레임 번호가 아니므로 frame_index는 null로 둔다. 코덱의 정수 PTS/time_base를 직접 demux한 것이 아니라 브라우저가 디코딩 후 제공한 초 단위 표시 시각이다.

최종 성공 경로는 `qa/vision-accuracy/extract-http.mjs`의 기존 Node 내장 HTTP 서버(127.0.0.1:9473) → 기존 Windows Chrome 별도 headless 프로필 → loopback POST 결과 수집이었다. 사용자 로그인 프로필을 쓰지 않았다. 새 패키지·모델·영상 다운로드는 없고 원본 MP4는 GET/Range로 읽었다. 전체 원본 해시는 계산하지 않았으므로 원본 전체 해시 불변 검증이라고 표현하지 않는다.

초기 extract.ps1은 Windows 실행 정책 PSSecurityException/UnauthorizedAccess로 파일 로드 전에 실패했다. ExecutionPolicy 변경·Bypass·Unrestricted 또는 같은 파일의 인라인 강행을 하지 않았다. 다음 WSL Node→Windows CDP(9472)는 Windows에서는 대상 페이지가 확인됐지만 WSL에서 접근하지 못해 프레임 0장이었다. 이후 승인된 Node HTTP 역방향 경로로 성공했다. 실패한 도구도 원인 추적용으로 남겼으며 그대로 재실행하도록 권하지 않는다.

Chrome 정리는 자기 생성 프로필 GUID와 PID가 일치하는 프로세스만 대상으로 했다. 프로필은 삭제하지 않고 evidence 아래 보존했다. 최초 정리 명령은 CIM 필터 인용 오류, 다음 명령은 부모 종료 뒤 자식 소멸 경합으로 일부 종료 후 실패해 잔여 프로세스를 다시 점검했다. 최종 잔여 확인은 아래 기록한다. 사용자 Chrome 일괄 종료·설정 변경은 하지 않았다.

## 사람 판독 오차 측정 제안

좌표를 숨긴 원본과 인접 프레임을 주고 동일한 사람에게 시간 간격을 둔 무작위 순서 재표시를 요청한다. 첫 표시를 참조하지 않고 접점·공 중심·가시성·접지 여부를 기록하게 한다. 같은 표시자 내부 거리 중앙값/P95와 null/유형 불일치를 계산하고, 별도 사람 2인의 독립 표시가 확보되면 표시자간 오차도 분리한다. AI의 재판독을 사람 오차로 부르지 않는다. 이번에는 재표시 시험·사람 검수·오차 측정 모두 미실행이다.

## 사용자 확인과 후속 미결

05:24Z external-lollolfc-field-lines를 통해 “주황색선은 어린이용으로 해당 경기에서는 필요없음” 사용자 확인을 받았다. 계약과 manifest에 흰 선 사용/주황 선 보정 제외를 반영했다. 픽셀이나 주황색 물체를 지우지 않았고 실제 경기장 치수는 여전히 미확인이다.

Lead 후속: 연속 시각 검토와 부족 조건·개발 구간 비사용 확인 후 최종 manifest freeze, 사람 독립 표시자 확보와 전수/ROI 정답 완성, AI 표시의 검수 또는 교체, 흰색 기준점 대응과 별도 검증점 확보. 자동 개발 결과가 나온 뒤 별도 정확도 평가 row가 필요하다. 수치 임계값은 측정 후 사용자 제안이며 이번에 확정하지 않았다.

이 보고의 완료 범위는 무설치 추출·검증 준비의 실제 산출과 제한 인계다. 0'단계 전체 조건 충족이나 제품 분석 정확도 달성을 완료로 판정하지 않는다.

## 인계와 실행 정리

최종 scoped Windows 정리 명령은 exit 0, “Remaining owned QA Chrome processes: 0”을 반환했다. 최초 두 추출 프로필만 대상으로 했고 프로필 파일은 보존했다. 9473 HTTP 추출 서버도 Node 작업 종료 시 닫혔다. 인계 큐는 qitem-20261115054304-d258c7ad이며 PM은 이를 수락하고 qitem-20261115054349-607e3dca로 후속 0b 작업을 배정했다.
