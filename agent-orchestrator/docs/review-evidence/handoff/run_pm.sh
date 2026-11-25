#!/bin/bash
# pm handoff e2e: 운영 bin/pm 복사본 → 가짜 GitHub(127.0.0.1). 실제 GitHub 없음.
H=$(cd "$(dirname "$0")" && pwd); export E2E=$H/w-pm; rm -rf "$E2E"; mkdir -p "$E2E"
cp "$H/../../../bin/pm" "$E2E/pm"; echo "pm sha256 $(sha256sum "$E2E/pm" | cut -c1-16)"
export EXPECT_TOKEN=ghp_FAKEreviewTOKEN_9f3k2xQ FOREIGN_PORT=18812; P=18811
python3 - <<'P'
import json,os
iss={}
for n in range(1,14):
    iss[str(n)]={'number':n,'title':f'i{n}','body':'b','state':'open','html_url':'u','updated_at':'2026-11-25T00:00:00Z','assignees':[],
      'labels':[{'name':'READY'},{'name':'agent:dev'},{'name':'P1'}]}
c={'7':[{'id':i,'body':f'filler {i}'} for i in range(150)],'8':[{'id':i,'body':f'filler {i}'} for i in range(150)],
   '12':[{'id':i,'body':f'filler {i}'} for i in range(2001)]}
