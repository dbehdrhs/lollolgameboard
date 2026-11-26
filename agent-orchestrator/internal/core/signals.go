package core

// Signals (issue #24): besides the v2 handoff comment of #19, two GitHub
// actions a person can do by hand open the next round:
//
//  1. label: a `labeled` event of a role label, made after the watermark,
//     equal to the issue's single role label now, whose seat differs from
//     the current round's seat (Dev→Reviewer→Dev by labels only).
//  2. resume: the MOST RECENT `unlabeled needs-user` event, if it is after
//     the watermark and a user answer exists in its answer window (see
//     answerFor). The seat may be the same as before.
//
// History, not current labels, decides: needs-user may be added, answered
// and removed between two polls.
//
// Ordering rules:
//   - Event ids and comment ids are different number spaces. Each has its own
//     watermark (EventSeenID, HandoffSeenID); they are never compared with
//     each other. Across the two, order is by GitHub created_at only.
//   - This host's clock is never compared with GitHub times (#19 lesson).
//   - When a round is created from any signal, every comment and event
//     visible now is consumed (both watermarks), and SignalCut records the
//     newest GitHub created_at seen. A comment or event that becomes visible
//     later (API lag) but was created at or before SignalCut is consumed too.
//
// A user answer is a comment without an agent marker (see IsAgentComment).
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
func (o *Orchestrator) consumeAll(e *store.Entry, s signals) { o.consume(e, s, true) }

// consume: eventsOK=false when the events list could not be read (first
// dispatch only); then the event watermark stays unset and the baseline
// pass sets it on a later poll.
func (o *Orchestrator) consume(e *store.Entry, s signals, eventsOK bool) {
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
	if h := horizon(s); h.After(e.SignalCut) {
		e.SignalCut = h
	}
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
func (o *Orchestrator) baselineEvents(e *store.Entry, evs []ghclient.Event) {
	if m := maxEventID(evs); m > e.EventSeenID {
		e.EventSeenID = m
	}
	e.EventMarked = e.Generation + 1
	// Comments older than this floor are never answers to a later needs-user
	// removal (SignalCut itself is left alone, see above). If the issue is on
	// hold right now (last needs-user event is an add), the floor is that add,
	// so an answer already posted during this hold still counts.
	floor := horizon(signals{events: evs})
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
		o.baselineEvents(e, evs)
	}
}

// trigger is the signal chosen to open the next round.
type trigger struct {
	via       string // handoff | label | resume
	commentID int64  // handoff comment
	eventID   int64  // label / needs-user removal event
	answerID  int64  // resume: the user answer comment
	to        string // role label
	at        time.Time
}

// Wait reasons added by #24.
const (
	waitNoAnswer = "needs-user 해제 전 사용자 답변 없음"
)

