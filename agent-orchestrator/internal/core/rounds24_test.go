package core

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// Issue #24: label-only rounds and needs-user resume, with a fake GitHub that
// also serves issue events. Event ids start at 100 and comment ids at 7000,
// so any size comparison across the two id spaces would show up as a bug.

type h24 struct {
	*roundHarness
	nextEv int64
}

func newH24(t *testing.T) *h24 {
	h := &h24{roundHarness: newRoundHarness(t), nextEv: 100}
	h.gh.events = map[int][]ghclient.Event{}
	h.gh.hiddenComments = map[int64]bool{}
	h.gh.hiddenEvents = map[int64]bool{}
	h.labels.onChange = h.recordDiff
	return h
}

func (h *h24) orch24(withLabels bool) *Orchestrator {
	o := h.orchR(withLabels)
	o.Events = h.gh
	o.Issues = h.gh
	o.SignalGrace = 5 * time.Second // test clock: 1s per step
	return o
}

func (h *h24) run24() Report {
	h.t.Helper()
	rep, err := h.orch24(true).RunOnce(context.Background(), false)
	if err != nil {
		h.t.Fatalf("RunOnce: %v", err)
	}
	return rep
}

// event appends one label event at the next (GitHub) time and returns its id.
func (h *h24) event(n int, kind, label string) int64 {
	h.mu.Lock()
	h.nextEv++
	id := h.nextEv
	h.mu.Unlock()
	ev := ghclient.Event{ID: id, Event: kind, Label: label, CreatedAt: h.now()}
	h.gh.mu.Lock()
	h.gh.events[n] = append(h.gh.events[n], ev)
	h.gh.mu.Unlock()
	return id
}

// recordDiff writes labeled/unlabeled events for a label change.
func (h *h24) recordDiff(n int, before, after []string) {
	for _, l := range before {
		if !hasLabel(after, l) {
			h.event(n, "unlabeled", l)
		}
	}
	for _, l := range after {
		if !hasLabel(before, l) {
			h.event(n, "labeled", l)
		}
	}
}

// relabel is a person editing labels on the GitHub page (events recorded).
// It returns the id of the newest event it made (0 if nothing changed).
func (h *h24) relabel(n int, labels ...string) int64 {
	before := h.labelsOf(n)
	h.setIssue(n, labels...)
	h.mu.Lock()
	start := h.nextEv
	h.mu.Unlock()
	h.recordDiff(n, before, labels)
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.nextEv == start {
		return 0
	}
	return h.nextEv
}

// labeledID returns the id of the newest labeled event of label.
func (h *h24) labeledID(n int, kind, label string) int64 {
	h.gh.mu.Lock()
	defer h.gh.mu.Unlock()
	var id int64
	for _, ev := range h.gh.events[n] {
		if ev.Event == kind && LabelEq(ev.Label, label) {
			id = ev.ID
		}
	}
	return id
}

// later lets time pass on the shared clock (beyond the 5s grace).
func (h *h24) later() {
	for i := 0; i < 10; i++ {
		h.now()
	}
}

// doneNoClaim: the row finishes without a claim swap (no write token and no
// pm start, as in production today): READY stays on the issue.
func (h *h24) doneNoClaim(id string) {
	h.rowState(id, "done")
	h.run24()
}

func (h *h24) say(n int, body string) int64 {
	h.mu.Lock()
	h.nextID++
	id := h.nextID
	h.mu.Unlock()
	c := ghclient.Comment{ID: id, Body: body, CreatedAt: h.now()}
	h.gh.mu.Lock()
	h.gh.comments[n] = append(h.gh.comments[n], c)
	h.gh.mu.Unlock()
	return id
}

// pmHandoff mimics `bin/pm handoff`: v2 comment first, then the role label
// swap and progress → READY (both recorded as events).
func (h *h24) pmHandoff(n int, to string) (commentID, eventID int64) {
	commentID = h.comment(n, to, true)
	var next []string
	for _, l := range h.labelsOf(n) {
		if !strings.HasPrefix(l, "agent:") && l != "progress" && l != "READY" {
			next = append(next, l)
		}
	}
	eventID = h.relabel(n, append(next, to, "READY")...)
	return commentID, eventID
}

