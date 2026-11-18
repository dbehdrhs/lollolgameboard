#!/usr/bin/env python3
"""lollolfc 작업(큐 row)별 시작·끝 시각, 내용, 토큰 사용량 로그를 만든다.

WSL에서 실행한다(rig CLI와 좌석 대화 기록이 WSL에 있다):
  python3 scripts/task_usage_log.py [--hours 48] [--out logs]

- 작업 = OpenRig 큐 row(lollolfc 좌석이 받은 것).
- 시작 = row가 in-progress로 바뀐 시각(여러 번이면 구간마다), 끝 = 다음 상태로 바뀐 시각.
  아직 진행 중이면 '진행 중'으로 표시한다.
- 토큰 = 담당 좌석 대화 기록(~/.claude/projects/*lollolfc*/*.jsonl)에서 그 구간에 보낸 요청의 usage 합.
  같은 좌석에 진행 중 구간이 겹치면 가장 늦게 시작한 작업에 넣는다(두 번 세지 않는다).
  어느 작업 구간에도 속하지 않는 요청은 '작업 구간 밖(조율·대기·질문 응답)'으로 따로 센다.
- 처리 토큰 = input + cache write + cache read. 사용량 한도를 가장 많이 먹는 것은 보통 cache read
  (요청마다 대화 전체를 다시 읽음)이다. '평균 문맥' = 요청당 처리 토큰.
출력: <out>/task-usage.md, <out>/task-usage.csv
"""
import argparse, collections, csv, datetime as dt, glob, json, os, re, subprocess, sys

SEATS = ["pm-lead@lollolfc", "dev-developer@lollolfc", "product-reviewer@lollolfc"]
SHORT = {"pm-lead@lollolfc": "PM", "dev-developer@lollolfc": "dev", "product-reviewer@lollolfc": "reviewer"}
KST = dt.timezone(dt.timedelta(hours=9))


def rig(*args):
    r = subprocess.run(["rig", *args], capture_output=True, text=True)
    return r.stdout


def parse_ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def kst(t):
    return t.astimezone(KST).strftime("%m-%d %H:%M") if t else "진행 중"


def seat_of_transcript(path):
    """대화 기록에 배달된 'To: <seat>' 봉투가 가장 많은 좌석을 주인으로 본다."""
    c = collections.Counter()
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            for m in re.finditer(r"To: ((?:pm-lead|dev-developer|product-reviewer)@lollolfc)", line):
                c[m.group(1)] += 1
    return c.most_common(1)[0][0] if c else None


def load_requests(since):
    """좌석별 요청 목록 [(ts, input, cache_write, cache_read, output)]."""
    reqs = collections.defaultdict(list)
    for path in glob.glob(os.path.expanduser("~/.claude/projects/*lollolfc*/*.jsonl")):
        if dt.datetime.fromtimestamp(os.path.getmtime(path), dt.timezone.utc) < since:
            continue
        seat = seat_of_transcript(path)
        if seat not in SEATS:
            continue
        seen = set()
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if '"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                m = d.get("message") or {}
                u = m.get("usage")
                if not u or m.get("id") in seen or not d.get("timestamp"):
                    continue
                seen.add(m.get("id"))
                t = parse_ts(d["timestamp"])
                if t < since:
                    continue
                reqs[seat].append((t, u.get("input_tokens", 0), u.get("cache_creation_input_tokens", 0),
                                   u.get("cache_read_input_tokens", 0), u.get("output_tokens", 0)))
    for v in reqs.values():
        v.sort()
    return reqs


