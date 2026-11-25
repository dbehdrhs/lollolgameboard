package core

// Rounds (issue #19): one GitHub issue may travel dev → reviewer → dev → …
// Each explicit handoff comment opens exactly one new round, i.e. one new
// queue row for the seat of the role the comment names.
//
// A new round is created in a poll when ALL hold:
//  1. the issue is open, READY and not needs-user (visible in this poll);
//  2. the current round's row is terminal (done / handed-off);
//  3. there is an unconsumed v2 handoff comment created after that row was
//     dispatched (the latest one if several);
//  4. its to= equals the issue's single role label (LabelEq).
//
// Arrival order of comment, label change and row closure does not matter:
// the poll in which all conditions first hold creates the round.
//
// Consumption: comment id <= HandoffSeenID, or created at/before the current
// round's dispatch time, or at/before HandoffBaselineAt (legacy entries and
// manual redispatch) counts as consumed. The round's qitem id is derived from
// the comment id, so retries/restarts reuse the same id.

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

// commentSkew widens the since= window against clock differences between
// this host and GitHub. Consumption itself is decided by id and time below.
const commentSkew = 10 * time.Minute

// Wait reasons shown in status (Korean, operator-facing).
const (
	waitRunning  = "이전 회차 진행 중"
	waitHeld     = "needs-user 보류"
	waitNoHand   = "인계 댓글 없음"
	waitCommErr  = "댓글 조회 실패"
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
	e.HandoffBaselineAt = now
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
	r := store.Round{N: len(e.Rounds) + 1, Via: via, Seat: e.Seat, QitemID: e.QitemID, At: at}
	if n := len(e.Rounds); n > 0 {
		r.Prev, r.PrevSeat = e.Rounds[n-1].QitemID, e.Rounds[n-1].Seat
	} else if k := len(e.PrevQitemIDs); k > 0 {
		r.Prev = e.PrevQitemIDs[k-1]
	}
	e.Rounds = append(e.Rounds, r)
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

// latestHandoff returns the newest unconsumed handoff for the entry.
func latestHandoff(e *store.Entry, comments []ghclient.Comment) (Handoff, bool) {
	var best Handoff
	ok := false
	for _, c := range comments {
		h, is := ParseHandoff(c)
		if !is || h.CommentID <= e.HandoffSeenID {
			continue
		}
		if !e.DispatchedAt.IsZero() && !h.CreatedAt.After(e.DispatchedAt) {
			continue
		}
		if !e.HandoffBaselineAt.IsZero() && !h.CreatedAt.After(e.HandoffBaselineAt) {
			continue
		}
		if !ok || h.CommentID > best.CommentID {
			best, ok = h, true
		}
	}
	return best, ok
}

// baselineConsumed finds a handoff made after the current row was
// dispatched but consumed only by the baseline (upgrade or manual
// redispatch), so status can say a manual redispatch may still be needed.
func baselineConsumed(e *store.Entry, comments []ghclient.Comment) (Handoff, bool) {
	if e.HandoffBaselineAt.IsZero() {
		return Handoff{}, false
	}
	var best Handoff
	ok := false
	for _, c := range comments {
		h, is := ParseHandoff(c)
		if !is || h.CommentID <= e.HandoffSeenID || h.CreatedAt.After(e.HandoffBaselineAt) {
			continue
		}
		if !e.DispatchedAt.IsZero() && !h.CreatedAt.After(e.DispatchedAt) {
			continue
		}
		if !ok || h.CommentID > best.CommentID {
			best, ok = h, true
		}
	}
	return best, ok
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
	if !rigq.Terminal(e.QueueState) {
		if rigq.Closed(e.QueueState) {
			o.setWait(e, waitClosed+"("+e.QueueState+"); 자동 회차 없음 — 필요하면 redispatch")
		} else {
			o.setWait(e, waitRunning+"("+dash(e.QueueState)+")")
		}
		return nil
	}
	// Window starts at the current row's dispatch (not the baseline), so a
	// handoff consumed by the baseline can still be explained in status.
	since := e.DispatchedAt
	if since.IsZero() {
		since = e.HandoffBaselineAt
	}
	if !since.IsZero() {
		since = since.Add(-commentSkew)
	}
	cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
	comments, err := o.Comments.ListComments(cctx, iss.Owner, iss.Repo, iss.Number, since)
	cancel()
	if err != nil {
		o.Log.Log(logx.Warn, "comments_failed", e.Key, err.Error(), nil)
		o.setWait(e, waitCommErr+"; 다음 폴링에서 다시")
		return nil
	}
	h, ok := latestHandoff(e, comments)
	if !ok {
		if b, was := baselineConsumed(e, comments); was {
			o.setWait(e, fmt.Sprintf("%s(도입 전 인계 댓글 %d to=%s는 기준선으로 소비됨 — 필요하면 redispatch)", waitNoHand, b.CommentID, b.To))
			return nil
		}
		o.setWait(e, waitNoHand)
		return nil
	}
	if d.Reason != "" {
		o.setWait(e, waitUnrouted+"("+d.Reason+")")
		return nil
	}
	role := o.roleLabel(iss.Labels)
	if role == "" || !LabelEq(role, h.To) {
		o.setWait(e, fmt.Sprintf("%s(인계 %s, 라벨 %s)", waitMismatch, h.To, dash(role)))
		return nil
	}

	now := o.now()
	prevID, prevSeat := e.QitemID, e.Seat
	if prevID != "" {
		e.PrevQitemIDs = append(e.PrevQitemIDs, prevID)
	}
	e.Generation++
	id := HandoffQitemID(iss.Owner, iss.Repo, iss.Number, h.CommentID)
	e.HandoffSeenID = h.CommentID
	e.Seat, e.Priority, e.QitemID, e.Reason, e.Wait = d.Seat, d.Priority, id, "", ""
	e.Attempts, e.LastError, e.QueueState, e.ClosureReason, e.ClosureRequiredAt, e.Overdue = 0, "", "", "", "", false
	e.DispatchedAt = time.Time{}
	e.Rounds = append(e.Rounds, store.Round{N: len(e.Rounds) + 1, Prev: prevID, PrevSeat: prevSeat, Via: "handoff",
		CommentID: h.CommentID, To: h.To, Seat: d.Seat, QitemID: id, At: now})
	e.Payload = o.payload(iss, e, d, id)
	e.Payload.Body += fmt.Sprintf("\n## 회차\n- 회차 %d (이전 %s → %s)\n- 인계 댓글: %s#issuecomment-%d (to=%s)\n- 이전 qitem: %s\n",
		len(e.Rounds), dash(prevSeat), d.Seat, iss.HTMLURL, h.CommentID, h.To, dash(prevID))
	e.State, e.UpdatedAt = store.Pending, now
	o.Log.Log(logx.Info, "round_created", e.Key, "", map[string]string{"round": strconv.Itoa(len(e.Rounds)),
		"comment_id": strconv.FormatInt(h.CommentID, 10), "to": h.To, "prev_seat": prevSeat, "seat": d.Seat, "qitem_id": id})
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