// startIssue: a new READY issue for a role, dispatched as round 1.
func (h *h24) startIssue(n int, role string) string {
	h.setIssue(n)
	h.relabel(n, "READY", role)
	h.run24()
	id := QitemID("acme", "board", n, 0)
	if h.rig.rows[id] == nil {
		h.t.Fatalf("round 1 not created for #%d: %v", n, h.rowIDs())
	}
	return id
}

// finish: the seat claims (READY → progress by the orchestrator) and finishes.
func (h *h24) finish(id string) {
	h.rowState(id, "in-progress")
	h.run24()
	h.rowState(id, "done")
	h.run24()
}

func (h *h24) rowsFor(n int) []string {
	var out []string
	suffix := fmt.Sprintf("-%d", n)
	for _, id := range h.rowIDs() {
		if strings.Contains(id, suffix) {
			out = append(out, id)
		}
	}
	return out
}

func ev(n int, id int64) string { return EventQitemID("acme", "board", n, id) }

// Labels only: Dev → Reviewer → Dev = 3 distinct rows in order.
func TestLabelsOnlyDevReviewerDev(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(70, "agent:dev")
	h.finish(id1)
	if l := h.labelsOf(70); !hasLabel(l, "progress") || hasLabel(l, "READY") {
		t.Fatalf("labels after claim %v", l)
	}
	h.later()
	id2 := ev(70, h.relabel(70, "agent:reviewer", "READY"))
	h.run24()
	h.finish(id2)
	h.later()
	id3 := ev(70, h.relabel(70, "agent:dev", "READY"))
	h.run24()
	h.finish(id3)
	h.run24()
	h.run24()
	ids := h.rowIDs()
	if fmt.Sprint(ids) != fmt.Sprint([]string{id1, id2, id3}) {
		t.Fatalf("rows %v", ids)
	}
	for i, dest := range []string{seatDev, seatRev, seatDev} {
		if h.rig.rows[ids[i]].Dest != dest {
			t.Fatalf("row %d dest %s", i+1, h.rig.rows[ids[i]].Dest)
		}
	}
	if e := h.entry(70); len(e.Rounds) != 3 || e.Rounds[1].Via != "label" || e.Rounds[2].PrevSeat != seatRev {
		t.Fatalf("rounds %+v", e.Rounds)
	}
}

// The exact #22 sequence: remove needs-user, add agent:pm (1s later), comment
// (2s later). Labels kept READY. = 1 PM round. A poll that lands inside the
// burst still gives 1 (the rest is within the grace).
func TestIssue22Sequence(t *testing.T) {
	for _, pollInside := range []bool{false, true} {
		t.Run(fmt.Sprintf("pollInsideBurst=%v", pollInside), func(t *testing.T) {
			h := newH24(t)
			id1 := h.startIssue(92, "agent:dev")
			h.relabel(92, "READY", "agent:dev", "P1", "needs-user")
			h.say(92, "**[dev]** 질문")
			h.relabel(92, "READY", "P1", "needs-user") // agent removed its role while waiting
			h.doneNoClaim(id1)
			h.later()
			h.relabel(92, "READY", "P1")             // 09:39:50 needs-user removed
			h.relabel(92, "READY", "P1", "agent:pm") // 09:39:51 agent:pm added
			if pollInside {
				h.run24()
			}
			h.say(92, "PM이 정리해 주세요") // 09:39:52 comment
			h.run24()
			h.run24()
			ids := h.rowIDs()
			if len(ids) != 2 || h.rig.rows[ids[1]].Dest != "pm-lead@lollolfc" {
				t.Fatalf("rows %v wait %q", ids, h.entry(92).Wait)
			}
			h.doneNoClaim(ids[1]) // finished without claim: READY still there
			h.run24()
			if n := h.rig.rowCount(); n != 2 {
				t.Fatalf("repeat round: %v", h.rowIDs())
			}
		})
	}
}

