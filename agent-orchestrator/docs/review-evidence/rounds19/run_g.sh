#!/bin/bash
# G. F의 변형: READY가 남아 있는 경우(라벨 동기화가 없거나 skipped). GitHub 시계가 로컬보다 0/30초 앞섬 → 수동 redispatch 뒤 같은 인계로 자동 회차가 또 생기나
source "$(dirname "$0")/lib.sh"; setup g 18838; gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev'; start_gh
run; sleep 1.2
for spec in "1 0" "2 -30" "3 -3"; do set -- $spec; n=$1; LAG=$2
  echo "## #$n GitHub 시계가 로컬보다 ${LAG#-}초 앞섬, redispatch row는 claim 없이 done(READY 유지)"
  setrow $(cur $n) done; echo $LAG > "$E2E/lag"; PMH --issue $n --to reviewer --note "r $n"; echo 0 > "$E2E/lag"
  O redispatch $n 2>&1 | tail -1 | sed 's/^/    /'; run; q=$(cur $n); setrow $q done; c0=$(creates); run; run; echo "    redispatch row done 뒤 새 create=$(( $(creates)-c0 ))"; rows $n; labels $n; st $n
done
kill $GHPID
