# 리뷰어 시나리오 공통: rounds24/lib.sh를 그대로 쓰고, 가짜 GitHub만 사건 순서 뒤집기 옵션이 있는 사본으로 바꾼다.
#   ORCH_BIN  검증할 orchestrator(리뷰어가 소스에서 다시 빌드한 것). 바이너리는 이 폴더에 두지 않는다.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../lib.sh"
RH=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
start_gh(){ python3 "$RH/fake_gh24_rev.py" $P & GHPID=$!; sleep 0.5; }
step(){ echo "## $*"; }
# 운영처럼 쓰기 토큰 없이(READY→progress 동기화 꺼짐)
no_write(){ python3 - <<'P'
import json,os;p=os.path.join(os.environ['W'],'config.json');c=json.load(open(p));c.pop('write_token_env',None);json.dump(c,open(p,'w'))
P
}
stale(){ python3 - "$1" "$2" <<'P'
import json,os,sys;p=os.path.join(os.environ['W'],'stale.json');d=json.load(open(p)) if os.path.exists(p) else {}
if sys.argv[2]=='-': d.pop(sys.argv[1],None)
else: d[sys.argv[1]]=[l for l in sys.argv[2].split(';') if l]
json.dump(d,open(p,'w'))
P
}
gap(){ _gh gap "$1"; }
getov(){ python3 - "$1" "$2" <<'P'
import json,os,sys;p=os.path.join(os.environ['W'],'get_override.json');d=json.load(open(p)) if os.path.exists(p) else {}
if sys.argv[2]=='-': d.pop(sys.argv[1],None)
else: d[sys.argv[1]]=sys.argv[2]
json.dump(d,open(p,'w'))
P
}
curlabs(){ python3 -c "import json,os;print(';'.join(json.load(open(os.path.join(os.environ['W'],'gh.json')))['issues']['$1']['labels']))"; }
addlab(){ setlab $1 "$(curlabs $1);$2"; }
rmlab(){ setlab $1 "$(curlabs $1 | tr ';' '\n' | grep -vix "$2" | paste -sd';')"; }
