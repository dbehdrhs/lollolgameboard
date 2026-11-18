# 실험 4 최종 선택 예비 비교

**AI 예비 정답 기준, 사람 검수 아님. evaluation_ready=false.** 실패 식별자 4개가 개발에 공개된 tuning이라 과적합 위험이 있다. 개선 성공·독립 검증 통과로 결론 내리지 않는다.

고정 라벨 30개 해시 확인. 지정 영상 디코드 predictions 8개의 PTS를 PNG 정답과 정확히 대조했다. 중심 확실 공 12장만 평가하고 불명 18장은 제외했다. 최종 선택 관측에 점수≥0.3 필터를 다시 적용하지 않았다. 추정은 검출 TP/FP에서 제외했다.

| 방법 | TP | FP | FN | Recall | Precision | 중심 중앙값/P95 px |
|---|---:|---:|---:|---:|---:|---|
| B2 | 8 | 0 | 4 | 66.7% | 100.0% | 0.58/1.42 |
| B2t | 12 | 0 | 0 | 100.0% | 100.0% | 0.54/3.75 |

## 최종 관측 선택: 매칭·오선택 출처와 원점수

| 방법 | 표본 | 판정 | selection_source | original_score |
|---|---|---|---|---:|
| B2 | q1-tuning-34 | matched | B2_score | 0.62472 |
| B2 | q1-tuning-36 | matched | B2_score | 0.86260 |
| B2 | q1-tuning-38 | matched | B2_score | 0.78372 |
| B2 | q1-tuning-41 | matched | B2_score | 0.60490 |
| B2 | q1-tuning-46 | matched | B2_score | 0.30993 |
| B2 | q1-tuning-49 | matched | B2_score | 0.78804 |
| B2 | q3-tuning-34 | matched | B2_score | 0.36729 |
| B2 | q3-tuning-38 | matched | B2_score | 0.71172 |
| B2t | q1-tuning-34 | matched | B2_score | 0.62472 |
| B2t | q1-tuning-36 | matched | B2_score | 0.86260 |
| B2t | q1-tuning-38 | matched | B2_score | 0.78372 |
| B2t | q1-tuning-41 | matched | B2_score | 0.60490 |
| B2t | q1-tuning-46 | matched | B2_score | 0.30993 |
| B2t | q1-tuning-47 | matched | track_lowscore_candidate | 0.06581 |
| B2t | q1-tuning-48 | matched | track_lowscore_candidate | 0.07333 |
| B2t | q1-tuning-49 | matched | B2_score | 0.78804 |
| B2t | q3-tuning-32 | matched | track_lowscore_candidate | 0.23364 |
| B2t | q3-tuning-34 | matched | B2_score | 0.36729 |
| B2t | q3-tuning-38 | matched | B2_score | 0.71172 |
| B2t | q4-tuning-36 | matched | track_lowscore_candidate | 0.10189 |

B2의 original_score 필드가 없는 경우 confidence를 원점수로 기록했다. 값 변경·재선택은 하지 않았다.

## 불명 18장 선택: 판정 없이 출처·점수별 개수

| 방법 | 출처 / 점수 | 개수 |
|---|---|---:|
| B2 | B2_score / >=0.3 | 5 |
| B2t | B2_score / >=0.3 | 5 |
| B2t | track_lowscore_candidate / <0.3 | 12 |

## 추정과 재시작

- B2: 이 30개 PTS에서 추정 0개, 추정 프레임 coverage 0/30. 추정 오차는 표본이 없으면 N/A. 전체 250프레임 추정 부재를 뜻하지 않는다.
- B2t: 이 30개 PTS에서 추정 0개, 추정 프레임 coverage 0/30. 추정 오차는 표본이 없으면 N/A. 전체 250프레임 추정 부재를 뜻하지 않는다.

case3_sheet.png의 1110–1142 시트를 AI 시각 판독: **같은 사람의 ID 변경(예비)**, p21→p25 (마지막 1120, 새 시작 1132, 간격 12프레임). 밝은 상의 선수가 화면 안에서 오른쪽으로 이어지고 새 박스가 그 선수를 따라간다. 경계 거리는 약279–287px로 화면 밖 퇴장 근거는 없다. 낮은 해상도·겹침 때문에 사람 신원 확정이나 전체 ID-switch 수치가 아니다.

발 접점·추적 전체 정확도·경기장 좌표는 미평가. 기존 라벨/eval1/eval2/개발 결과를 수정하지 않았다. 계산·입력 해시·선택 및 추정 상세는 qa/vision-accuracy/evidence/eval4-results.json, 재현 코드는 qa/vision-accuracy/eval_detect4.py다.
