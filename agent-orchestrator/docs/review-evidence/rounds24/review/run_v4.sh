#!/bin/bash
# V4 (d) canceled/failed row 동작 변화. 운영처럼 쓰기 토큰 없음.
#   #1 좌석이 작업 중 표식 없는 댓글 → 운영자가 큐에서 row를 취소(멈추려는 뜻, GitHub는 안 건드림) → 기대(멈춤): 0
#   #2 같은 상황, 댓글 없음 → 0
#   #3 row가 failed, 작업 중 표식 없는 댓글 → (참고)
#   #4 row 취소 뒤 사람이 READY를 떼면 → 0
source "$(dirname "$0")/lib_r.sh"; setup v4 18965; no_write
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
run
for n in 1 2 3 4; do q=$(cur $n); setrow $q in-progress; done; run
say 1 '중간 보고: 테스트 중' >/dev/null; say 3 '중간 보고' >/dev/null; say 4 '중간 보고' >/dev/null
setrow $(cur 1) canceled; setrow $(cur 2) canceled; setrow $(cur 3) failed; setrow $(cur 4) canceled; setlab 4 'agent:dev'
c0=$(creates); run; run; rows 1; rows 2; rows 3; rows 4
check "#1 취소 뒤 자동 create" 0 $(( $(nrows 1)-1 )); check "#2 취소(변화 없음)" 0 $(( $(nrows 2)-1 )); echo "    #3 failed 뒤 create $(( $(nrows 3)-1 )) (참고)"; check "#4 취소+READY 뗌" 0 $(( $(nrows 4)-1 ))
st 1; st 3
echo "## 결과: FAIL $FAILS"; kill $GHPID
