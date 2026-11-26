package core

// Rounds (issue #19): one GitHub issue may travel dev → reviewer → dev → …
// Each explicit handoff comment opens exactly one new round, i.e. one new
// queue row for the seat of the role the comment names.
//
// A new round is created in a poll when ALL hold:
//  1. the issue is open, READY and not needs-user (visible in this poll);
//  2. the current round's row is terminal (done / handed-off);
//  3. there is an unconsumed v2 handoff comment (the latest one if several);
//  4. its to= equals the issue's single role label (LabelEq).
//
// Arrival order of comment, label change and row closure does not matter:
// the poll in which all conditions first hold creates the round.
//
// Consumption is decided by comment ID only — never by comparing this
// host's clock with GitHub's created_at (review of #19: clock skew caused a
// duplicate after redispatch, or a missed fast handoff). A v2 handoff with
// id <= HandoffSeenID is consumed. The watermark is raised:
//   - when a round is opened by a handoff: that comment's id;
//   - when an initial or redispatched round is prepared, and by the
//     `redispatch` command itself: the newest v2 handoff id at that moment;
//   - once, for entries written by older (time-based) binaries: their time
//     cut-off is converted to an id (migrateWatermark). This is the only
//     place a time is compared, and only for state predating this rule.
// The round's qitem id is derived from the comment id, so retries/restarts
// reuse the same id.
//
// #24 (when Events is wired) replaces condition 3/4 with "any change after
// the last round's cut → round for the current role label": see signals.go.

