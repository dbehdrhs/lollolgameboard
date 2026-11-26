package core

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"testing"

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
// It returns the id of the last labeled role (agent:*) event (0 if none).
func (h *h24) relabel(n int, labels ...string) int64 {
	before := h.labelsOf(n)
	h.setIssue(n, labels...)
	h.mu.Lock()
	start := h.nextEv
	h.mu.Unlock()
	h.recordDiff(n, before, labels)
	var last int64
	h.gh.mu.Lock()
	for _, ev := range h.gh.events[n] {
		if ev.ID > start && ev.Event == "labeled" && strings.HasPrefix(ev.Label, "agent:") {
			last = ev.ID
		}
	}
	h.gh.mu.Unlock()
	return last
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

// 1) Labels only: Dev → Reviewer → Dev = 3 distinct rows in order.
func TestLabelsOnlyDevReviewerDev(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(70, "agent:dev")
	h.finish(id1)
	if l := h.labelsOf(70); !hasLabel(l, "progress") || hasLabel(l, "READY") {
		t.Fatalf("labels after claim %v", l)
	}
	ev2 := h.relabel(70, "agent:reviewer", "READY") // person: role swap + READY
	h.run24()
	id2 := EventQitemID("acme", "board", 70, ev2)
	h.finish(id2)
	ev3 := h.relabel(70, "agent:dev", "READY")
	h.run24()
	id3 := EventQitemID("acme", "board", 70, ev3)
	h.finish(id3)
	h.run24()
	h.run24()
	ids := h.rowIDs()
	want := []string{id1, id2, id3}
	if fmt.Sprint(ids) != fmt.Sprint(want) {
		t.Fatalf("rows %v, want %v", ids, want)
	}
	for i, dest := range []string{seatDev, seatRev, seatDev} {
		if h.rig.rows[ids[i]].Dest != dest {
			t.Fatalf("row %d dest %s", i+1, h.rig.rows[ids[i]].Dest)
		}
	}
	e := h.entry(70)
	if len(e.Rounds) != 3 || e.Rounds[1].Via != "label" || e.Rounds[1].EventID != ev2 || e.Rounds[2].PrevSeat != seatRev {
		t.Fatalf("rounds %+v", e.Rounds)
	}
	if !strings.Contains(h.rig.rows[id2].Body, "역할 라벨 변경") {
		t.Fatalf("round body:\n%s", h.rig.rows[id2].Body)
	}
}

// 2) needs-user → (held poll) → user answer → removal + role + READY = 1 row, same seat.
func TestNeedsUserResumeSameSeat(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(71, "agent:dev")
	h.rowState(id1, "in-progress")
	h.run24()
	h.say(71, "**[dev]** 질문: 1안과 2안 중 무엇으로 할까요?")
	h.relabel(71, "agent:dev", "progress", "needs-user")
	h.rowState(id1, "done")
	h.run24()
	h.relabel(71, "agent:dev", "READY", "needs-user") // READY back but still held
	h.run24()
	if e := h.entry(71); len(h.rowIDs()) != 1 || e.Wait != waitHeld {
		t.Fatalf("held: rows %v wait %q", h.rowIDs(), e.Wait)
	}
	ans := h.say(71, "1,2 진행")
	h.relabel(71, "agent:dev", "READY")
	unl := h.labeledID(71, "unlabeled", "needs-user")
	h.run24()
	h.run24()
	ids := h.rowIDs()
	want := EventQitemID("acme", "board", 71, unl)
	if len(ids) != 2 || ids[1] != want || h.rig.rows[want].Dest != seatDev {
		t.Fatalf("rows %v, want second %s", ids, want)
	}
	e := h.entry(71)
	r := e.Rounds[len(e.Rounds)-1]
	if r.Via != "resume" || r.PrevSeat != seatDev || r.Seat != seatDev {
		t.Fatalf("round %+v", r)
	}
	if !strings.Contains(h.rig.rows[want].Body, fmt.Sprintf("issuecomment-%d", ans)) {
		t.Fatalf("body lacks the answer link:\n%s", h.rig.rows[want].Body)
	}
	h.finish(want)
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("rows after resume finished: %d", n)
	}
}

