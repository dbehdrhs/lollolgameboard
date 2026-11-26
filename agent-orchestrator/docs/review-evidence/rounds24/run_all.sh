#!/bin/bash
# a~f, 리뷰어 r1~r6, v1~v5를 쓰기 토큰 있음/없음 두 방식으로 모두 돌리고 요약한다.
# 사용: WROOT=<작업 폴더> OUT=<출력 폴더> [ORCH_BIN=…] [PM_BIN=…] [OLD_BIN=…] bash run_all.sh
H=$(cd "$(dirname "$0")" && pwd); AO=$(cd "$H/../../.." && pwd); OUT=${OUT:?}; mkdir -p "$OUT"
export OLD_BIN=${OLD_BIN:-$AO/bin/orchestrator.prev-e9b74540}
for mode in write nowrite; do
  if [ $mode = nowrite ]; then export NO_WRITE=1; else unset NO_WRITE; fi
  for s in "$H"/run_[a-f].sh "$H"/review/run_r[1-6].sh "$H"/review/run_v[1-5].sh; do
    n=$(basename "$s" .sh); bash "$s" > "$OUT/$n-$mode.txt" 2>&1
    printf '%-8s %-7s OK %2d FAIL %d\n' "$n" "$mode" "$(grep -c '\[OK\]' "$OUT/$n-$mode.txt")" "$(grep -c '\[FAIL\]' "$OUT/$n-$mode.txt")"
  done
done