// Removal without an answer + role + READY = 1 (the person decided).
// Same seat allowed.
func TestNeedsUserRemovedWithoutAnswerAssigns(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(72, "agent:dev")
	h.relabel(72, "agent:dev", "READY", "needs-user")
	h.say(72, "**[dev]** 확인 부탁")
	h.doneNoClaim(id1)
	h.run24()
	if e := h.entry(72); h.rig.rowCount() != 1 || e.Wait != waitHeld {
		t.Fatalf("held: rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.later()
	last := h.relabel(72, "agent:dev", "READY")
	h.run24()
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != ev(72, last) || h.rig.rows[ids[1]].Dest != seatDev {
		t.Fatalf("rows %v", ids)
	}
}

// needs-user add, answer and remove all between two polls = 1.
func TestNeedsUserCycleBetweenPolls(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(80, "agent:dev")
	h.finish(id1)
	h.later()
	h.relabel(80, "agent:dev", "progress", "needs-user")
	h.say(80, "[dev] 질문")
	h.say(80, "사용자 답")
	last := h.relabel(80, "agent:dev", "READY")
	h.run24()
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != ev(80, last) {
		t.Fatalf("rows %v wait %q", ids, h.entry(80).Wait)
	}
}

// Re-adding the same role label (same seat) is a round now.
func TestSameSeatLabelMakesRound(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(83, "agent:dev")
	h.finish(id1)
	h.later()
	h.relabel(83, "READY")
	h.run24() // no role label: unrouted wait, nothing created
	if e := h.entry(83); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitUnrouted) {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	last := h.relabel(83, "READY", "agent:dev")
	h.run24()
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != ev(83, last) || h.rig.rows[ids[1]].Dest != seatDev {
		t.Fatalf("rows %v", ids)
	}
}

// v4: comments never trigger (agent or person, marked or not); a priority
// label change does not either. Only explicit label decisions do.
func TestCommentsAndOtherLabelsNeverTrigger(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(88, "agent:reviewer")
	h.doneNoClaim(id1)
	h.later()
	for _, b := range []string{"**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**", "**[PM]** 메모", "작업 완료(표식 없음)", "사람 댓글: 한 번 더"} {
		h.say(88, b)
	}
	h.relabel(88, "agent:reviewer", "READY", "P1")
	h.relabel(88, "agent:reviewer", "READY")
	for i := 0; i < 3; i++ {
		h.run24()
	}
	if e := h.entry(88); h.rig.rowCount() != 1 || e.Wait != waitNoHand {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	// an explicit decision (role label for the same seat again) does
	h.relabel(88, "READY")
	last := h.relabel(88, "READY", "agent:reviewer")
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != ev(88, last) {
		t.Fatalf("rows %v", ids)
	}
}

// v4 review V4 #1: the operator cancels the row to stop; an agent's
// interim comment must not restart it. Removing READY also stops.
func TestCancelWithCommentDoesNotRestart(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(99, "agent:dev")
	h.rowState(id1, "in-progress")
	h.run24()
	h.later()
	h.say(99, "중간 보고: 테스트 중")
	h.rowState(id1, "canceled")
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 1 {
		t.Fatalf("restarted after cancel: %v", h.rowIDs())
	}
}

// v4 review V2 #3: READY first (poll), the role 10s later. READY alone is
// confirmed on the next poll, so the dev seat is not assigned by mistake.
// READY alone for the same seat still works (one poll later).
func TestReadyOnlyWaitsOnePoll(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(100, "agent:dev")
	h.finish(id1) // READY → progress
	h.later()
	h.relabel(100, "agent:dev")
	h.run24()
	h.relabel(100, "agent:dev", "READY")
	h.run24() // READY only: wait
	if e := h.entry(100); h.rig.rowCount() != 1 || e.Wait != waitReadyOnly {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	last := h.relabel(100, "agent:reviewer", "READY")
	h.run24()
	h.run24()
	ids := h.rowIDs()
	if len(ids) != 2 || ids[1] != ev(100, last) || h.rig.rows[ids[1]].Dest != seatRev {
		t.Fatalf("rows %v", ids)
	}
	// same seat by READY alone: one poll later
	h.finish(ids[1])
	h.later()
	h.relabel(100, "agent:reviewer")
	h.run24()
	h.relabel(100, "agent:reviewer", "READY")
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("READY-only created at once: %v", h.rowIDs())
	}
	h.run24()
	if n := h.rig.rowCount(); n != 3 {
		t.Fatalf("READY-only not confirmed: %v wait %q", h.rowIDs(), h.entry(100).Wait)
	}
}

// v4 review V2 #1/#2: reviewer → (poll makes the reviewer round) → pm soon
// after. The pm decision is not swallowed by the grace.
func TestSecondDecisionNotSwallowed(t *testing.T) {
	for _, end := range []string{"done", "canceled"} {
		t.Run(end, func(t *testing.T) {
			h := newH24(t)
			id1 := h.startIssue(101, "agent:dev")
			h.finish(id1)
			h.later()
			h.relabel(101, "agent:reviewer", "READY")
			h.run24()
			id2 := h.rowIDs()[1]
			h.relabel(101, "agent:pm", "READY") // a few seconds later
			h.rowState(id2, end)
			h.run24()
			h.run24()
			ids := h.rowIDs()
			if len(ids) != 3 || h.rig.rows[ids[2]].Dest != "pm-lead@lollolfc" {
				t.Fatalf("rows %v wait %q", ids, h.entry(101).Wait)
			}
		})
	}
}

// v4 review V3 #2: the list still shows the old role, the events and GET
// show the new one → the new role (confirmed by GET), no old-seat round.
func TestListRaceUsesConfirmedLabels(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(102, "agent:dev")
	h.doneNoClaim(id1)
	h.later()
	h.gh.staleList = map[int][]string{102: {"agent:dev", "READY"}}
	h.relabel(102, "agent:reviewer", "READY")
	h.run24()
	h.gh.staleList = nil
	h.run24()
	ids := h.rowIDs()
	if len(ids) != 2 || h.rig.rows[ids[1]].Dest != seatRev {
		t.Fatalf("rows %v", ids)
	}
}

// v4 review V3 #3/#4: a poll lands between the v2 comment and the label
// change of pm handoff (or the label step failed and is redone later):
// wait, then the reviewer round; no extra dev round.
func TestHandoffMismatchWaits(t *testing.T) {
	for _, gap := range []bool{false, true} {
		t.Run(fmt.Sprintf("labelStepLater=%v", gap), func(t *testing.T) {
			h := newH24(t)
			id1 := h.startIssue(103, "agent:dev")
			h.doneNoClaim(id1)
			h.later()
			cid := h.comment(103, "agent:reviewer", true)
			h.run24()
			if e := h.entry(103); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitMismatch) {
				t.Fatalf("mid-handoff: rows %d wait %q", h.rig.rowCount(), e.Wait)
			}
			if gap {
				h.later()
				h.later()
			}
			h.relabel(103, "agent:reviewer", "READY")
			h.run24()
			ids := h.rowIDs()
			if len(ids) != 2 || ids[1] != HandoffQitemID("acme", "board", 103, cid) {
				t.Fatalf("rows %v", ids)
			}
		})
	}
}

// Newest role decision not yet shown by the labels (event ahead of label,
// or two quick role changes): wait for the labels.
func TestLabelSettleWait(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(104, "agent:dev")
	h.doneNoClaim(id1)
	h.later()
	h.relabel(104, "agent:reviewer", "READY")
	h.event(104, "labeled", "agent:pm") // event visible, label not yet
	h.run24()
	if e := h.entry(104); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitLabelSettle) {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.setIssue(104, "agent:pm", "READY")
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || h.rig.rows[ids[1]].Dest != "pm-lead@lollolfc" {
		t.Fatalf("rows %v", ids)
	}
}

func TestIsAgentComment(t *testing.T) {
	for body, want := range map[string]bool{
		"1,2 진행":                                                    false,
		"**[pm]** 소문자도 에이전트":                                        true,
		"\n\n[Reviewer] 대소문자 무시":                                    true,
		"사용자 답 [dev] 가운데는 사람":                                       false,
		"답\n<!-- agent-comment -->":                                 true,
		"<!-- pm-handoff: v2 to=agent:dev key=0123456789abcdef -->": true,
		"**인계**":        true,
		"인계 부탁합니다":      false,
		"\uFEFF[dev] x": true,
		"**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**": true,
		"**dev 추가 (리뷰어 참고)":                           true,
		"**PM 정리**":                                   true,
		"**답**: 1안":                                   false,
	} {
		if got := IsAgentComment(body); got != want {
			t.Errorf("IsAgentComment(%q) = %v, want %v", body, got, want)
		}
	}
}

// Loop guard: after a round is claimed (READY → progress) and the agent
// finishes with marked comments, nothing more is created; and an agent that
// closes its row leaving progress (no READY) gets 0 too.
func TestNoLoopAfterClaim(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(93, "agent:dev")
	h.rowState(id1, "in-progress")
	h.run24() // label sync: READY → progress (events after the cut)
	h.say(93, "**[dev]** 구현 끝")
	h.rowState(id1, "done")
	for i := 0; i < 3; i++ {
		h.run24()
	}
	if n := h.rig.rowCount(); n != 1 {
		t.Fatalf("loop: rows %v", h.rowIDs())
	}
}

// pm handoff (comment, then label) = 1 row; also a poll between the two.
func TestPmHandoffWithEventsOneRow(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(73, "agent:dev")
	h.finish(id1)
	h.later()
	cid := h.comment(73, "agent:reviewer", true)
	h.run24() // comment visible, labels still dev + progress (not READY)
	if h.rig.rowCount() != 1 {
		t.Fatalf("between: rows %v", h.rowIDs())
	}
	h.relabel(73, "agent:reviewer", "READY")
	h.run24()
	want := HandoffQitemID("acme", "board", 73, cid)
	h.doneNoClaim(want)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != want {
		t.Fatalf("rows %v", ids)
	}
}

// Label visible before the comment (comment lags one poll) = 1 row, also
// after the new row finishes with READY still on.
func TestLabelBeforeCommentOneRow(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(74, "agent:dev")
	h.finish(id1)
	h.later()
	cid, last := h.pmHandoff(74, "agent:reviewer")
	h.gh.hiddenComments[cid] = true
	h.run24()
	want := ev(74, last)
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != want {
		t.Fatalf("label round: %v", ids)
	}
	delete(h.gh.hiddenComments, cid)
	h.doneNoClaim(want)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 {
		t.Fatalf("late comment made another round: %v wait %q", ids, h.entry(74).Wait)
	}
}

// Simultaneous = 1 (-h id); comment first and label events late = 1.
func TestSimultaneousAndLateEventOneRow(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(75, "agent:dev")
	h.finish(id1)
	h.later()
	cid, _ := h.pmHandoff(75, "agent:reviewer")
	h.run24()
	id2 := HandoffQitemID("acme", "board", 75, cid)
	h.doneNoClaim(id2)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != id2 {
		t.Fatalf("simultaneous: %v", ids)
	}
	h.later()
	cid3, _ := h.pmHandoff(75, "agent:dev")
	var late []int64
	h.gh.mu.Lock()
	for _, e := range h.gh.events[75] {
		if e.CreatedAt.After(h.gh.comments[75][len(h.gh.comments[75])-1].CreatedAt) {
			late = append(late, e.ID)
		}
	}
	h.gh.mu.Unlock()
	for _, id := range late {
		h.gh.hiddenEvents[id] = true
	}
	h.run24()
	id3 := HandoffQitemID("acme", "board", 75, cid3)
	for _, id := range late {
		delete(h.gh.hiddenEvents, id)
	}
	h.doneNoClaim(id3)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 3 || ids[2] != id3 {
		t.Fatalf("late event: %v wait %q", ids, h.entry(75).Wait)
	}
}

// A v2 handoff naming another role: the current labels win.
func TestHandoffOtherRoleLabelsWin(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(94, "agent:dev")
	h.finish(id1)
	h.later()
	cid := h.comment(94, "agent:reviewer", true)
	h.later()
	h.relabel(94, "agent:pm", "READY")
	h.gh.mu.Lock()
	h.gh.hiddenEvents = map[int64]bool{}
	h.gh.mu.Unlock()
	h.run24()
	ids := h.rowIDs()
	if len(ids) != 2 || h.rig.rows[ids[1]].Dest != "pm-lead@lollolfc" || ids[1] == HandoffQitemID("acme", "board", 94, cid) {
		t.Fatalf("rows %v", ids)
	}
}

// Label change while the row is in progress: 0 until finished, then 1.
// A canceled row also allows the next round.
func TestLabelChangeWhileRunning(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(76, "agent:dev")
	h.rowState(id1, "in-progress")
	h.run24()
	h.later()
	last := h.relabel(76, "agent:reviewer", "READY")
	for i := 0; i < 2; i++ {
		h.run24()
	}
	if e := h.entry(76); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitRunning) {
		t.Fatalf("running: rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.rowState(id1, "canceled")
	h.run24()
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != ev(76, last) {
		t.Fatalf("after canceled: %v", ids)
	}
}

// Restart and lost create response reuse the same -e id; a crash before the
// send is retried with the same id.
func TestLabelRoundRecoveryNoDuplicate(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(77, "agent:dev")
	h.finish(id1)
	h.later()
	want := ev(77, h.relabel(77, "agent:reviewer", "READY"))
	h.rig.loseAfterCommit = 1
	h.run24()
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 2 || h.rig.rows[want] == nil {
		t.Fatalf("rows %v", h.rowIDs())
	}
	if e := h.entry(77); e.State != store.Dispatched || e.QitemID != want {
		t.Fatalf("entry %+v", e)
	}
	h.finish(want)
	h.later()
	want2 := ev(77, h.relabel(77, "agent:dev", "READY"))
	h.rig.dropBeforeCommit = 10
	h.cfg.MaxAttempts = 1
	h.run24()
	h.rig.dropBeforeCommit = 0
	if e := h.entry(77); e.State != store.Failed || e.QitemID != want2 {
		t.Fatalf("expected failed round with fixed id: %+v", e)
	}
	if _, err := h.orch24(false).Retry("77"); err != nil {
		t.Fatal(err)
	}
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 3 || h.entry(77).QitemID != want2 {
		t.Fatalf("rows %v", h.rowIDs())
	}
}

// Upgrade from #19 state: history up to the first poll is consumed (0), and
// later changes count (eager baseline also for a running row).
func TestEventBaselineOnUpgrade(t *testing.T) {
	h := newH24(t)
	old := func() {
		if _, err := h.orchR(false).RunOnce(context.Background(), false); err != nil {
			t.Fatal(err)
		}
	}
	h.setIssue(78)
	h.relabel(78, "READY", "agent:dev")
	h.setIssue(79)
	h.relabel(79, "READY", "agent:dev")
	old()
	a, b := QitemID("acme", "board", 78, 0), QitemID("acme", "board", 79, 0)
	h.rowState(a, "done")
	h.rowState(b, "in-progress")
	old()
	h.relabel(78, "READY", "agent:dev", "needs-user")
	h.say(78, "답변")
	h.relabel(78, "READY", "agent:reviewer")
	old()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("old binary created rows: %v", h.rowIDs())
	}
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("baseline replayed history: rows %v", h.rowIDs())
	}
	if e := h.entry(79); !eventsMarked(e) {
		t.Fatalf("running entry not baselined eagerly: %+v", e)
	}
	h.later()
	last := h.relabel(79, "agent:reviewer", "READY")
	h.run24()
	h.rowState(b, "done")
	h.run24()
	if h.rig.rows[ev(79, last)] == nil || h.rig.rowCount() != 3 {
		t.Fatalf("post-upgrade label change: %v", h.rowIDs())
	}
}

// Upgrade from the fb38f63d state (#24 first version): event watermark and
// answer_floor set, signal_cut zero. The #22-type change after the floor
// gives 1; an issue with nothing new gives 0.
func TestUpgradeFromFirst24State(t *testing.T) {
	h := newH24(t)
	h.setIssue(95)
	h.relabel(95, "READY", "agent:pm")
	h.setIssue(96)
	h.relabel(96, "READY", "agent:dev")
	h.run24()
	h.say(96, "예전 사용자 댓글")
	h.relabel(95, "READY", "agent:pm", "needs-user")
	h.rowState(QitemID("acme", "board", 95, 0), "done")
	h.rowState(QitemID("acme", "board", 96, 0), "done")
	st := h.state()
	for _, n := range []int{95, 96} { // what fb38f63d left: no signal_cut, floor = baseline
		e := st.Issues[Key("acme", "board", n)]
		e.SignalCut = time.Time{}
		e.AnswerFloor = h.now()
	}
	if err := (store.Store{Dir: h.cfg.StateDir}).Save(st); err != nil {
		t.Fatal(err)
	}
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("upgrade replayed: %v", h.rowIDs())
	}
	h.later()
	h.relabel(95, "READY", "agent:pm")
	h.say(95, "PM 진행")
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 3 || len(h.entry(96).Rounds) != 1 {
		t.Fatalf("rows %v", h.rowIDs())
	}
}