// 3) Removal without an answer = 0 rows and a wait reason; agent-marked
// comments after needs-user are not answers.
func TestNeedsUserRemovedWithoutAnswer(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(72, "agent:dev")
	h.rowState(id1, "done")
	h.run24()
	h.relabel(72, "agent:dev", "READY", "needs-user")
	for _, body := range []string{
		"**[PM]** 확인 부탁",
		"[dev] 추가 질문",
		"  **[reviewer]** 메모",
		"본문\n\n<!-- agent-comment -->",
		"**인계** dev → reviewer",
		"x <!-- pm-handoff: 0123456789abcdef -->",
	} {
		h.say(72, body)
	}
	h.relabel(72, "agent:dev", "READY")
	for i := 0; i < 3; i++ {
		h.run24()
	}
	e := h.entry(72)
	if n := h.rig.rowCount(); n != 1 || !strings.HasPrefix(e.Wait, waitNoAnswer) {
		t.Fatalf("rows %d wait %q", n, e.Wait)
	}
	// answering after the removal does not count; re-adding and removing does
	h.say(72, "답: 2안으로")
	h.run24()
	if n := h.rig.rowCount(); n != 1 {
		t.Fatalf("answer after removal resumed: rows %d", n)
	}
	h.relabel(72, "agent:dev", "READY", "needs-user")
	h.say(72, "답: 2안으로 진행")
	h.relabel(72, "agent:dev", "READY")
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("re-add/answer/remove: rows %d wait %q", n, h.entry(72).Wait)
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
	} {
		if got := IsAgentComment(body); got != want {
			t.Errorf("IsAgentComment(%q) = %v, want %v", body, got, want)
		}
	}
}

// 4) pm handoff (comment, then label) = 1 row; also with a poll in between
// where only the comment is visible (label step not done yet).
func TestPmHandoffWithEventsOneRow(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(73, "agent:dev")
	h.finish(id1)
	cid := h.comment(73, "agent:reviewer", true)
	h.run24() // comment visible, labels still dev + progress (label step not done)
	if h.rig.rowCount() != 1 {
		t.Fatalf("between: rows %v", h.rowIDs())
	}
	h.relabel(73, "agent:reviewer", "READY")
	h.run24()
	want := HandoffQitemID("acme", "board", 73, cid)
	h.finish(want)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != want {
		t.Fatalf("rows %v", ids)
	}
}

// 5) Label visible before the comment (comment lags one poll) = 1 row.
func TestLabelBeforeCommentOneRow(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(74, "agent:dev")
	h.finish(id1)
	cid, ev := h.pmHandoff(74, "agent:reviewer")
	h.gh.hiddenComments[cid] = true
	h.run24()
	want := EventQitemID("acme", "board", 74, ev)
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != want {
		t.Fatalf("label round: %v", ids)
	}
	delete(h.gh.hiddenComments, cid) // comment appears on the next poll
	h.run24()
	h.finish(want) // even after the reviewer finishes, the late comment is consumed
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 {
		t.Fatalf("late comment made another round: %v wait %q", ids, h.entry(74).Wait)
	}
	if h.rig.rows[HandoffQitemID("acme", "board", 74, cid)] != nil {
		t.Fatal("duplicate -h row")
	}
}

// 6) Simultaneous (both visible) = 1 row (-h id kept); and the reverse lag:
// comment visible first, label event late = 1 row.
func TestSimultaneousAndLateEventOneRow(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(75, "agent:dev")
	h.finish(id1)
	cid, _ := h.pmHandoff(75, "agent:reviewer")
	h.run24()
	id2 := HandoffQitemID("acme", "board", 75, cid)
	h.finish(id2)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != id2 {
		t.Fatalf("simultaneous: %v", ids)
	}
	// reverse lag: the label event becomes visible one poll later
	cid3, ev3 := h.pmHandoff(75, "agent:dev")
	h.gh.hiddenEvents[ev3] = true
	h.run24()
	id3 := HandoffQitemID("acme", "board", 75, cid3)
	delete(h.gh.hiddenEvents, ev3)
	h.finish(id3)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 3 || ids[2] != id3 {
		t.Fatalf("late event: %v wait %q", ids, h.entry(75).Wait)
	}
}

