# 통합 검증 기록 (운영자용 합본, PM 관리)

각 항목에는 누가 실행했는지를 적는다. **PM이 직접 재현하지 않은 것은 '보고'로 표시한다.**

## 1. 외부 조정자 실측 (보고, 2026-11-24 09:48Z, qitem-20261124094833-51a528651ba74a91)
- **조건:** 프로그램 2개(orchestrator, pm)를 빌드해 실제 OS 하위 프로세스로 실행했다. 네트워크는 loopback 가짜 GitHub였고, rig는 가짜 실행 파일이었다. 실제 GitHub 자격증명은 쓰지 않았고, 실제 큐 row도 만들지 않았다.
- **흐름과 결과:**
  1. `pm create --apply`로 이슈 #9를 만들었다(명세, 담당 dev, P1, READY).
  2. `orchestrator run --once --dry-run` → 큐 create 0회
  3. `orchestrator run --once`를 2개 동시에 실행했다. 하나는 `lock_busy`(exit 3)로 끝났고, 실제 create는 1회였다.
  4. 이슈 제목을 바꾸고 다시 실행했다 → tries 1 그대로. 다시 배정하지 않았다(멱등 키 repo#번호).
  5. GitHub에서 이슈를 닫고 `--interval 30s`로 두었다 → 다음 주기에 큐 상태 done/no-follow-on이 반영됐다.
  6. `status`와 `logs`가 성공했다.
- 저장소 이름 경계에서 ID가 충돌하는 테스트를 고친 뒤 PASS했다(어느 파일을 고쳤는지는 dev EVIDENCE에서 확인).
- `.gocache/`는 임시 캐시다. 작업이 끝나면 외부 조정자가 정리한다.

## 2. PM 도구 단위 테스트 (PM 실행)
- `cmd/pm/EVIDENCE.md`: go1.27.4에서 14/14 PASS, 커버리지 85.6%. `-race`는 cgo가 없어서 실행하지 못했다.

## 3. orchestrator 단위 테스트 (dev, 완료)
- `EVIDENCE.md` 기준 최상위 테스트 51개 PASS, vet과 gofmt 통과, race는 gcc가 없어 실행하지 못함. PM도 다시 실행해 8개 패키지가 ok인 것을 확인했다.

## 4. reviewer 독립 검증 (완료)
- `docs/review.md`: e2e 13개 시나리오. 처음 12/13이었고, 결함(닫힌 row를 다시 배정하지 못함)을 고친 뒤 통과했다. cmd/pm 권고 2건도 반영됐다.

## 아직 아무도 하지 않은 것
- 실제 GitHub 저장소와 토큰으로 실행하기
- 실제 rig 큐에 row 만들기
- 주기 실행 켜기

모두 사용자가 결정할 항목이다(SPEC '사용자 결정 필요').

## 5. (과거 기록) 실행 파일 재빌드 필요 (PM, 11-24 10:13Z) — 7절에서 해결
- cmd/pm 소스를 고쳤다(priority 라벨은 추가한 뒤 제거, 다른 호스트로 가는 페이지 링크는 오류로 멈춤). go test 15/15.
- dev가 redispatch 결함을 고치면(qitem-20261124100814) orchestrator 소스도 바뀐다.
- 따라서 `bin/pm`과 `bin/orchestrator`는 **둘 다 최종 소스로 다시 빌드해야 한다**(외부 조정자 소유). reviewer는 지금 있는 bin/orchestrator가 현재 소스와 같은 빌드인지 확인하지 않았다.

## 6. 최종 판정 (reviewer, 10:10Z, qitem-20261124101040-67b42ed4)
- 통과: orchestrator 결함 1 해결(닫힌 3상태 redispatch 허용, 열린 6상태 거절), cmd/pm 권고 2건 반영.
- 남은 것: bin 재빌드(외부 조정자), 실제 daemon --id 재전송 실측·race는 미확인, 사용자 결정(저장소·토큰·실제 큐·주기 실행).

## 7. 최종 현황 (2026-11-25 06:10Z)
- **실행 파일:** 외부 조정자가 수정 후 소스로 다시 빌드했다(WSL linux/amd64, CGO_ENABLED=0, -trimpath). PM이 SHA-256을 다시 계산했고 보고와 같았다.

  | 파일 | SHA-256 |
  |---|---|
  | `bin/orchestrator` | 9da411c27eda0ff1d7de2e38806c7e4bfecb3d27276c8b2f31a38e9f9dd34d8a |
  | `bin/pm` | 9f2938b419b9aaf3a152fa8b9f89db44e46abbb9e35a303c5255c269253f29f4 |

  - PM이 `./bin/pm --help`, `./bin/orchestrator --help`, `status`(빈 상태)를 직접 실행했다. 모두 정상이다. 빈 `logs/` 폴더(15:04에 생김, 외부 조정자 실행으로 보임)는 PM이 지웠다. 다음 실행 때 자동으로 다시 생긴다.
- **외부 조정자 실측(보고):**
  - 현재 소스에서 최상위 테스트 66개(51+15)가 통과했고, 두 모듈 모두 go vet을 통과했다.
  - 전달할 실행 파일로 다음 흐름을 확인했다: 가짜 GitHub → PM create → READY → dry-run → 두 poller 동시 실행(배정 1건) → 편집 → 닫힘 → 다음 30초 폴에서 done 반영 → status·logs.
- 임시 `.gocache`는 정리됐다(PM 확인: 없음).
- **설정 예제:** 좌석은 실제 기본값이다(`dev-developer@lollolfc`, `product-reviewer@lollolfc`, 출처 `external-lollolfc-orchestrator`). 저장소(`OWNER/REPO`)와 GitHub 로그인(`gh-user-*`)만 자리표시자다. README도 같게 고쳤다.
- **아직 하지 않은 것(사용자 결정):** 실제 GitHub 연결, 토큰, 실제 큐 row, 주기 실행. race 검사는 확인하지 않았다(gcc 없음). 같은 `--id`를 다시 보냈을 때의 동작은 8절에서 실측했다.

## 8. 실제 daemon에서 같은 `--id` 재전송 실측 (외부 조정자 보고 + PM 확인, 2026-11-25)
- **보고(외부 조정자, 06:05Z):** 이미 있던 handoff row `qitem-20261125060422-8d3bfdb7e683be62`를 설치된 실제 daemon에 다시 보냈다. 같은 `--id`와 같은 payload를 썼다. create 응답과 이후 show는 모두 원래 ID와 원래 tsCreated `2026-11-25T06:04:22.225Z`를 돌려줬다. 시험용 새 row는 만들지 않았다.
- **PM 확인(읽기 전용):**
  - `rig queue show`의 tsCreated는 `2026-11-25T06:04:22.225Z` 그대로다.
  - `rig queue transitions` 기록은 두 줄뿐이다: 06:04:22.226Z pending, 06:05:06.663Z done(PM이 닫음). 재전송 때문에 생긴 상태 변화나 두 번째 생성 기록은 없다.
  - PM은 재전송을 직접 다시 해 보지는 않았다. 위 두 확인은 "재전송이 새 row를 만들거나 기존 row를 바꾸지 않았다"는 보고와 맞는다.
- **결론:** 같은 source·destination·payload로 다시 보내면 기존 row가 그대로 돌아온다. 이것이 `docs/rig-interface.md`의 소스 근거와 실제 daemon에서 맞는다. 다른 payload로 다시 보낼 때(409 qitem_id_reuse로 예상)는 실측하지 않았다.

## 9. bin/pm 다시 빌드 (PM, 2026-11-25 10:12Z)
- reviewer 권고에 따라 다시 빌드했다. 운영 bin/pm(19:02, sha 앞 16자 2155c66151fbd1d9)은 옛 라벨 비교를 써서 orchestrator와 판단이 엇갈렸다.
- 최신 cmd/pm 소스(테스트 21/21)로 다시 빌드했다: `CGO_ENABLED=0 go build -trimpath`, go1.27.4, 캐시는 프로젝트 밖. 새 sha256은 `6b3483c986b87f5c81536d75b74a5f69ca200ecf837f5e0e9ba3cb02dfbc5455`다.
- bin/pm은 상주하는 프로세스가 아니다(실행 중인 것 없음을 확인). 그래서 교체해도 운영에 영향이 없다. bin/orchestrator(PID 414955)는 건드리지 않았다.
