#!/bin/bash
# #19 회귀 재실행: rounds19 스크립트를 scratch 사본 트리(TREE)에서 리뷰어 빌드로 돌린다(운영 bin·이 폴더의 w-* 는 건드리지 않음).
# fake_gh19.py에는 /events가 없어서(#19 당시) 사본에만 '빈 사건 목록' 한 줄을 넣는다:
#     if p[5]=='events': return self.send(200,[])
# 사건이 없으면 #24 신호는 생기지 않으므로 #19 동작만 비교된다. 비교 기준은 rounds19/r2/out-*.txt(#19 수정본).
# 사용: TREE=<빈 폴더> ORCH=<빌드한 orchestrator> bash rerun19.sh
set -e; AO=$(cd "$(dirname "$0")/../../../.." && pwd); T=${TREE:?}; rm -rf "$T"; mkdir -p "$T/bin" "$T/docs/review-evidence/rounds19" "$T/docs/review-evidence/handoff/w-orch/state"
cp "${ORCH:?}" "$T/bin/orchestrator"; cp "$AO/bin/pm" "$T/bin/pm"; cp -r "$AO/docs/review-evidence/e2e" "$T/docs/review-evidence/"
cp "$AO"/docs/review-evidence/rounds19/*.sh "$AO"/docs/review-evidence/rounds19/*.py "$T/docs/review-evidence/rounds19/"
cp "$AO/docs/review-evidence/handoff/w-orch/state/state.json" "$T/docs/review-evidence/handoff/w-orch/state/"; cp "$AO"/docs/review-evidence/handoff/w-orch/{rows.json,gh.json} "$T/docs/review-evidence/handoff/w-orch/"
python3 - "$T/docs/review-evidence/rounds19/fake_gh19.py" <<'P'
import sys;p=sys.argv[1];s=open(p).read();a="        self.send(404,{'message':'nf'})\n    def do_POST"
s=s.replace(a,"        if p[5]=='events': return self.send(200,[])\n"+a,1);open(p,'w').write(s)
P
cd "$T/docs/review-evidence/rounds19"; for x in a b c d e f g; do bash run_$x.sh > "$T/out-$x.txt" 2>&1; diff <(sed -E 's/[0-9a-f]{8,}//g; s/[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+Z-]+//g' "$AO/docs/review-evidence/rounds19/r2/out-$x.txt" | grep -v md5sum) <(sed -E 's/[0-9a-f]{8,}//g; s/[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+Z-]+//g' "$T/out-$x.txt") > "$T/diff-$x.txt" || true; echo "$x diff lines: $(grep -c '^[<>]' "$T/diff-$x.txt")"; done
