#!/bin/bash
# C. 응답 유실·재시작·수동 redispatch 경합·라벨 가드·쓰기 토큰 없음·라벨 제거 실패·시계 차이
source "$(dirname "$0")/lib.sh"; setup c 18834
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev' '6|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
run; sleep 1.2
step "#1 회차 create 응답 유실(lost) → 다음 폴링에서 같은 ID로 복구"; setrow $(cur 1) done; PMH --issue 1 --to reviewer --note a; echo lost > "$E2E/mode"; run; echo normal > "$E2E/mode"; st 1; run; run; rows 1; st 1
step "#1 rig 다운(down) 중 회차 → 실패 후 재시도로 같은 ID 1개"; setrow $(cur 1) done; sleep 1.2; PMH --issue 1 --to dev --note b; echo down > "$E2E/mode"; run; st 1; echo normal > "$E2E/mode"; for i in 1 2 3; do run; done; rows 1
step "#2 수동 redispatch가 먼저(인계 댓글 있고 row done) → 자동 회차 없음"; setrow $(cur 2) done; PMH --issue 2 --to reviewer --note c; O redispatch 2 2>&1 | tail -1 | sed 's/^/    /'; c0=$(creates); run; run; echo "    새 create=$(( $(creates)-c0 ))"; rows 2; st 2
step "#3 자동 회차가 먼저 → 그 뒤 redispatch는 거절(열린 row)"; setrow $(cur 3) done; PMH --issue 3 --to reviewer --note d; run; O redispatch 3 >"$E2E/o" 2>&1; echo "    redispatch exit=$? $(cut -c1-110 "$E2E/o")"; rows 3
step "#4 pm start로 이미 progress → orchestrator 라벨 건너뜀(skipped)"; (cd "$E2E" && GITHUB_PM_TOKEN=$PT ./pm start --repo OWNER/REPO --api http://127.0.0.1:$P --issue 4 --apply >/dev/null 2>&1); setrow $(cur 4) in-progress; run; labels 4; O status --issue 4 --json | python3 -c "import json,sys;print('    label_sync',json.load(sys.stdin)[0]['rounds'][-1].get('label_sync'))"
step "#5 READY 제거(DELETE) 실패 → 다음 폴링에서 재시도"; echo remove_label_500 > "$E2E/fault"; setrow $(cur 5) in-progress; run; labels 5; run; labels 5
step "#6 늦은 상태: 인계로 역할이 바뀐 뒤 이전 row가 in-progress로 보임 → 새 READY를 덮지 않음"; PMH --issue 6 --to reviewer --note e; setrow $(cur 6) in-progress; run; labels 6; O status --issue 6 --json | python3 -c "import json,sys;print('    label_sync',json.load(sys.stdin)[0]['rounds'][-1].get('label_sync'))"
step "재시작: state 파일 그대로 새 프로세스 run 3회 → create 0"; c0=$(creates); run; run; run; echo "    새 create=$(( $(creates)-c0 ))"
step "쓰기 토큰 없음 → 라벨 동기화만 꺼지고 배정은 됨"; setrow $(cur 3) in-progress; (cd "$E2E" && env -u OPENRIG_SESSION_NAME ORCH_GITHUB_TOKEN=$RT ./orchestrator -config config.json run --once >/dev/null 2>&1; ORCH_GITHUB_TOKEN=$RT ./orchestrator -config config.json status 2>&1 | head -1 | cut -c1-120 | sed 's/^/    /'); labels 3
echo "## 토큰 노출: 출력·로그·state에 토큰 문자열"; grep -rl -e "$RT" -e "$WT" -e "$PT" "$E2E" --include=*.out --include=*.jsonl --include=*.json -- 2>/dev/null | grep -v gh.json | sed 's/^/    /'; echo "    (없으면 빈 줄)"
kill $GHPID
