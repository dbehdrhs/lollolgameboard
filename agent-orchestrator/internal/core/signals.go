package core

// Signals (issue #24, v4 after the #22 incident and review v3).
//
// The person decides the next seat with explicit GitHub label decisions.
// When the current round's row is finished (done / handed-off / canceled /
// denied / failed), the issue is open with exactly one role label + READY and
// no needs-user, and there is at least one TRIGGER after the last round's
// cut, one new round is made for the role label shown now (same seat
// allowed). Triggers:
//   - label events: `labeled agent:*` (configured role), `labeled READY`,
//     `unlabeled needs-user`;
//   - a v2 handoff comment of `pm handoff`.
//
// Comments (marked or not) and other label events (priority, progress,
// unlabeled READY / role) never trigger: an agent's own comments or label
// edits cannot loop its seat.
//
// Before deciding, the issue is read again (GET /issues/N) after the
// comments and events, and its labels are used:
//   - the newest `labeled agent:*` trigger must be the role shown now
//     (unless that label was removed again); otherwise wait (event/label lag);
//   - a v2 handoff whose to= is the current role gives -h{commentID};
//     if to= differs, follow the labels only when a trigger event came after
//     that comment, else wait (as in #19);
//   - a bundle without a role label decision (READY re-added and/or
//     needs-user removed only) is confirmed on the next poll, because the
//     person may still be changing the role. A role label assigns at once.
//
// Ordering and consumption:
//   - Event ids and comment ids are different number spaces with their own
//     watermarks (EventSeenID, HandoffSeenID); never compared with each other.
//     Across them, order is by GitHub created_at only; this host's clock is
//     never compared with GitHub times (#19 lesson).
//   - Making a round consumes everything visible and sets SignalCut =
//     max(newest created_at seen, trigger time). Triggers consistent with
//     that round (READY, needs-user removal, the same seat's role label) are
//     consumed up to SignalCut + SignalGrace (one burst of edits, even if
//     seen late). A role label for another seat is always a new decision.
//     v2 comments use SignalCut without grace.
//
// Logins are not used: the PM and the user share one GitHub account.

