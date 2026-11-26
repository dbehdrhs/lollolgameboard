#!/bin/bash
# H2. 교체 순간 미소비 인계: 9f2eeaf0으로 배정 → row done → 인계 → (옛 바이너리 폴링 없이) e9b74540 교체 → 1개. 시계 차이(GitHub 30초 늦음/앞섬)도 함께
source "$(dirname "$0")/lib.sh"; ORCH_BIN=orchestrator setup h2 18840; gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev'; start_gh
run; sleep 1.2
for spec in "1 0" "2 30" "3 -30"; do set -- $spec; setrow $(cur $1) done; echo $2 > "$E2E/lag"; PMH --issue $1 --to reviewer --note "h2 $1"; done; echo 0 > "$E2E/lag"
cp "$H/../../../bin/orchestrator.new" "$E2E/orchestrator"; echo "교체 → $(md5sum "$E2E/orchestrator"|cut -c1-8)"
c0=$(creates); run; run; run; echo "    교체 뒤 run 3회 새 create=$(( $(creates)-c0 )) (기대 3)"; for n in 1 2 3; do rows $n; done
kill $GHPID
