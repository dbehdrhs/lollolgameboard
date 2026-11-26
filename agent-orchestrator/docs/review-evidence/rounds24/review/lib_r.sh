# 리뷰어 시나리오 공통: rounds24/lib.sh를 그대로 쓰고, 가짜 GitHub만 사건 순서 뒤집기 옵션이 있는 사본으로 바꾼다.
#   ORCH_BIN  검증할 orchestrator(리뷰어가 소스에서 다시 빌드한 것). 바이너리는 이 폴더에 두지 않는다.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../lib.sh"
RH=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
start_gh(){ python3 "$RH/fake_gh24_rev.py" $P & GHPID=$!; sleep 0.5; }
step(){ echo "## $*"; }