json.dump({'issues':iss,'comments':c},open(os.path.join(os.environ['E2E'],'gh.json'),'w'))
P
python3 "$H/fake_gh_h.py" $P & G=$!; python3 "$H/foreign.py" $FOREIGN_PORT & F=$!; sleep 0.5
PM(){ (cd "$E2E" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME GITHUB_PM_TOKEN=$EXPECT_TOKEN ./pm handoff --repo OWNER/REPO --api http://127.0.0.1:$P "$@") >"$E2E/o" 2>&1; echo $? >"$E2E/rc"; cat "$E2E/o" >> "$E2E/all-output.txt"; }
st(){ python3 - "$1" <<'P'
import json,os,sys
s=json.load(open(os.path.join(os.environ['E2E'],'gh.json'))); n=sys.argv[1]
cs=[c for c in s['comments'].get(n,[]) if not c['body'].startswith('filler')]
print(f"    labels={[l['name'] for l in s['issues'][n]['labels']]} handoff_comments={len(cs)}")
P
}
w0(){ W0=$(grep -cE '"m": "(POST|DELETE)"' "$E2E/req.log" 2>/dev/null || echo 0); }
w1(){ echo "    exit=$(cat "$E2E/rc") writes=$(( $(grep -cE '"m": "(POST|DELETE)"' "$E2E/req.log")-W0 )) | $(tr '\n' ' ' < "$E2E/o" | cut -c1-230)"; }
fault(){ echo "$1" > "$E2E/fault"; }
N="구현 끝. 남은 일: 독립 검증(e2e)"
c(){ echo "## $*"; }

c "1 정상 인계 dev→reviewer"; w0; PM --issue 1 --to reviewer --note "$N" --apply; w1; st 1
c "1 같은 명령 재실행"; w0; PM --issue 1 --to reviewer --note "$N" --apply; w1; st 1
c "1 앞뒤 공백만 다른 내용"; w0; PM --issue 1 --to reviewer --note "  $N
" --apply; w1; st 1
c "2 댓글 응답 유실(저장 후 502)"; fault comment_lost; w0; PM --issue 2 --to reviewer --note "$N" --apply; w1; st 2
c "2 재실행"; w0; PM --issue 2 --to reviewer --note "$N" --apply; w1; st 2
c "3 댓글 응답 없이 연결 끊김"; fault comment_drop; w0; PM --issue 3 --to reviewer --note "$N" --apply; w1; st 3
c "3 재실행"; w0; PM --issue 3 --to reviewer --note "$N" --apply; w1; st 3
c "4 라벨 추가 실패"; fault add_label_500; w0; PM --issue 4 --to reviewer --note "$N" --apply; w1; st 4
c "4 재실행"; w0; PM --issue 4 --to reviewer --note "$N" --apply; w1; st 4
c "5 옛 라벨 제거 실패(역할 2개 중간 상태)"; fault del_label_500; w0; PM --issue 5 --to reviewer --note "$N" --apply; w1; st 5
cp "$E2E/gh.json" "$E2E/gh-mid5.json"
c "5 재실행"; w0; PM --issue 5 --to reviewer --note "$N" --apply; w1; st 5
c "6 다른 내용으로 두 번"; w0; PM --issue 6 --to reviewer --note "$N" --apply; PM --issue 6 --to reviewer --note "검증 범위 추가: 복구" --apply; w1; st 6
c "6 같은 내용, 다른 대상(pm)"; w0; PM --issue 6 --to pm --note "$N" --apply; w1; st 6
c "7 댓글 150개(2쪽) 뒤에 인계"; w0; PM --issue 7 --to reviewer --note "$N" --apply; w1; st 7
c "7 재실행(표식이 2쪽에 있음)"; w0; PM --issue 7 --to reviewer --note "$N" --apply; w1; st 7
grep '/issues/7/comments' "$E2E/req.log" | tail -2 | sed 's/^/    /'
c "8 다음 쪽 링크가 다른 호스트"; fault foreign_link; w0; PM --issue 8 --to reviewer --note "$N" --apply; w1; st 8
c "9 이슈 조회가 localhost(다른 호스트)로 307"; fault redirect_issue; w0; PM --issue 9 --to reviewer --note "$N" --apply; w1; st 9
c "10 DRY-RUN(--apply 없음, 토큰 있음)"; w0; PM --issue 10 --to reviewer --note "$N"; w1; st 10
c "10 DRY-RUN(토큰 없음)"; w0; (cd "$E2E" && env -u GITHUB_PM_TOKEN ./pm handoff --repo OWNER/REPO --api http://127.0.0.1:$P --issue 10 --to reviewer --note "$N") > "$E2E/o" 2>&1; echo $? > "$E2E/rc"; w1; st 10
c "11 댓글 목록 500"; fault list_comments_500; w0; PM --issue 11 --to reviewer --note "$N" --apply; w1; st 11
c "12 댓글 2001개(20쪽 초과)"; w0; PM --issue 12 --to reviewer --note "$N" --apply; w1; st 12
c "13 인자 오류: --to Reviewer / --to qa / note 없음 / 8001자 / --apply인데 토큰 없음"
for a in "--to Reviewer --note x" "--to qa --note x" "--to dev" "--to dev --note $(python3 -c 'print("가"*2700)')"; do w0; PM --issue 13 $a --apply; echo "    [$(echo "$a"|cut -c1-22)] exit=$(cat "$E2E/rc") writes=$(( $(grep -cE '"m": "(POST|DELETE)"' "$E2E/req.log")-W0 ))"; done
w0; (cd "$E2E" && env -u GITHUB_PM_TOKEN ./pm handoff --repo OWNER/REPO --api http://127.0.0.1:$P --issue 13 --to dev --note x --apply) > "$E2E/o" 2>&1; echo $? > "$E2E/rc"; echo "    [토큰 없이 --apply] exit=$(cat "$E2E/rc") writes=$(( $(grep -cE '"m": "(POST|DELETE)"' "$E2E/req.log")-W0 )) | $(cat "$E2E/o")"
echo "## 토큰 노출"
echo "    출력에 토큰 문자열: $(grep -c "$EXPECT_TOKEN" "$E2E/all-output.txt") 회 (출력 $(wc -l < "$E2E/all-output.txt")줄)"
echo "    가짜 GitHub가 받은 Authorization: $(python3 -c "import json,collections;print(dict(collections.Counter(json.loads(l)['auth'] for l in open('$E2E/req.log'))))")"
echo "    다른 호스트가 받은 요청: $(cat "$E2E/foreign.log" 2>/dev/null | tr '\n' ' ' || true)"
echo "## 1번 인계 댓글 본문"; python3 -c "import json;print(json.load(open('$E2E/gh.json'))['comments']['1'][0]['body'])" | sed 's/^/    /'
kill $G $F
