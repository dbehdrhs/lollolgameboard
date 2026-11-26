#!/bin/bash
# V1 (a) 좌석 자기 행동에 의한 반복 배정. 운영처럼 쓰기 토큰 없음(READY→progress 동기화 꺼짐), 좌석이 pm start를 잊음.
#   각 이슈마다 3주기: 좌석 착수(in-progress) → (행동) → row done → 폴링 2회.  기대(사용자 의도) 반복 0.
#   #1 표식 없는 완료 댓글  #2 표식 있는 댓글(**[dev])  #3 아무것도 안 함  #4 pm start처럼 READY→progress 후 표식 없는 댓글
#   #5 비역할 라벨(P1)을 붙였다 뗌  #6 쓰기 토큰 켬(별도 설정) + 표식 없는 댓글 + row가 폴링 사이에 pending→done(착수 미관측)
#   #7 쓰기 토큰 켬 + 착수가 폴링에 관측됨 + 표식 없는 댓글
source "$(dirname "$0")/lib_r.sh"; setup v1 18961; no_write
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev'; start_gh
run
act(){ case $1 in
  1) say 1 '작업 완료. 커밋 abc123, 테스트 통과' >/dev/null;;
  2) say 2 '**[dev]** 작업 완료' >/dev/null;;
  3) :;;
  4) setlab 4 'agent:dev;progress'; say 4 '작업 완료(표식 없음)' >/dev/null;;
  5) setlab 5 'agent:dev;READY;P1'; setlab 5 'agent:dev;READY';;
esac; }
for n in 1 2 3 4 5; do c0=$(creates)
  for k in 1 2 3; do q=$(cur $n); setrow $q in-progress; run; act $n; setrow $q done; run; run; done
  echo "    #$n 3주기 반복 create $(( $(creates)-c0 ))"; rows $n; done
check "#1 표식 없는 댓글 반복" 0 $(nrows 1 | awk '{print $1-1}')
check "#2 표식 댓글 반복" 0 $(( $(nrows 2)-1 ))
check "#3 무행동 반복" 0 $(( $(nrows 3)-1 ))
check "#4 progress로 바꾼 뒤 반복" 0 $(( $(nrows 4)-1 ))
check "#5 비역할 라벨 변경 반복" 0 $(( $(nrows 5)-1 ))
kill $GHPID
echo "## #6 쓰기 토큰 켬, row가 폴링 사이에 끝남(착수 미관측) + 표식 없는 댓글"
setup v1b 18962; gh_init '6|READY;agent:dev'; start_gh; run; c0=$(creates)
for k in 1 2 3; do q=$(cur 6); setrow $q done; say 6 '완료 보고(표식 없음)' >/dev/null; run; run; done
echo "    #6 3주기 반복 create $(( $(creates)-c0 ))"; rows 6
check "#6 쓰기 토큰 있어도 반복" 0 $(( $(nrows 6)-1 ))
kill $GHPID
echo "## #7 쓰기 토큰 켬, 착수가 폴링에 관측됨(READY→progress) + 표식 없는 댓글"
setup v1c 18966; gh_init '7|READY;agent:dev'; start_gh; run; c0=$(creates)
for k in 1 2 3; do q=$(cur 7); setrow $q in-progress; run; say 7 '완료 보고(표식 없음)' >/dev/null; setrow $q done; run; run; done
echo "    #7 3주기 반복 create $(( $(creates)-c0 ))"; rows 7; labels 7
check "#7 쓰기 토큰 + 착수 관측 반복" 0 $(( $(nrows 7)-1 ))
echo "## 결과: FAIL $FAILS"; kill $GHPID