import (
	"context"
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"time"

	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/logx"
	"lollolfc.local/agent-orchestrator/internal/rigq"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// handoffRe matches the v2 marker written by `bin/pm handoff`:
// <!-- pm-handoff: v2 to=agent:dev key=0123456789abcdef -->
// The old marker (no to=) is deliberately not matched.
var handoffRe = regexp.MustCompile(`pm-handoff:\s*v2\s+to=(\S+)\s+key=([0-9a-f]{16})`)

// Handoff is one parsed handoff comment.
type Handoff struct {
	CommentID int64
	To        string
	Key       string
	CreatedAt time.Time
}

// ParseHandoff returns the handoff carried by a comment body, if any.
func ParseHandoff(c ghclient.Comment) (Handoff, bool) {
	m := handoffRe.FindStringSubmatch(c.Body)
	if m == nil {
		return Handoff{}, false
	}
	return Handoff{CommentID: c.ID, To: m[1], Key: m[2], CreatedAt: c.CreatedAt}, true
}

// Wait reasons shown in status (Korean, operator-facing).
const (
	waitRunning  = "이전 회차 진행 중"
	waitHeld     = "needs-user 보류"
	waitNoHand   = "인계 신호 없음"
	waitCommErr  = "댓글·사건 조회 실패"
	waitMismatch = "인계 대상≠역할 라벨"
	waitClosed   = "이전 회차 row가 완료 없이 닫힘"
	waitUnrouted = "라우팅 불가"
)

// baseline gives an entry dispatched before round tracking existed one
// synthetic round and consumes every handoff comment made so far, so
// already-handled handoffs (e.g. #17) are never replayed.
func (o *Orchestrator) baseline(e *store.Entry) {
	if len(e.Rounds) > 0 || !e.HandoffBaselineAt.IsZero() || (e.QitemID == "" && len(e.PrevQitemIDs) == 0) {
		return
	}
	now := o.now()
	e.HandoffBaselineAt = now // converted to an id watermark on the first comment fetch
	if e.QitemID != "" {
		e.Rounds = append(e.Rounds, store.Round{N: len(e.PrevQitemIDs) + 1, Via: "legacy", Seat: e.Seat,
			QitemID: e.QitemID, At: e.DispatchedAt, QueueState: e.QueueState,
			Started: e.QueueState == "in-progress" || rigq.Terminal(e.QueueState)})
	}
	o.Log.Log(logx.Info, "round_baseline", e.Key, "handoff comments up to now are consumed", map[string]string{"qitem_id": e.QitemID})
}

// recordRound appends the round for a freshly prepared payload (initial or
// redispatch). Auto handoff rounds are appended by nextRound.
func recordRound(e *store.Entry, via string, at time.Time) {
	if n := len(e.Rounds); n > 0 && e.Rounds[n-1].QitemID == e.QitemID {
		return
	}
	r := store.Round{N: nextRoundN(e), Via: via, Seat: e.Seat, QitemID: e.QitemID, At: at}
	if n := len(e.Rounds); n > 0 {
		r.Prev, r.PrevSeat = e.Rounds[n-1].QitemID, e.Rounds[n-1].Seat
	} else if k := len(e.PrevQitemIDs); k > 0 {
		r.Prev = e.PrevQitemIDs[k-1]
	}
	e.Rounds = append(e.Rounds, r)
}

// nextRoundN continues the numbering of the last round (a legacy round may
// start above 1), so numbers never go backwards.
func nextRoundN(e *store.Entry) int {
	if n := len(e.Rounds); n > 0 {
		return e.Rounds[n-1].N + 1
	}
	return len(e.PrevQitemIDs) + 1
}

func currentRound(e *store.Entry) *store.Round {
	for i := len(e.Rounds) - 1; i >= 0; i-- {
		if e.Rounds[i].QitemID == e.QitemID {
			return &e.Rounds[i]
		}
	}
	return nil
}

func (o *Orchestrator) setWait(e *store.Entry, w string) {
	if e.Wait != w && w != "" {
		o.Log.Log(logx.Info, "round_wait", e.Key, w, map[string]string{"qitem_id": e.QitemID})
	}
	e.Wait = w
}

// latestHandoff returns the newest unconsumed handoff (id > watermark, and
// fresh: created after SignalCut, #24).
func latestHandoff(e *store.Entry, comments []ghclient.Comment, fresh func(time.Time) bool) (Handoff, bool) {
	var best Handoff
	ok := false
	for _, c := range comments {
		h, is := ParseHandoff(c)
		if !is || h.CommentID <= e.HandoffSeenID || !fresh(h.CreatedAt) {
			continue
		}
		if !ok || h.CommentID > best.CommentID {
			best, ok = h, true
		}
	}
	return best, ok
}

// maxHandoffID is the newest v2 handoff id among comments (0 if none).
func maxHandoffID(comments []ghclient.Comment) int64 {
	var m int64
	for _, c := range comments {
		if h, ok := ParseHandoff(c); ok && h.CommentID > m {
			m = h.CommentID
		}
	}
	return m
}

func marked(e *store.Entry) bool { return e.HandoffMarked == e.Generation+1 }

// migrateWatermark converts the time cut-off recorded by an older binary
// (dispatch time, upgrade baseline or redispatch time) into an id watermark,
// once. A handoff made after the row's dispatch but consumed only by the
// baseline is remembered in BaselineSkipped for status.
func (o *Orchestrator) migrateWatermark(e *store.Entry, comments []ghclient.Comment) {
	cut := e.DispatchedAt
	if e.HandoffBaselineAt.After(cut) {
		cut = e.HandoffBaselineAt
	}
	var skipped int64
	for _, c := range comments {
		h, ok := ParseHandoff(c)
		if !ok || (!cut.IsZero() && h.CreatedAt.After(cut)) {
			continue
		}
		if h.CommentID > e.HandoffSeenID {
			e.HandoffSeenID = h.CommentID
		}
		if !e.HandoffBaselineAt.IsZero() && (e.DispatchedAt.IsZero() || h.CreatedAt.After(e.DispatchedAt)) && h.CommentID > skipped {
			skipped = h.CommentID
		}
	}
	e.HandoffMarked, e.BaselineSkipped = e.Generation+1, skipped
	o.Log.Log(logx.Info, "handoff_watermark", e.Key, "migrated from time cut-off "+cut.Format(time.RFC3339),
		map[string]string{"seen_id": strconv.FormatInt(e.HandoffSeenID, 10)})
}

// fetchComments lists all comments of an issue (no since= window: the
// decision is by id, so a time window could only hide comments).
func (o *Orchestrator) fetchComments(ctx context.Context, owner, repo string, number int) ([]ghclient.Comment, error) {
	cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
	defer cancel()
	return o.Comments.ListComments(cctx, owner, repo, number, time.Time{})
}

// roleLabel returns the issue's single configured role label, or "".
func (o *Orchestrator) roleLabel(labels []string) string {
	found := ""
	for _, l := range labels {
		if _, ok := lookupLabel(o.Cfg.RoleLabelSeats, l); ok {
			if found != "" && !LabelEq(found, l) {
				return ""
			}
			found = strings.TrimSpace(l)
		}
	}
	return found
}

// nextRound decides and, when due, prepares and dispatches the next round
// for a dispatched issue that is visible (open + READY) in this poll.
func (o *Orchestrator) nextRound(ctx context.Context, iss ghclient.Issue, e *store.Entry, d Decision, save func() error) error {
	if o.Comments == nil {
		return nil
	}
	if d.Held {
		o.setWait(e, waitHeld)
		return nil
	}
	done := rigq.Terminal(e.QueueState) || (o.Events != nil && rigq.Finished(e.QueueState))
	if !done {
		if rigq.Closed(e.QueueState) {
			o.setWait(e, waitClosed+"("+e.QueueState+"); 자동 회차 없음 — 필요하면 redispatch")
		} else {
			o.setWait(e, waitRunning+"("+dash(e.QueueState)+")")
		}
		return nil
	}
	sig, err := o.fetchSignals(ctx, iss.Owner, iss.Repo, iss.Number)
	if err != nil {
		o.Log.Log(logx.Warn, "signals_failed", e.Key, err.Error(), nil)
		o.setWait(e, waitCommErr+"("+fetchWhat(err)+"); 다음 폴링에서 다시")
		return nil
	}
	if !marked(e) {
		o.migrateWatermark(e, sig.comments)
	}
	if o.Events != nil && !eventsMarked(e) {
		o.baselineEvents(e, sig.events, sig.comments)
	}
	if o.Events != nil && o.Issues != nil {
		// Confirm the labels after the signals were read (list → events race).
		cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
		cur, gerr := o.Issues.GetIssue(cctx, iss.Owner, iss.Repo, iss.Number)
		cancel()
		if gerr != nil {
			o.Log.Log(logx.Warn, "issue_get_failed", e.Key, gerr.Error(), nil)
			o.setWait(e, waitIssueErr+"; 다음 폴링에서 다시")
			return nil
		}
		if cur.State != "" && cur.State != "open" {
			o.setWait(e, "이슈가 닫힘")
			return nil
		}
		cur.HTMLURL = iss.HTMLURL
		iss, d = cur, Route(o.Cfg, cur)
		if d.Held {
			o.setWait(e, waitHeld)
			return nil
		}
		if !hasLabel(cur.Labels, o.Cfg.ReadyLabel) {
			o.setWait(e, o.Cfg.ReadyLabel+" 없음")
			return nil
		}
	}
	t, wait := o.pick(e, iss, d, sig)
	if t.via == "" {
		o.setWait(e, wait)
		return nil
	}

	now := o.now()
	prevID, prevSeat := e.QitemID, e.Seat
	if prevID != "" {
		e.PrevQitemIDs = append(e.PrevQitemIDs, prevID)
	}
	e.Generation++
	var id string
	switch t.via {
	case "handoff":
		id = HandoffQitemID(iss.Owner, iss.Repo, iss.Number, t.commentID)
	default:
		id = EventQitemID(iss.Owner, iss.Repo, iss.Number, t.eventID)
	}
	// Every comment and event visible now (and up to the trigger + grace) is
	// consumed with this round.
	o.consume(e, sig, true, t.at)
	if t.via == "handoff" && t.commentID > e.HandoffSeenID {
		e.HandoffSeenID = t.commentID
	}
	e.Seat, e.Priority, e.QitemID, e.Reason, e.Wait = d.Seat, d.Priority, id, "", ""
	e.Attempts, e.LastError, e.QueueState, e.ClosureReason, e.ClosureRequiredAt, e.Overdue = 0, "", "", "", "", false
	e.DispatchedAt = time.Time{}
	n := nextRoundN(e)
	e.Rounds = append(e.Rounds, store.Round{N: n, Prev: prevID, PrevSeat: prevSeat, Via: t.via,
		CommentID: t.commentID, EventID: t.eventID, SignalAt: t.at, To: t.to, Seat: d.Seat, QitemID: id, At: now})
	e.Payload = o.payload(iss, e, d, id)
	var why string
	switch t.via {
	case "handoff":
		why = fmt.Sprintf("- 인계 댓글: %s#issuecomment-%d (지금 역할 라벨 %s)\n", iss.HTMLURL, t.commentID, t.to)
	case "label":
		why = fmt.Sprintf("- 지난 회차 뒤 라벨 변경 (사건 %d, %s), 지금 역할 라벨 %s\n", t.eventID, t.at.Format(time.RFC3339), t.to)
	}
	e.Payload.Body += fmt.Sprintf("\n## 회차\n- 회차 %d (이전 %s → %s)\n%s- 이전 qitem: %s\n", n, dash(prevSeat), d.Seat, why, dash(prevID))
	e.State, e.UpdatedAt = store.Pending, now
	f := map[string]string{"round": strconv.Itoa(n), "via": t.via, "to": t.to, "prev_seat": prevSeat, "seat": d.Seat, "qitem_id": id}
	if t.commentID != 0 {
		f["comment_id"] = strconv.FormatInt(t.commentID, 10)
	}
	if t.eventID != 0 {
		f["event_id"] = strconv.FormatInt(t.eventID, 10)
	}
	o.Log.Log(logx.Info, "round_created", e.Key, "", f)
	if err := save(); err != nil {
		return err
	}
	return o.dispatch(ctx, e, save)
}

// syncLabels: when the current round's row is in-progress, swap READY for
// the in-progress label once per round. Guards against a late update of an
// old round overwriting a new round's READY:
//   - only the CURRENT round is considered (old rows are not tracked);
//   - only while its row is in-progress right now;
//   - only if the issue is visible with READY and its routing still points
//     at this round's seat (a handoff to another role changes it);
//   - once per round (LabelSync recorded in state, survives restarts).
func (o *Orchestrator) syncLabels(ctx context.Context, e *store.Entry, iss ghclient.Issue, visible bool, d Decision) int {
	r := currentRound(e)
	if r == nil || r.LabelSync != "" || e.QueueState != "in-progress" {
		return 0
	}
	skip := func(why string) int {
		r.LabelSync = "skipped:" + why
		o.Log.Log(logx.Info, "label_sync_skipped", e.Key, why, map[string]string{"qitem_id": e.QitemID})
		return 0
	}
	switch {
	case o.Labels == nil:
		return 0 // off: retried if a write token is configured later
	case !visible:
		return skip("READY 없음(이미 " + o.Cfg.InProgressLabel + "이거나 READY 철회)")
	case d.Held:
		return skip("needs-user")
	case d.Reason != "" || d.Seat != r.Seat:
		return skip("역할이 이 회차 좌석과 다름")
	}
	cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
	defer cancel()
	if !o.labelReady {
		if err := o.Labels.EnsureLabel(cctx, iss.Owner, iss.Repo, o.Cfg.InProgressLabel, "fbca04", "담당 좌석이 착수함(orchestrator)"); err != nil {
			o.Log.Log(logx.Warn, "label_sync_failed", e.Key, "ensure label: "+err.Error(), nil)
			return 0
		}
		o.labelReady = true
	}
	// Add first, then remove: the issue is never without a status label.
	if err := o.Labels.AddLabels(cctx, iss.Owner, iss.Repo, iss.Number, []string{o.Cfg.InProgressLabel}); err != nil {
		o.Log.Log(logx.Warn, "label_sync_failed", e.Key, "add: "+err.Error(), nil)
		return 0
	}
	if err := o.Labels.RemoveLabel(cctx, iss.Owner, iss.Repo, iss.Number, o.Cfg.ReadyLabel); err != nil {
		o.Log.Log(logx.Warn, "label_sync_failed", e.Key, "remove: "+err.Error(), nil)
		return 0 // retried next poll (still READY → visible); add is idempotent
	}
	r.LabelSync = "done"
	o.Log.Log(logx.Info, "label_sync", e.Key, o.Cfg.ReadyLabel+" → "+o.Cfg.InProgressLabel,
		map[string]string{"qitem_id": e.QitemID, "round": strconv.Itoa(r.N)})
	return 1
}

func dash(s string) string {
	if s == "" {
		return "-"
	}
	return s
}