import (
	"context"
	"fmt"
	"strconv"
	"strings"
	"time"

	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/logx"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// AgentCommentMarker is appended by `bin/pm` to every comment it posts.
const AgentCommentMarker = "<!-- agent-comment -->"

// agentFirstLine: a comment whose first line starts with one of these
// (case-insensitive, after trimming spaces) is an agent comment.
// "**[" covers any bold bracketed tag (**[PM], **[dev], …); "**dev", "**reviewer",
// "**pm" cover real comments like "**reviewer 검증 완료 → 사용자 확인 요청 …**".
var agentFirstLine = []string{"**[", "**dev", "**reviewer", "**pm", "[dev]", "[reviewer]", "**인계**"}

// IsAgentComment reports whether a comment was written by an agent (and so
// is never a user answer).
func IsAgentComment(body string) bool {
	if strings.Contains(body, "<!-- pm-handoff") || strings.Contains(body, AgentCommentMarker) {
		return true
	}
	first := strings.TrimSpace(strings.TrimLeft(body, " \t\r\n\uFEFF"))
	if i := strings.IndexAny(first, "\r\n"); i >= 0 {
		first = first[:i]
	}
	low := strings.ToLower(first)
	for _, p := range agentFirstLine {
		if strings.HasPrefix(low, strings.ToLower(p)) {
			return true
		}
	}
	return false
}

// signals is everything one poll knows about an issue's history.
type signals struct {
	comments []ghclient.Comment
	events   []ghclient.Event
}

// fetchSignals lists all comments and (when enabled) all label events. Any
// failure — including one page of either list — fails the whole fetch, so no
// round is decided on a partial history.
func (o *Orchestrator) fetchSignals(ctx context.Context, owner, repo string, number int) (signals, error) {
	var s signals
	c, err := o.fetchComments(ctx, owner, repo, number)
	if err != nil {
		return signals{}, fmt.Errorf("comments: %w", err)
	}
	s.comments = c
	if o.Events != nil {
		ev, err := o.fetchEvents(ctx, owner, repo, number)
		if err != nil {
			return signals{}, fmt.Errorf("events: %w", err)
		}
		s.events = ev
	}
	return s, nil
}

// fetchWhat names the failed list for status ("댓글" or "사건").
func fetchWhat(err error) string {
	if err != nil && strings.HasPrefix(err.Error(), "events:") {
		return "사건"
	}
	return "댓글"
}

func (o *Orchestrator) fetchEvents(ctx context.Context, owner, repo string, number int) ([]ghclient.Event, error) {
	cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
	defer cancel()
	return o.Events.ListEvents(cctx, owner, repo, number)
}

func eventsMarked(e *store.Entry) bool { return e.EventMarked == e.Generation+1 }

// fullyMarked: both watermarks are final for the current generation.
func (o *Orchestrator) fullyMarked(e *store.Entry) bool {
	return marked(e) && (o.Events == nil || eventsMarked(e))
}

func maxEventID(evs []ghclient.Event) int64 {
	var m int64
	for _, ev := range evs {
		if ev.ID > m {
			m = ev.ID
		}
	}
	return m
}

// horizon is the newest GitHub created_at among all comments and events.
func horizon(s signals) time.Time {
	var t time.Time
	for _, c := range s.comments {
		if c.CreatedAt.After(t) {
			t = c.CreatedAt
		}
	}
	for _, ev := range s.events {
		if ev.CreatedAt.After(t) {
			t = ev.CreatedAt
		}
	}
	return t
}

// consumeAll raises both watermarks to everything visible now and moves the
// cut to the newest GitHub time seen. Used when a round is prepared
// (initial / redispatch / automatic).
func (o *Orchestrator) consumeAll(e *store.Entry, s signals) { o.consume(e, s, true, time.Time{}) }

// consume: eventsOK=false when the events list could not be read (first
// dispatch only); then the event watermark stays unset and the baseline
// pass sets it on a later poll.
func (o *Orchestrator) consume(e *store.Entry, s signals, eventsOK bool, at time.Time) {
	if m := maxHandoffID(s.comments); m > e.HandoffSeenID {
		e.HandoffSeenID = m
	}
	e.HandoffMarked, e.BaselineSkipped = e.Generation+1, 0
	if o.Events != nil && eventsOK {
		if m := maxEventID(s.events); m > e.EventSeenID {
			e.EventSeenID = m
		}
		e.EventMarked = e.Generation + 1
	}
	h := horizon(s)
	if at.After(h) {
		h = at
	}
	if h.After(e.SignalCut) {
		e.SignalCut = h
	}
}

// DefaultSignalGrace: GitHub-time window after a round's trigger whose
// changes belong to the same burst of edits.
const DefaultSignalGrace = 60 * time.Second

func (o *Orchestrator) grace() time.Duration {
	if o.SignalGrace > 0 {
		return o.SignalGrace
	}
	return DefaultSignalGrace
}

// changeCut is the point after which label events and plain comments
// count: SignalCut + grace (the rest of the same burst of edits), or the
// baseline floor (answer_floor) for entries dispatched by older binaries.
// v2 handoff comments use SignalCut without the grace: an agent's next
// handoff must never be swallowed.
func (o *Orchestrator) changeCut(e *store.Entry) time.Time {
	c := e.SignalCut
	if !c.IsZero() {
		c = c.Add(o.grace())
	}
	if e.AnswerFloor.After(c) {
		return e.AnswerFloor
	}
	return c
}

// markAll consumes every signal existing now (initial / redispatch).
func (o *Orchestrator) markAll(e *store.Entry, s signals, why string) {
	o.consumeAll(e, s)
	o.Log.Log(logx.Info, "handoff_watermark", e.Key, why, map[string]string{
		"seen_id": strconv.FormatInt(e.HandoffSeenID, 10), "event_seen_id": strconv.FormatInt(e.EventSeenID, 10)})
}

// baselineEvents: first run of the #24 binary for an entry that already has
// a row. Every label event so far is consumed, so running issues (#21, #22)
// get no replayed round. SignalCut is left alone on purpose: a pending #19
// handoff comment must stay valid.
func (o *Orchestrator) baselineEvents(e *store.Entry, evs []ghclient.Event, comments []ghclient.Comment) {
	if !e.EventCutPending.IsZero() { // first dispatch without events: consume up to that poll only
		for _, ev := range evs {
			if !ev.CreatedAt.After(e.EventCutPending) && ev.ID > e.EventSeenID {
				e.EventSeenID = ev.ID
			}
		}
		e.EventMarked, e.EventCutPending = e.Generation+1, time.Time{}
		o.Log.Log(logx.Info, "event_baseline", e.Key, "label events up to the first dispatch are consumed",
			map[string]string{"event_seen_id": strconv.FormatInt(e.EventSeenID, 10), "qitem_id": e.QitemID})
		return
	}
	if m := maxEventID(evs); m > e.EventSeenID {
		e.EventSeenID = m
	}
	e.EventMarked = e.Generation + 1
	// Changes up to this floor are consumed (SignalCut itself is left alone,
	// see above). If the issue is on hold right now (last needs-user event is
	// an add), the floor is that add, so what the person writes during this
	// hold still counts when they release it.
	floor := horizon(signals{events: evs, comments: comments})
	var last *ghclient.Event
	for i := range evs {
		if LabelEq(evs[i].Label, HoldLabel) && (last == nil || evs[i].ID > last.ID) {
			last = &evs[i]
		}
	}
	if last != nil && last.Event == "labeled" {
		floor = last.CreatedAt
	}
	if floor.After(e.AnswerFloor) {
		e.AnswerFloor = floor
	}
	o.Log.Log(logx.Info, "event_baseline", e.Key, "label events up to now are consumed",
		map[string]string{"event_seen_id": strconv.FormatInt(e.EventSeenID, 10), "qitem_id": e.QitemID})
}

// baselineEventsAll runs once per entry (retried until it succeeds) at the
// start of a poll, before any signal is evaluated.
func (o *Orchestrator) baselineEventsAll(ctx context.Context, st *store.State) {
	if o.Events == nil {
		return
	}
	for _, e := range st.Sorted() {
		if ctx.Err() != nil {
			return
		}
		if e.QitemID == "" || eventsMarked(e) {
			continue // not prepared yet: preparing the round marks it
		}
		evs, err := o.fetchEvents(ctx, e.Owner, e.Repo, e.Number)
		if err != nil {
			o.Log.Log(logx.Warn, "events_failed", e.Key, "baseline: "+err.Error(), nil)
			continue
		}
		var cs []ghclient.Comment
		if o.Comments != nil {
			if cs, err = o.fetchComments(ctx, e.Owner, e.Repo, e.Number); err != nil {
				o.Log.Log(logx.Warn, "comments_failed", e.Key, "baseline: "+err.Error(), nil)
				continue
			}
		}
		o.baselineEvents(e, evs, cs)
	}
}

// trigger is the signal chosen to open the next round.
type trigger struct {
	via       string // handoff | label | comment
	commentID int64  // handoff / plain comment
	eventID   int64  // label event
	to        string // role label of the new round (the current one)
	at        time.Time
}

// Wait reasons added by #24 v4.
const (
	waitLabelSettle = "라벨 변경 반영 대기"
	waitReadyOnly   = "READY만 다시 붙음 — 다음 폴링에 확정"
	waitUnholdOnly  = "needs-user 해제만 — 다음 폴링에 확정"
	waitIssueErr    = "이슈 조회 실패"
)

// triggerKind classifies a label event (#24 v4). Only explicit label
// decisions trigger: labeled role, labeled READY, unlabeled needs-user.
func (o *Orchestrator) triggerKind(ev ghclient.Event) string {
	switch {
	case ev.Event == "labeled" && LabelEq(ev.Label, o.Cfg.ReadyLabel):
		return "ready"
	case ev.Event == "unlabeled" && LabelEq(ev.Label, HoldLabel):
		return "unhold"
	case ev.Event == "labeled":
		if _, ok := lookupLabel(o.Cfg.RoleLabelSeats, ev.Label); ok {
			return "role"
		}
	}
	return ""
}

// pick chooses at most one trigger (see the file comment). iss carries the
// labels confirmed by GET /issues/N after the signals were read.
func (o *Orchestrator) pick(e *store.Entry, iss ghclient.Issue, d Decision, s signals) (trigger, string) {
	role := o.roleLabel(iss.Labels)
	if o.Events == nil { // #19 mode: v2 handoff comments only
		cut := e.SignalCut
		h, ok := latestHandoff(e, s.comments, func(t time.Time) bool { return cut.IsZero() || t.After(cut) })
		switch {
		case !ok && e.BaselineSkipped > 0:
			return trigger{}, fmt.Sprintf("%s(도입 전 인계 댓글 %d는 기준선으로 소비됨 — 필요하면 redispatch)", waitNoHand, e.BaselineSkipped)
		case !ok:
			return trigger{}, waitNoHand
		case d.Reason != "":
			return trigger{}, waitUnrouted + "(" + d.Reason + ")"
		case role == "" || !LabelEq(role, h.To):
			return trigger{}, fmt.Sprintf("%s(인계 %s, 라벨 %s)", waitMismatch, h.To, dash(role))
		}
		return trigger{via: "handoff", commentID: h.CommentID, to: h.To, at: h.CreatedAt}, ""
	}

	// Cuts. Events consistent with the round that was made (READY, needs-user
	// removal, the same seat's role label) are consumed up to SignalCut +
	// grace. A role label for another seat is a new decision: only SignalCut.
	base := e.SignalCut
	if e.AnswerFloor.After(base) {
		base = e.AnswerFloor
	}
	graceCut := base
	if !e.SignalCut.IsZero() {
		if g := e.SignalCut.Add(o.grace()); g.After(graceCut) {
			graceCut = g
		}
	}
	var trig []ghclient.Event // explicit decisions after the cut
	var lastRole *ghclient.Event
	for _, ev := range s.events {
		k := o.triggerKind(ev)
		if k == "" || ev.ID <= e.EventSeenID {
			continue
		}
		cut := graceCut
		if k == "role" {
			if seat, _ := lookupLabel(o.Cfg.RoleLabelSeats, ev.Label); seat != e.Seat {
				cut = base
			}
		}
		if !cut.IsZero() && !ev.CreatedAt.After(cut) {
			continue
		}
		trig = append(trig, ev)
		if k == "role" && (lastRole == nil || ev.ID > lastRole.ID) {
			ev := ev
			lastRole = &ev
		}
	}
	var v2 *Handoff
	if h, ok := latestHandoff(e, s.comments, func(t time.Time) bool { return e.SignalCut.IsZero() || t.After(e.SignalCut) }); ok {
		v2 = &h
	}
	if len(trig) == 0 && v2 == nil {
		if e.BaselineSkipped > 0 {
			return trigger{}, fmt.Sprintf("%s(도입 전 인계 댓글 %d는 기준선으로 소비됨 — 필요하면 redispatch)", waitNoHand, e.BaselineSkipped)
		}
		return trigger{}, waitNoHand
	}
	if d.Reason != "" || role == "" {
		return trigger{}, waitUnrouted + "(" + dash(d.Reason) + "; 역할 라벨 1개 + READY 필요)"
	}
	// Confirm the role: the newest role decision must be what the issue
	// shows now, unless it was undone (unlabeled later).
	if lastRole != nil && !LabelEq(lastRole.Label, role) {
		undone := false
		for _, ev := range s.events {
			if ev.Event == "unlabeled" && LabelEq(ev.Label, lastRole.Label) && ev.ID > lastRole.ID {
				undone = true
			}
		}
		if !undone {
			return trigger{}, fmt.Sprintf("%s(최근 부착 %s, 지금 %s)", waitLabelSettle, lastRole.Label, role)
		}
	}
	// Decisions that lead to the current role.
	var cur []ghclient.Event
	for _, ev := range trig {
		if o.triggerKind(ev) == "role" && !LabelEq(ev.Label, role) {
			continue // another role, undone above
		}
		cur = append(cur, ev)
	}
	if v2 != nil {
		if LabelEq(v2.To, role) {
			e.PendingReady = 0
			return trigger{via: "handoff", commentID: v2.CommentID, to: role, at: v2.CreatedAt}, ""
		}
		after := false
		for _, ev := range cur {
			after = after || ev.CreatedAt.After(v2.CreatedAt)
		}
		if !after { // as in #19: wait until the labels follow the handoff
			return trigger{}, fmt.Sprintf("%s(인계 %s, 라벨 %s)", waitMismatch, v2.To, role)
		}
	}
	if len(cur) == 0 {
		return trigger{}, waitNoHand
	}
	latest, noRole, unhold := cur[0], true, false
	for _, ev := range cur {
		if ev.ID > latest.ID {
			latest = ev
		}
		switch o.triggerKind(ev) {
		case "role":
			noRole = false
		case "unhold":
			unhold = true
		}
	}
	// No role label decision in the bundle (READY and/or needs-user removal
	// only): the person may still be changing the role. Confirm it on the
	// next poll with nothing newer (v4.1: also for a needs-user removal).
	if noRole && e.PendingReady != latest.ID {
		e.PendingReady = latest.ID
		if unhold {
			return trigger{}, waitUnholdOnly
		}
		return trigger{}, waitReadyOnly
	}
	e.PendingReady = 0
	return trigger{via: "label", eventID: latest.ID, to: role, at: latest.CreatedAt}, ""
}