// A failing events page (or comments page): 0 this poll, 1 next poll.
func TestPartialFetchFailureRetriesNextPoll(t *testing.T) {
	for _, which := range []string{"events", "comments"} {
		t.Run(which, func(t *testing.T) {
			h := newH24(t)
			id1 := h.startIssue(81, "agent:dev")
			h.finish(id1)
			h.later()
			last := h.relabel(81, "agent:reviewer", "READY")
			if which == "events" {
				h.gh.eventFailNext = 1
			} else {
				h.gh.commentErr = errors.New("github: HTTP 502: comments page 2")
			}
			h.run24()
			if e := h.entry(81); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitCommErr) {
				t.Fatalf("failed poll: rows %d wait %q", h.rig.rowCount(), e.Wait)
			}
			h.gh.commentErr = nil
			h.run24()
			h.run24()
			if ids := h.rowIDs(); len(ids) != 2 || ids[1] != ev(81, last) {
				t.Fatalf("next poll: %v", ids)
			}
		})
	}
}

// Manual redispatch consumes label events too.
func TestRedispatchConsumesLabelEvents(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(82, "agent:dev")
	h.rowState(id1, "done")
	h.relabel(82, "agent:reviewer", "READY")
	if _, err := h.orch24(false).RedispatchCtx(context.Background(), "82"); err != nil {
		t.Fatal(err)
	}
	h.run24()
	id2 := QitemID("acme", "board", 82, 1)
	h.doneNoClaim(id2)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != id2 {
		t.Fatalf("rows %v", ids)
	}
}

