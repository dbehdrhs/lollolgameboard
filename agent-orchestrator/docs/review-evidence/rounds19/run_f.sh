#!/bin/bash
# F. 시계 반대 방향: 로컬 시계가 GitHub보다 늦음(GitHub created_at이 로컬보다 앞섬). 인계 댓글 → 운영자 수동 redispatch → 그 row 끝남 → 같은 인계로 자동 회차가 또 생기나
source "$(dirname "$0")/lib.sh"; setup f 18837; gh_init '1|READY;agent:dev' '2|READY;agent:dev'; start_gh
run; sleep 1.2
for n in 1 2; do LAG=$([ $n = 1 ] && echo 0 || echo -30)
  echo "## #$n GitHub 시계가 로컬보다 ${LAG#-}초 $([ $n = 1 ] && echo '같음(기준)' || echo '앞섬')"
  setrow $(cur $n) done; echo $LAG > "$E2E/lag"; PMH --issue $n --to reviewer --note "r $n"; echo 0 > "$E2E/lag"
  O redispatch $n 2>&1 | tail -1 | sed 's/^/    /'; run; q=$(cur $n); echo "    redispatch row: ${q##*-}"; setrow $q in-progress; run; setrow $q done; c0=$(creates); run; run; echo "    redispatch row done 뒤 새 create=$(( $(creates)-c0 ))"; rows $n; st $n
done
kill $GHPID
