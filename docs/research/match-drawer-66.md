# #66 경기 서랍 구현 (dev, 2026-12-10)

사용자가 고른 시안 2(첫 화면이 경기 화면, 머리의 `경기 ▾` 단추가 경기 표 서랍을 연다)를 만들었다. 기능 스위치 `match-drawer`는 `hidden`이라 개발 모드(`?dev=1`)에서만 보이고 라이브(8765)는 그대로다. 설계는 `docs/design/page-structure-66.md`, 시안은 `docs/design/mock-66/option-2.html`이다.

## 만든 것
| 파일 | 하는 일 |
|---|---|
| `analysis/dashboard_export.py` | 지표 파일을 읽어 `app/auto/dashboard.json` 하나로 쓴다. 자료가 없는 지표는 null |
| `app/dashboard_core.mjs` | 표 줄·지표 글 계산. null은 '안 잼' |
| `app/match_drawer.mjs` | 서랍 화면. 처음 열 때 `dashboard.json`을 한 번 읽는다 |
| `app/index.html`, `app/main.mjs`, `app/styles.css` | 머리 단추와 서랍, 스위치가 켜지면 '경기' 고르기 칸을 숨기고 YouTube 링크 칸을 서랍으로 옮긴다 |
| `app/release.json`, `app/release.mjs` | `match-drawer`(#66, hidden) |

## 대응표 반영
- 유지: `app/index.html`(경기 화면). 머리에 `경기: <이름> ▾`.
- 합침: 경기별 지표(`drafts/dashboard-01`의 생각)는 서랍 표와 '지표 자세히'로 들어갔다. 시안 파일은 그대로 두었다.
- 뺌: `app/label.html`은 지웠다(옛 책갈피, 링크 0개. 리뷰 N1). `review-studio.html`, `design-01.html`, `design-01-intro.html`은 Codex 파일이라 지우지 않았고 어디서도 링크하지 않는다.
- 개발 모드: 서랍의 '개발 도구'에 채점, 두 시점 정렬, 경기 이벤트, #64 정답, #65 검증(`app/dev/verify65.html?match=<카메라 2대 경기>`, 리뷰 N2) 5개. 서비스 모드에서는 링크를 만들지 않는다.

## 지표와 자료
| 서랍 값 | 자료 |
|---|---|
| 원스FC: 경기장 안 선수 13.8–14.2명, 공 위치 57–66%, 공 튐 85–159회, 경기장 보정 83–97% | `analysis/work/quality/quality.json`(12-05) 쿼터 1–4의 최소–최대 |
| 26.12.26: 선수 튐 1.5% → 1.6%, 공 보이는 프레임 8,285 → 11,809(+43%), 공 5 m 안 1 → 5(26순간) | `analysis/work/m65/judge65-261206_01-all.json` |
| 상태 | 원스FC = `app/auto-v5` 자료 있음 → 완료. 26.12.26 = judge65 `adopt: null` → 통합 대기 |
| 갱신 | 경기장 파일 `generated`, 지표 파일 수정 날짜 |

- 경기마다 잰 방법이 다른 지표는 '안 잼'이다(두 경기 14칸 중 7칸). 0이나 빈칸은 없다.
- 26.12.26 값은 조정 자료라 '판정 전 값'으로 적는다.
- `app/auto/`는 git 밖이다. 자료가 바뀌면 `python3 analysis/dashboard_export.py`를 다시 돌린다. 파일이 없으면 서랍은 경기만 보이고 값은 모두 '안 잼'이다.

## 확인 (8792/9242, 캡처·결과는 작업 폴더)
| 점검 | 결과 |
|---|---|
| `node --test tests/dashboard.test.mjs` | 3개 통과 |
| `node --test tests/release.test.mjs` | 6개 통과 |
| `python3 -m unittest tests.analysis.test_labels` | 16개 통과(`/app/label.html` 404, `/app/dev/label.html` 200) |
| `tests/app_issue66_drawer_check.js` 개발(`dev=1`, 1440·390) | 단추 보임, 서랍 왼쪽 400 px(390에서는 390 px), 경기 2줄(57–66%, 5/26), 줄 링크 1번 누름, 개발 링크 5개 모두 200, 열기 전 `dashboard.json` 요청 0·연 뒤 1, 가로 넘침 없음, Esc로 닫힘, 외부 요청 0 |
| 같은 점검, 경기 `261206_01` 안에서 | 단추 글과 현재 줄이 그 경기 |
| 서비스(`--release live --rel match-drawer=live`, 1440·390) | 서랍 보임, 기본 경기 1줄, 개발 링크 0개 |
| 라이브(`--release live`) | 단추 숨김, `dashboard.json` 요청 0, YouTube 칸은 파일 메뉴 그대로 |
| `tests/app_issue23_main_check.js` 경기 모드(개발 설정, `dev=1` 없음) | 전과 같음(경기 고르기 칸 그대로) |

재현 예: `python3 scripts/analysis_probe.py appcheck --out <폴더> --check-script tests/app_issue66_drawer_check.js --check-arg '{"mode":"dev"}' --app-query dev=1 --release dev --widths 1440,390 --app-port 8792 --cdp-port 9242`

## 하지 않은 것·한계
- 시안의 `분석` 단추(링크를 넣으면 분석 시작)는 없다. #55 분석 실행기가 아직 없어서다. 서랍의 YouTube 칸은 지금의 '링크 재생'이다.
- '분석 중' 상태(진행률)도 같은 이유로 없다.
- `quality.json`은 12-05 자료다. 다시 재지 않았다.
- 원스FC는 `matches.json`에 없어 서랍과 내보내기 스크립트에 이름이 박혀 있다(`app/model.mjs`의 기본 경기와 같다).
- 라이브에 켜려면 `release.json` 상태를 바꾸고 라이브 폴더에서도 `dashboard_export.py`를 돌려야 한다. 그 폴더에는 `analysis/work/`가 없을 수 있다(미확인).