// The #19 four-round trip still yields the same -h rows with events visible.
func TestFourRoundTripWithEventsSameIDs(t *testing.T) {
	h := newH24(t)
	id := h.startIssue(84, "agent:dev")
	want := []string{id}
	for _, to := range []string{"agent:reviewer", "agent:dev", "agent:reviewer"} {
		h.rowState(id, "in-progress")
		h.run24()
		h.later()
		cid, _ := h.pmHandoff(84, to)
		h.run24()
		h.rowState(id, "done")
		h.run24()
		h.run24()
		id = HandoffQitemID("acme", "board", 84, cid)
		want = append(want, id)
	}
	h.finish(id)
	h.run24()
	if got := h.rowIDs(); fmt.Sprint(got) != fmt.Sprint(want) {
		t.Fatalf("rows %v, want %v", got, want)
	}
}

// Two role labels: unrouted wait, then fixed → 1 row.
func TestLabelRoundUnroutedWaits(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(85, "agent:dev")
	h.finish(id1)
	h.later()
	h.relabel(85, "READY", "agent:dev", "agent:reviewer")
	h.run24()
	if e := h.entry(85); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitUnrouted) {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.relabel(85, "READY", "agent:reviewer")
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || h.rig.rows[ids[1]].Dest != seatRev {
		t.Fatalf("rows %v", ids)
	}
}

