package core

// #35: a tracked issue that is closed on GitHub is noticed once per closure.
//
//   - Tracked = an entry that has had a row (QitemID set). Issues listed open
//     and READY in this poll are not checked (they are open).
//   - One `state=closed&sort=updated&since=…` listing per repo per poll finds
//     closures; only a matching closure costs one more GET (closed_by).
//   - Once per closure: the closure is identified by GitHub's closed_at. A
//     reopen followed by a new close has a new closed_at and is a new closure.
//     The PM row id is derived from (issue, closed_at), so a lost create
//     response or a crash between create and save never makes a second row.
//   - The PM gets exactly one queue row; the seat holding an open row of the
//     issue gets one `rig send` line. Rows are never canceled here; the seat
//     finishes its own row.
//   - Closures before the entry's ClosureWatchSince (the first poll of a #35
//     build) are recorded as a baseline and not announced (deploy safety).
//   - Nothing else changes: closed issues are never listed by ListReady, so
//     no round is created (v4.1 rules untouched). GitHub is only read.

import (
	"context"
	"fmt"
	"strings"
	"time"

	"lollolfc.local/agent-orchestrator/internal/config"
	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/logx"
	"lollolfc.local/agent-orchestrator/internal/rigq"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// PMRoleLabel is the role label whose seat receives closure notices.
const PMRoleLabel = "agent:pm"

// ClosedQitemID is the id of the closure notice row for one closure.
func ClosedQitemID(owner, repo string, number int, closedAt time.Time) string {
	return qitemID(owner, repo, number, fmt.Sprintf("-closed%d", closedAt.Unix()))
}

// closures notices closed tracked issues. visible = keys listed open+READY in
// this poll. A listing failure is logged and retried on the next poll.
func (o *Orchestrator) closures(ctx context.Context, st *store.State, visible map[string]Decision, save func() error) int {
	if o.Closed == nil {
		return 0
	}
	since := map[string]time.Time{} // repo -> earliest time a closure could matter
	now := o.now()
	for _, e := range st.Issues {
		if e.QitemID == "" {
			continue
		}
		if e.ClosureWatchSince.IsZero() {
			// First poll of a #35 build for this entry: closures before now are
			// a baseline (recorded, not announced). reviewer: 17 old closures
			// would otherwise become 17 PM rows on the first poll after deploy.
			e.ClosureWatchSince = now
		}
		if _, open := visible[e.Key]; open {
			if !e.ClosedAt.IsZero() { // seen open again: the closure is over (reopened)
				o.Log.Log(logx.Info, "issue_reopened", e.Key, "listed open and READY again; previous closure "+e.ClosedAt.Format(time.RFC3339), nil)
				e.ClosedAt, e.ClosedReason, e.ClosedBy = time.Time{}, "", ""
			}
			continue
		}
		repo := e.Owner + "/" + e.Repo
		t := e.FirstSeen
		if !e.NotifiedClosedAt.IsZero() && e.NotifiedClosedAt.After(t) {
			t = e.NotifiedClosedAt // older closures were handled already
		}
		if cur, ok := since[repo]; !ok || t.Before(cur) {
			since[repo] = t
		}
	}
	notified := 0
	for _, r := range o.Cfg.Repos {
		s, ok := since[r]
		if !ok || ctx.Err() != nil {
			continue
		}
		owner, repo, _ := config.SplitRepo(r)
		cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
		closed, err := o.Closed.ListClosed(cctx, owner, repo, s.Add(-time.Minute))
		cancel()
		if err != nil {
			o.Log.Log(logx.Warn, "closed_list_failed", "", err.Error(), map[string]string{"repo": r})
			continue
		}
		for _, iss := range closed {
			key := Key(iss.Owner, iss.Repo, iss.Number)
			e := st.Issues[key]
			if e == nil || e.QitemID == "" || iss.ClosedAt.IsZero() {
				continue
			}
			if _, open := visible[key]; open {
				continue
			}
			if e.NotifiedClosedAt.Equal(iss.ClosedAt) {
				e.ClosedAt = iss.ClosedAt // same closure, already handled (status keeps showing it)
				continue
			}
			if iss.ClosedAt.Before(e.ClosureWatchSince) {
				reason := iss.StateReason
				if reason == "" {
					reason = "completed"
				}
				e.ClosedAt, e.ClosedReason, e.NotifiedClosedAt = iss.ClosedAt, reason, iss.ClosedAt
				o.Log.Log(logx.Info, "closed_baseline", key, reason, map[string]string{"closed_at": iss.ClosedAt.Format(time.RFC3339),
					"watch_since": e.ClosureWatchSince.Format(time.RFC3339)})
				if err := save(); err != nil {
					return notified
				}
				continue
			}
			if o.noticeClosure(ctx, e, iss) {
				notified++
				if err := save(); err != nil {
					return notified
				}
			}
		}
	}
	return notified
}

// noticeClosure records one closure and sends the PM row and the seat line.
// false = the PM row could not be confirmed; the closure is retried next poll
// with the same row id.
func (o *Orchestrator) noticeClosure(ctx context.Context, e *store.Entry, iss ghclient.Issue) bool {
	if o.Issues != nil && iss.ClosedBy == "" {
		cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
		if full, err := o.Issues.GetIssue(cctx, iss.Owner, iss.Repo, iss.Number); err == nil && full.ClosedAt.Equal(iss.ClosedAt) {
			iss.ClosedBy = full.ClosedBy
			if full.StateReason != "" {
				iss.StateReason = full.StateReason
			}
		}
		cancel()
	}
	reason := iss.StateReason
	if reason == "" {
		reason = "completed" // GitHub reports null for closures made before state_reason existed
	}
	if e.ClosedAt.IsZero() || !e.ClosedAt.Equal(iss.ClosedAt) {
		o.Log.Log(logx.Info, "issue_closed", e.Key, reason, map[string]string{"closed_at": iss.ClosedAt.Format(time.RFC3339), "closed_by": dash(iss.ClosedBy)})
	}
	e.ClosedAt, e.ClosedReason, e.ClosedBy = iss.ClosedAt, reason, iss.ClosedBy
	if iss.Title != "" {
		e.Title = iss.Title
	}
	if len(iss.Labels) > 0 {
		e.Labels = iss.Labels
	}
	pm := o.Cfg.RoleLabelSeats[PMRoleLabel]
	if pm == "" {
		o.Log.Log(logx.Warn, "closed_no_pm_seat", e.Key, "role_label_seats has no "+PMRoleLabel+"; closure recorded without a notice", nil)
		e.NotifiedClosedAt = iss.ClosedAt
		return true
	}
	id := ClosedQitemID(e.Owner, e.Repo, e.Number, iss.ClosedAt)
	openRows := openRowsOf(e)
	req := rigq.CreateRequest{QitemID: id, Source: o.Cfg.SourceSession, Destination: pm, Priority: "routine",
		Summary: fmt.Sprintf("GH #%d 닫힘(%s) → push·정리", e.Number, reason), Body: closureBody(e, iss, reason, openRows),
		Tags: append(append([]string{}, o.Cfg.Tags...), "source:agent-orchestrator", "closed-issue"), Mission: o.Cfg.Mission}
	cctx, cancel := context.WithTimeout(ctx, o.Cfg.RigTimeout.Duration)
	res := o.Rig.Create(cctx, req)
	cancel()
	if res.Outcome != rigq.OK && (res.Outcome == rigq.Unknown || res.ErrorCode == "qitem_id_reuse") {
		// The create may have committed (or a retry with a changed body hit the
		// same id): look before deciding, like the dispatch path (reviewer note).
		if sh := o.show(ctx, id); sh.Outcome == rigq.OK {
			o.Log.Log(logx.Info, "closed_notice_found", e.Key, "row exists after "+describe(res), map[string]string{"qitem_id": id})
			res = sh
		}
	}
	if res.Outcome != rigq.OK {
		o.Log.Log(logx.Warn, "closed_notice_failed", e.Key, describe(res), map[string]string{"qitem_id": id})
		return false
	}
	e.ClosedNoticeID = id
	// One line to each seat that still holds an open row of this issue.
	for _, row := range openRows {
		if row.seat == "" {
			continue
		}
		msg := fmt.Sprintf("[배정기] GH #%d이 닫혔다(%s, %s). 하던 일을 정리하고 row %s를 닫아 달라. PM에게도 알렸다(%s).",
			e.Number, reason, iss.ClosedAt.Format("01-02 15:04Z"), row.id, id)
		cctx, cancel := context.WithTimeout(ctx, o.Cfg.RigTimeout.Duration)
		ok, detail := o.Rig.Send(cctx, row.seat, msg)
		cancel()
		if ok {
			o.Log.Log(logx.Info, "closed_seat_notified", e.Key, row.seat, map[string]string{"qitem_id": row.id})
		} else {
			// The PM row is the durable notice; a failed terminal line is logged, not retried.
			o.Log.Log(logx.Warn, "closed_seat_notice_failed", e.Key, detail, map[string]string{"seat": row.seat, "qitem_id": row.id})
		}
	}
	e.NotifiedClosedAt, e.ClosedNotifiedAt = iss.ClosedAt, o.now()
	o.Log.Log(logx.Info, "closed_notified", e.Key, pm, map[string]string{"qitem_id": id, "open_rows": fmt.Sprint(len(openRows))})
	return true
}

type openRow struct{ id, seat, state string }

// openRowsOf: the entry's current row when it is not finished (the queue
// state as last tracked).
func openRowsOf(e *store.Entry) []openRow {
	if e.QitemID == "" || rigq.Finished(e.QueueState) {
		return nil
	}
	return []openRow{{id: e.QitemID, seat: e.Seat, state: dash(e.QueueState)}}
}

func closureBody(e *store.Entry, iss ghclient.Issue, reason string, rows []openRow) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# GitHub 이슈 닫힘: %s/%s#%d\n\n", e.Owner, e.Repo, e.Number)
	fmt.Fprintf(&b, "- 제목: %s\n- URL: %s\n- 닫힘 이유: %s\n- 닫은 사람: %s\n- 닫은 시각: %s\n", e.Title, e.URL, reason, dash(iss.ClosedBy), iss.ClosedAt.Format(time.RFC3339))
	role := "-"
	for _, l := range e.Labels {
		if strings.HasPrefix(l, "agent:") {
			role = l
		}
	}
	fmt.Fprintf(&b, "- 마지막 역할 라벨: %s\n", role)
	if len(rows) == 0 {
		b.WriteString("- 열린 row: 없음\n")
	} else {
		b.WriteString("- 열린 row(담당 좌석에 한 줄 알림, 취소하지 않음):\n")
		for _, r := range rows {
			fmt.Fprintf(&b, "  - %s · %s · %s\n", r.id, r.seat, r.state)
		}
	}
	b.WriteString("\n할 일: push와 정리(이 row 하나만 배정기가 PM에게 보낸다. 닫힌 이슈에는 회차를 만들지 않는다).\n")
	return b.String()
}