// pick chooses at most one trigger. Preference when several are due (they
// all lead to the issue's single role label, and all are consumed anyway):
// v2 handoff comment (keeps #19 ids) > role label event > needs-user resume.
func (o *Orchestrator) pick(e *store.Entry, iss ghclient.Issue, d Decision, s signals) (trigger, string) {
	cut := e.SignalCut
	fresh := func(t time.Time) bool { return cut.IsZero() || t.After(cut) }
	role := o.roleLabel(iss.Labels)
	routed := d.Reason == "" && role != ""

	h, okH := latestHandoff(e, s.comments, fresh)
	if okH && routed && LabelEq(role, h.To) {
		return trigger{via: "handoff", commentID: h.CommentID, to: h.To, at: h.CreatedAt}, ""
	}

	var label, unl *ghclient.Event
	var answer int64
	noAnswer, roleEvent := false, false
	if o.Events != nil {
		for i := range s.events {
			ev := &s.events[i]
			if ev.ID <= e.EventSeenID || !fresh(ev.CreatedAt) {
				continue
			}
			if ev.Event == "labeled" {
				_, isRole := lookupLabel(o.Cfg.RoleLabelSeats, ev.Label)
				roleEvent = roleEvent || isRole
			}
			if ev.Event == "labeled" && routed && LabelEq(ev.Label, role) && d.Seat != e.Seat {
				if label == nil || ev.ID > label.ID {
					label = ev
				}
			}
		}
		if label != nil {
			return trigger{via: "label", eventID: label.ID, to: role, at: label.CreatedAt}, ""
		}
		// needs-user: only the most recent removal counts (event id, same id
		// space). If that hold was released without an answer, wait.
		var last *ghclient.Event
		for i := range s.events {
			ev := &s.events[i]
			if ev.Event == "unlabeled" && LabelEq(ev.Label, HoldLabel) && (last == nil || ev.ID > last.ID) {
				last = ev
			}
		}
		if last != nil && last.ID > e.EventSeenID && fresh(last.CreatedAt) {
			if a := answerFor(e, s, *last); a != 0 {
				unl, answer = last, a
			} else {
				noAnswer = true
			}
		}
		if unl != nil && routed {
			return trigger{via: "resume", eventID: unl.ID, answerID: answer, to: role, at: unl.CreatedAt}, ""
		}
	}

	switch {
	case (okH || unl != nil || roleEvent) && d.Reason != "":
		return trigger{}, waitUnrouted + "(" + d.Reason + ")"
	case okH:
		return trigger{}, fmt.Sprintf("%s(인계 %s, 라벨 %s)", waitMismatch, h.To, dash(role))
	case unl != nil:
		return trigger{}, waitUnrouted + "(역할 라벨 1개 필요)"
	case noAnswer:
		return trigger{}, waitNoAnswer + "(답 댓글을 달고 needs-user를 다시 붙였다 떼면 재개)"
	case e.BaselineSkipped > 0:
		return trigger{}, fmt.Sprintf("%s(도입 전 인계 댓글 %d는 기준선으로 소비됨 — 필요하면 redispatch)", waitNoHand, e.BaselineSkipped)
	}
	return trigger{}, waitNoHand
}

// answerFor returns the newest user answer for the latest needs-user
// removal unl: a comment without an agent marker, created inside the answer
// window and at or before the removal (GitHub created_at only).
//
// Floor F = the later of SignalCut (comments seen when the current round was
// made are used up) and AnswerFloor (event baseline of an entry from before
// #24). The window starts at
//   - the latest needs-user removal after F and before unl, exclusive (so an
//     answer to an earlier hold counts only if posted after that hold was
//     released, e.g. "removed without answer → answer → add → remove");
//   - otherwise the first needs-user add at or after F, inclusive (comments
//     made before the hold are not answers);
//   - otherwise F itself (exclusive). Without any floor and add: no answer.
func answerFor(e *store.Entry, s signals, unl ghclient.Event) int64 {
	floor := e.SignalCut
	if e.AnswerFloor.After(floor) {
		floor = e.AnswerFloor
	}
	var prev, add *ghclient.Event
	for i := range s.events {
		ev := &s.events[i]
		if ev.ID >= unl.ID || !LabelEq(ev.Label, HoldLabel) || ev.CreatedAt.Before(floor) {
			continue
		}
		if ev.Event == "unlabeled" && ev.CreatedAt.After(floor) && (prev == nil || ev.ID > prev.ID) {
			prev = ev
		}
		if ev.Event == "labeled" && (add == nil || ev.ID < add.ID) {
			add = ev
		}
	}
	start, inclusive := floor, false
	switch {
	case prev != nil:
		start = prev.CreatedAt
	case add != nil:
		start, inclusive = add.CreatedAt, true
	case floor.IsZero():
		return 0
	}
	var best int64
	for _, c := range s.comments {
		in := c.CreatedAt.After(start) || (inclusive && c.CreatedAt.Equal(start))
		if !in || c.CreatedAt.After(unl.CreatedAt) || IsAgentComment(c.Body) {
			continue
		}
		if c.ID > best {
			best = c.ID
		}
	}
	return best
}