// An events failure does not block a new issue's first dispatch.
func TestFirstDispatchNotBlockedByEvents(t *testing.T) {
	h := newH24(t)
	h.setIssue(91)
	h.relabel(91, "READY", "agent:dev")
	h.gh.eventFailNext = 1
	h.run24()
	if e := h.entry(91); h.rig.rowCount() != 1 || eventsMarked(e) {
		t.Fatalf("rows %d marked %v", h.rig.rowCount(), eventsMarked(e))
	}
	h.run24()
	if e := h.entry(91); !eventsMarked(e) {
		t.Fatal("baseline not taken on the next poll")
	}
	h.finish(QitemID("acme", "board", 91, 0))
	h.run24()
	if n := h.rig.rowCount(); n != 1 {
		t.Fatalf("old label events replayed: rows %d", n)
	}
}

// First dispatch without events, then (before the next poll) the row ends
// and a person changes the label: 1 (the later baseline consumes only up to
// the issue's updated_at of the first poll). Without a change: 0.
func TestFirstDispatchEventsFailThenChange(t *testing.T) {
	for _, change := range []bool{true, false} {
		t.Run(fmt.Sprintf("change=%v", change), func(t *testing.T) {
			h := newH24(t)
			h.setIssue(97)
			h.relabel(97, "READY", "agent:dev")
			h.gh.mu.Lock()
			h.gh.issues["acme/board"][0].UpdatedAt = h.now() // GitHub updated_at after the labels
			h.gh.mu.Unlock()
			h.gh.eventFailNext = 1
			h.run24()
			h.rowState(QitemID("acme", "board", 97, 0), "done")
			h.later()
			if change {
				h.relabel(97, "READY", "agent:reviewer")
			}
			h.run24()
			h.run24()
			want := 1
			if change {
				want = 2
			}
			if n := h.rig.rowCount(); n != want {
				t.Fatalf("rows %v wait %q", h.rowIDs(), h.entry(97).Wait)
			}
		})
	}
}