// 7) Label change while the row is in progress: 0 until terminal, then 1.
func TestLabelChangeWhileRunning(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(76, "agent:dev")
	h.rowState(id1, "in-progress")
	h.run24()
	ev := h.relabel(76, "agent:reviewer", "READY")
	for i := 0; i < 2; i++ {
		h.run24()
	}
	if e := h.entry(76); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitRunning) {
		t.Fatalf("running: rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.rowState(id1, "done")
	h.run24()
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != EventQitemID("acme", "board", 76, ev) {
		t.Fatalf("after done: %v", ids)
	}
}

// 8) Restart and lost create response reuse the same -e id (0 duplicates);
// a crash before the send is retried with the same id.
func TestLabelRoundRecoveryNoDuplicate(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(77, "agent:dev")
	h.finish(id1)
	ev := h.relabel(77, "agent:reviewer", "READY")
	h.rig.loseAfterCommit = 1
	h.run24()
	h.run24() // fresh Orchestrator each run = restart
	h.run24()
	want := EventQitemID("acme", "board", 77, ev)
	if n := h.rig.rowCount(); n != 2 || h.rig.rows[want] == nil {
		t.Fatalf("rows %v", h.rowIDs())
	}
	if e := h.entry(77); e.State != store.Dispatched || e.QitemID != want || e.EventSeenID < ev {
		t.Fatalf("entry %+v", e)
	}
	h.finish(want)
	ev2 := h.relabel(77, "agent:dev", "READY")
	h.rig.dropBeforeCommit = 10
	h.cfg.MaxAttempts = 1
	h.run24()
	h.rig.dropBeforeCommit = 0
	want2 := EventQitemID("acme", "board", 77, ev2)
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

// 9) Baseline: state written by the #19 binary (no event watermark). Old
// label changes, an answered needs-user removal and a role change that the
// old binary ignored are all consumed on the first poll: 0 creates. A row
// that is still running at the upgrade keeps later label changes valid
// (eager baseline), and later signals work.
func TestEventBaselineOnUpgrade(t *testing.T) {
	h := newH24(t)
	// old binary (no Events): two issues dispatched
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
	// history the old binary ignores on #78: needs-user answered and removed,
	// then a role change to reviewer, READY present
	h.relabel(78, "READY", "agent:dev", "needs-user")
	h.say(78, "답변")
	h.relabel(78, "READY", "agent:reviewer")
	old()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("old binary created rows: %v", h.rowIDs())
	}
	st := h.state()
	for _, e := range st.Issues {
		if e.EventMarked != 0 || e.EventSeenID != 0 {
			t.Fatalf("old state has event marks: %+v", e)
		}
	}
	// upgrade
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("baseline replayed history: rows %v", h.rowIDs())
	}
	if e := h.entry(78); !eventsMarked(e) || e.EventSeenID == 0 {
		t.Fatalf("not baselined: %+v", e)
	}
	if e := h.entry(79); !eventsMarked(e) {
		t.Fatalf("running entry not baselined eagerly: %+v", e)
	}
	// after the upgrade: #79 (still running) gets a label change → after done, 1
	ev := h.relabel(79, "agent:reviewer", "READY")
	h.run24()
	h.rowState(b, "done")
	h.run24()
	if h.rig.rows[EventQitemID("acme", "board", 79, ev)] == nil || h.rig.rowCount() != 3 {
		t.Fatalf("post-upgrade label change: %v", h.rowIDs())
	}
	// and #78 (baselined while showing READY + reviewer) moves when a person
	// sets the reviewer label again
	h.relabel(78, "READY")
	ev78 := h.relabel(78, "READY", "agent:reviewer")
	h.run24()
	if h.rig.rows[EventQitemID("acme", "board", 78, ev78)] == nil {
		t.Fatalf("post-upgrade #78: %v", h.rowIDs())
	}
}

// 10) needs-user added, answered and removed between two polls = 1 row.
func TestNeedsUserCycleBetweenPolls(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(80, "agent:dev")
	h.finish(id1)
	h.relabel(80, "agent:dev", "progress", "needs-user")
	h.say(80, "[dev] 질문")
	h.say(80, "사용자 답")
	h.relabel(80, "agent:dev", "READY")
	h.run24()
	h.run24()
	unl := h.labeledID(80, "unlabeled", "needs-user")
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != EventQitemID("acme", "board", 80, unl) {
		t.Fatalf("rows %v wait %q", ids, h.entry(80).Wait)
	}
}

// 11) A failing events page (or comments page): 0 this poll, 1 next poll.
func TestPartialFetchFailureRetriesNextPoll(t *testing.T) {
	for _, which := range []string{"events", "comments"} {
		t.Run(which, func(t *testing.T) {
			h := newH24(t)
			id1 := h.startIssue(81, "agent:dev")
			h.finish(id1)
			ev := h.relabel(81, "agent:reviewer", "READY")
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
			if ids := h.rowIDs(); len(ids) != 2 || ids[1] != EventQitemID("acme", "board", 81, ev) {
				t.Fatalf("next poll: %v", ids)
			}
		})
	}
}

// Manual redispatch consumes label events too: no extra label round after it.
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
	h.finish(id2)
	h.run24()
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != id2 {
		t.Fatalf("rows %v", ids)
	}
}

// Re-adding the same role label (same seat as the finished round) is not a
// handoff; label events before the first dispatch are consumed by it.
func TestSameSeatLabelIsNotARound(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(83, "agent:dev")
	h.finish(id1)
	h.relabel(83, "READY")
	h.relabel(83, "READY", "agent:dev")
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 1 || h.entry(83).Wait != waitNoHand {
		t.Fatalf("rows %d wait %q", n, h.entry(83).Wait)
	}
}

