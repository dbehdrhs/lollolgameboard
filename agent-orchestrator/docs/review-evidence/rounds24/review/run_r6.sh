#!/bin/bash
# [v4 입력 보정, 기대값 그대로] #6·#7을 직접 만드는 부분에 updated_at(라벨 부착 시각)을 넣었다. 실제 GitHub는 라벨이 바뀌면 updated_at을 올린다. 고정된 옛 updated_at은 v4의 "첫 배정 때 사건 실패 → updated_at까지만 기준선" 규칙에서 처음 라벨을 새 결정으로 보이게 만드는 가짜 입력이었다(쓰기 토큰 없음일 때만 드러남).
# [2026-11-26 규칙 개정(PM #24 댓글 09:52Z) 뒤 기대 변경] 기대값 변경 없음. #7(첫 배정 사건 실패 뒤 사람 변경)은 이번 수정(updated_at 기준 기준선)으로 1이 기대대로 나와야 한다.
# R6. 넓힌 표식 접두어와 사용자 답의 경계 + 첫 배정 때 사건 조회 실패
#   #1 사용자 답 '**1안으로 진행**'            기대 1(사용자 답)
#   #2 사용자 답 '**PM 의견대로 2안**'          (참고) '**pm' 접두어에 걸림
#   #3 사용자 답 '**[답]** 1안'                  (참고) '**[' 접두어에 걸림
#   #6 첫 배정 때 사건 2페이지 실패 → 배정은 됨(기대 1) → 다음 폴링 기준선 → 라벨 reviewer → 1
#   #7 첫 배정 때 사건 실패, 다음 폴링 전에 row가 끝나고 사람이 reviewer로 바꿈 → 기대 1
source "$(dirname "$0")/lib_r.sh"; setup r6 18956
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev'; start_gh
run; for n in 1 2 3; do claim_done $n; done
i=0; for b in '**1안으로 진행**' '**PM 의견대로 2안**' '**[답]** 1안'; do i=$((i+1)); setlab $i 'agent:dev;READY;needs-user'; say $i "$b" >/dev/null; setlab $i 'agent:dev;READY'; done
c0=$(creates); run; run; for n in 1 2 3; do st $n; done
python3 - <<'P'
import json,os;p=os.path.join(os.environ['W'],'rows.json');r=json.load(open(p))
for n in '123': print('    #%s rows %d'%(n,len([k for k in r if k.split('-gh-owner-repo-')[1].split('-')[1]==n])))
P
step "#6·#7 새 이슈(라벨 3개 → 사건 2페이지), 첫 배정 폴링에서 사건 2페이지 실패"
python3 - <<'P'
import json,os,time,datetime;p=os.path.join(os.environ['W'],'gh.json');s=json.load(open(p))
for n in ('6','7'):
    s['issues'][n]={'number':int(n),'title':'i'+n,'body':'b','state':'open','html_url':'https://github.com/OWNER/REPO/issues/'+n,'updated_at':'2026-11-25T00:00:00Z','assignees':[],'labels':['READY','agent:dev','P1']}
    for l in ['READY','agent:dev','P1']:
        s['next_eid']+=1; s['clock']=max(s['clock']+1,int(time.time())); s['events'].setdefault(n,[]).append({'id':s['next_eid'],'event':'labeled','label':{'name':l},'created_at':datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
    s['issues'][n]['updated_at']=datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')  # v4: GitHub처럼 라벨 부착 시각으로
json.dump(s,open(p,'w'))
P
fault events_page2_500; fault events_page2_500; c0=$(creates); run; check "#6·#7 첫 배정 create" 2 $(( $(creates)-c0 )); st 6
step "#7: 다음 폴링 전에 row 끝 + 사람이 reviewer + READY"
q=$(cur 7); setrow $q done; setlab 7 'agent:reviewer;READY;P1'
c0=$(creates); run; run; check "#7 새 create" 1 $(( $(creates)-c0 )); st 7
step "#6: 기준선 뒤 끝 → reviewer"
claim_done 6; setlab 6 'agent:reviewer;READY;P1'; c0=$(creates); run; run; check "#6 새 create" 1 $(( $(creates)-c0 )); rows 6
echo "## 결과: FAIL $FAILS"; kill $GHPID