// A quick next pm handoff (inside the grace after the previous round's
// trigger) is never swallowed: v2 comments use the cut without the grace.
func TestFastHandoffNotSwallowedByGrace(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(98, "agent:dev")
	h.finish(id1)
	h.later()
	h.relabel(98, "agent:reviewer", "READY")
	h.run24()
	id2 := h.rowIDs()[1]
	h.rowState(id2, "done")
	cid, _ := h.pmHandoff(98, "agent:dev") // right away, inside the 5s grace
	h.run24()
	if ids := h.rowIDs(); len(ids) != 3 || ids[2] != HandoffQitemID("acme", "board", 98, cid) {
		t.Fatalf("rows %v wait %q", ids, h.entry(98).Wait)
	}
}

// v4.1 (review V5 #7): needs-user removed (role label kept during the hold),
// a poll, then the role changes 10s later → reviewer only, no old-seat round.
// A removal alone is confirmed on the next poll (#21 flow: one poll later);
// a removal with a role label (#22 flow) assigns at once.
func TestUnholdOnlyWaitsOnePoll(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(105, "agent:dev")
	h.relabel(105, "agent:dev", "READY", "needs-user")
	h.doneNoClaim(id1)
	h.later()
	h.relabel(105, "agent:dev", "READY")
	h.run24()
	if e := h.entry(105); h.rig.rowCount() != 1 || e.Wait != waitUnholdOnly {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.relabel(105, "agent:reviewer", "READY")
	h.run24()
	h.run24()
	ids := h.rowIDs()
	if len(ids) != 2 || h.rig.rows[ids[1]].Dest != seatRev {
		t.Fatalf("rows %v", ids)
	}
	// #21 flow: answer + removal, role unchanged → one poll later
	h.doneNoClaim(ids[1])
	h.later()
	h.relabel(105, "agent:reviewer", "READY", "needs-user")
	h.say(105, "답")
	h.relabel(105, "agent:reviewer", "READY")
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("removal alone created at once: %v", h.rowIDs())
	}
	h.run24()
	if ids := h.rowIDs(); len(ids) != 3 || h.rig.rows[ids[2]].Dest != seatRev {
		t.Fatalf("#21 flow: %v wait %q", ids, h.entry(105).Wait)
	}
}