// The #19 four-round trip still yields exactly the same -h rows when label
// events are also visible (pm handoff = comment + label events).
func TestFourRoundTripWithEventsSameIDs(t *testing.T) {
	h := newH24(t)
	id := h.startIssue(84, "agent:dev")
	want := []string{id}
	for _, to := range []string{"agent:reviewer", "agent:dev", "agent:reviewer"} {
		h.rowState(id, "in-progress")
		h.run24()
		cid, _ := h.pmHandoff(84, to) // handoff while the row still runs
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

// Two role labels after a label change: unrouted wait, then fixed → 1 row.
func TestLabelRoundUnroutedWaits(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(85, "agent:dev")
	h.finish(id1)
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

// Review of #24 (R2 #1): only the most recent removal counts. An answered
// hold followed by a re-added hold released without an answer = 0.
func TestResumeOnlyLatestRemoval(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(86, "agent:dev")
	h.finish(id1)
	h.relabel(86, "agent:dev", "needs-user")
	h.say(86, "답: 1안")
	h.relabel(86, "agent:dev")
	h.relabel(86, "agent:dev", "needs-user")
	h.say(86, "**[dev]** 추가 질문: A/B?")
	h.relabel(86, "agent:dev", "READY")
	h.run24()
	h.run24()
	if e := h.entry(86); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitNoAnswer) {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
}

// Review of #24 (R2 #2): following the status text — removed without an
// answer, then answer, re-add, remove — resumes once.
func TestResumeAnswerBeforeReAdd(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(87, "agent:dev")
	h.finish(id1)
	h.relabel(87, "agent:dev", "needs-user")
	h.relabel(87, "agent:dev", "READY")
	h.run24()
	if e := h.entry(87); !strings.Contains(e.Wait, "답 댓글을 달고 needs-user를 다시 붙였다 떼면") {
		t.Fatalf("wait %q", e.Wait)
	}
	h.say(87, "답: 2안으로 진행")
	h.relabel(87, "agent:dev", "READY", "needs-user")
	h.relabel(87, "agent:dev", "READY")
	h.run24()
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("rows %d wait %q", n, h.entry(87).Wait)
	}
}

// Review of #24 (R3): the real #21 agent comment (no marker, bold role word)
// is not an answer; a user comment made before the hold is not either.
func TestResumeIgnoresRealAgentLineAndOldComments(t *testing.T) {
	h := newH24(t)
	id1 := h.startIssue(88, "agent:reviewer")
	h.finish(id1)
	h.say(88, "사용자 메모(보류 전)")
	h.relabel(88, "needs-user", "READY")
	h.say(88, "**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**\n\n판정: 통과.")
	h.relabel(88, "agent:reviewer", "READY")
	h.run24()
	h.run24()
	if e := h.entry(88); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitNoAnswer) {
		t.Fatalf("rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	for _, line := range []string{"**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**", "**dev 추가 (리뷰어 참고)", "**PM 정리**", "**[커밋 기록]**"} {
		if !IsAgentComment(line) {
			t.Errorf("not agent: %q", line)
		}
	}
	if IsAgentComment("**답**: 1안") {
		t.Error("bold user answer treated as agent")
	}
}

// Entry from before #24 that is on hold at the upgrade, with label events
// after the hold and an answer already posted: removing needs-user after the
// upgrade resumes; a comment older than the hold does not count.
func TestResumeLegacyHoldAcrossUpgrade(t *testing.T) {
	h := newH24(t)
	h.setIssue(89)
	h.relabel(89, "READY", "agent:dev")
	if _, err := h.orchR(false).RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	h.rowState(QitemID("acme", "board", 89, 0), "done")
	h.say(89, "오래된 사람 댓글")
	h.relabel(89, "READY", "agent:dev", "needs-user")
	h.say(89, "사용자 답")
	h.relabel(89, "READY", "agent:dev", "needs-user", "P1") // a later label event
	h.run24()                                               // upgrade: baseline while held
	h.relabel(89, "READY", "agent:dev", "P1")
	h.run24()
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("rows %d wait %q", n, h.entry(89).Wait)
	}
	// same flow without the answer: 0
	h2 := newH24(t)
	h2.setIssue(90)
	h2.relabel(90, "READY", "agent:dev")
	if _, err := h2.orchR(false).RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	h2.rowState(QitemID("acme", "board", 90, 0), "done")
	h2.say(90, "오래된 사람 댓글")
	h2.relabel(90, "READY", "agent:dev", "needs-user")
	h2.run24()
	h2.relabel(90, "READY", "agent:dev")
	h2.run24()
	if n := h2.rig.rowCount(); n != 1 {
		t.Fatalf("no answer: rows %d", n)
	}
}

// Review of #24 (5): an events failure does not block a new issue's first
// dispatch; the event baseline is taken on a later poll.
func TestFirstDispatchNotBlockedByEvents(t *testing.T) {
	h := newH24(t)
	h.setIssue(91)
	h.relabel(91, "READY", "agent:dev")
	h.gh.eventFailNext = 1
	h.run24()
	e := h.entry(91)
	if h.rig.rowCount() != 1 || eventsMarked(e) {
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