def load_tasks(since, now):
    out = rig("queue", "list", "-a", "-A", "--json", "--limit", "2000")
    try:
        d = json.loads(out)
    except ValueError:
        sys.exit("rig queue list 실패: " + out[:300])
    items = d if isinstance(d, list) else d.get("items", d.get("qitems", []))
    tasks = []
    for q in items:
        seat = q.get("destinationSession")
        if seat not in SEATS or parse_ts(q.get("tsUpdated") or q["tsCreated"]) < since:
            continue
        tr = json.loads(rig("queue", "transitions", q["qitemId"], "--json") or "[]")
        tr.sort(key=lambda x: x["ts"])
        spans = []
        for i, x in enumerate(tr):
            if x["state"] == "in-progress" and (i == 0 or tr[i - 1]["state"] != "in-progress"):
                end = next((parse_ts(y["ts"]) for y in tr[i + 1:] if y["state"] != "in-progress"), None)
                spans.append([parse_ts(x["ts"]), end])
        tasks.append({"id": q["qitemId"], "seat": seat, "state": q["state"], "summary": (q.get("summary") or "").strip(),
                      "created": parse_ts(q["tsCreated"]), "spans": spans,
                      "closure": q.get("closureReason") or ""})
    return tasks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=48)
    ap.add_argument("--out", default="logs")
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(hours=a.hours)
    reqs = load_requests(since)
    tasks = load_tasks(since, now)

    # 요청 → 작업 배정 (같은 좌석의 진행 구간 중 가장 늦게 시작한 것)
    agg = collections.defaultdict(lambda: [0, 0, 0, 0, 0, 0])  # n, in, cw, cr, out, max_ctx
    for seat, rs in reqs.items():
        spans = [(s, e or now, t["id"]) for t in tasks if t["seat"] == seat for s, e in t["spans"]]
        for (ts, i, cw, cr, o) in rs:
            hit = [sp for sp in spans if sp[0] <= ts < sp[1]]
            key = max(hit)[2] if hit else "OUTSIDE:" + seat
            g = agg[key]
            g[0] += 1; g[1] += i; g[2] += cw; g[3] += cr; g[4] += o; g[5] = max(g[5], i + cw + cr)

    rows = []
    for t in sorted(tasks, key=lambda t: (t["spans"][0][0] if t["spans"] else t["created"])):
        g = agg.get(t["id"], [0] * 6)
        start = t["spans"][0][0] if t["spans"] else None
        end = t["spans"][-1][1] if t["spans"] else None
        rows.append({"작업ID": t["id"], "담당": SHORT[t["seat"]], "상태": t["state"],
                     "시작(KST)": kst(start) if start else "-", "끝(KST)": (kst(end) if start else "-"),
                     "소요(분)": round(((end or now) - start).total_seconds() / 60) if start else "",
                     "요청수": g[0], "처리토큰": g[1] + g[2] + g[3], "cache_read": g[3], "cache_write": g[2],
                     "출력토큰": g[4], "평균문맥": (g[1] + g[2] + g[3]) // g[0] if g[0] else 0, "최대문맥": g[5],
                     "내용": t["summary"][:160]})
    for seat in SEATS:
        g = agg.get("OUTSIDE:" + seat)
        if g:
            rows.append({"작업ID": "(작업 구간 밖)", "담당": SHORT[seat], "상태": "-", "시작(KST)": "-", "끝(KST)": "-",
                         "소요(분)": "", "요청수": g[0], "처리토큰": g[1] + g[2] + g[3], "cache_read": g[3],
                         "cache_write": g[2], "출력토큰": g[4], "평균문맥": (g[1] + g[2] + g[3]) // g[0],
                         "최대문맥": g[5], "내용": "조율·대기·질문 응답 등 in-progress 구간 밖 요청"})

    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "task-usage.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["작업ID"])
        w.writeheader(); w.writerows(rows)
    total = sum(r["처리토큰"] for r in rows) or 1
    M = lambda n: f"{n / 1e6:.1f}M"
    with open(os.path.join(a.out, "task-usage.md"), "w", encoding="utf-8") as f:
        f.write(f"# lollolfc 작업별 토큰 사용 로그\n\n생성 {kst(now)} KST · 범위 최근 {a.hours:g}시간\n\n")
        f.write("처리 토큰 = input + cache write + cache read. 요청마다 대화 전체를 다시 읽으므로 '평균 문맥'이 크면 요청 한 번이 비싸다.\n\n")
        f.write("| 시작 | 끝 | 분 | 담당 | 상태 | 요청 | 처리 토큰 | 비중 | 평균 문맥 | 최대 문맥 | 출력 | 내용 | 작업ID |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['시작(KST)']} | {r['끝(KST)']} | {r['소요(분)']} | {r['담당']} | {r['상태']} | {r['요청수']} | {M(r['처리토큰'])} | "
                    f"{r['처리토큰'] / total:.0%} | {r['평균문맥'] // 1000}k | {r['최대문맥'] // 1000}k | {r['출력토큰'] // 1000}k | "
                    f"{r['내용'].replace('|', '/')} | {r['작업ID'][-8:]} |\n")
        f.write("\n## 좌석별 합계\n\n| 담당 | 요청 | 처리 토큰 | 비중 |\n|---|---|---|---|\n")
        for seat in SEATS:
            n = sum(r["요청수"] for r in rows if r["담당"] == SHORT[seat])
            t = sum(r["처리토큰"] for r in rows if r["담당"] == SHORT[seat])
            f.write(f"| {SHORT[seat]} | {n} | {M(t)} | {t / total:.0%} |\n")
    print(f"wrote {a.out}/task-usage.md, task-usage.csv ({len(rows)} rows)")


if __name__ == "__main__":
    main()
