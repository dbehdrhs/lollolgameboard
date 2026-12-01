package core

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"
)

// #35 closure notice tests.

func (h *harness) orch35() *Orchestrator {
	o := h.orch()
	o.Closed, o.Issues = h.gh, h.gh
	return o
}

func (h *harness) run35() Report {
	h.t.Helper()
	rep, err := h.orch35().RunOnce(context.Background(), false)
	if err != nil {
		h.t.Fatalf("RunOnce: %v", err)
	}
	return rep
}

// rows sent to the PM seat
func (h *harness) pmRows() []*fakeRow {
	h.rig.mu.Lock()
	defer h.rig.mu.Unlock()
	var out []*fakeRow
	for _, r := range h.rig.rows {
		if r.Dest == "pm-lead@lollolfc" && strings.Contains(r.ID, "-closed") {
			out = append(out, r)
		}
	}
	return out
}

func (h *harness) sendCount() int { h.rig.mu.Lock(); defer h.rig.mu.Unlock(); return len(h.rig.sends) }

// closure times after the test's first poll (closure watching starts at the first poll)
var t35base = time.Now().UTC().Truncate(time.Second).Add(time.Hour)

func t35(min int) time.Time { return t35base.Add(time.Duration(min) * time.Minute) }

func TestClosedIssueNotifiesPMOnceAndSeatOnce(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(5, nil, "agent:dev", "P1"))
	h.run35()
	e := h.entry(5)
	if e.QitemID == "" || h.rig.rowCount() != 1 {
		t.Fatalf("first dispatch missing: %+v rows=%d", e, h.rig.rowCount())
	}
	devRow := e.QitemID

	h.gh.close(5, t35(10), "completed", "owner-gh")
	rep := h.run35()
	pm := h.pmRows()
	if len(pm) != 1 || rep.Closures != 1 {
		t.Fatalf("want 1 PM row and 1 closure, got %d rows, report %d", len(pm), rep.Closures)
	}
	if pm[0].ID != ClosedQitemID("acme", "board", 5, t35(10)) {
		t.Fatalf("PM row id %q", pm[0].ID)
	}
	for _, want := range []string{"issue 5", "닫힘 이유: completed", "닫은 사람: owner-gh", "agent:dev", devRow} {
		if !strings.Contains(pm[0].Body, want) {
			t.Fatalf("PM body lacks %q:\n%s", want, pm[0].Body)
		}
	}
	if h.sendCount() != 1 || !strings.HasPrefix(h.rig.sends[0], "dev-developer@lollolfc|") || !strings.Contains(h.rig.sends[0], devRow) {
		t.Fatalf("seat notice: %v", h.rig.sends)
	}
	if st := h.rig.rows[devRow].State; st != "pending" {
		t.Fatalf("the seat's row must not be changed, got %s", st)
	}
	e = h.entry(5)
	if !e.ClosedAt.Equal(t35(10)) || e.ClosedReason != "completed" || e.ClosedBy != "owner-gh" || !e.NotifiedClosedAt.Equal(t35(10)) || e.ClosedNoticeID != pm[0].ID {
		t.Fatalf("closure not recorded: %+v", e)
	}

	// the same closure on later polls: nothing more
	for i := 0; i < 2; i++ {
		if rep := h.run35(); rep.Closures != 0 {
			t.Fatalf("re-poll notified again")
		}
	}
	if len(h.pmRows()) != 1 || h.sendCount() != 1 {
		t.Fatalf("duplicate notice: rows=%d sends=%d", len(h.pmRows()), h.sendCount())
	}
}

func TestReopenAndCloseAgainIsANewClosure(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(6, nil, "agent:dev"))
	h.run35()
	h.gh.close(6, t35(10), "completed", "u")
	h.run35()
	h.gh.reopen(6) // open again with READY: v4.1 rules apply, no new round from the reopen itself
	before := h.rig.rowCount()
	h.run35()
	if e := h.entry(6); !e.ClosedAt.IsZero() {
		t.Fatalf("reopen should clear the current closure: %+v", e)
	}
	if h.rig.rowCount() != before {
		t.Fatalf("reopen alone must not create a row")
	}
	h.gh.close(6, t35(20), "not_planned", "u")
	h.run35()
	pm := h.pmRows()
	if len(pm) != 2 {
		t.Fatalf("want 2 PM rows (two closures), got %d", len(pm))
	}
	found := false
	for _, r := range pm {
		if r.ID == ClosedQitemID("acme", "board", 6, t35(20)) && strings.Contains(r.Body, "not_planned") {
			found = true
		}
	}
	if !found {
		t.Fatalf("second closure row missing or reason lost")
	}
}

func TestNotPlannedAndFinishedRowNoSeatNotice(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(7, nil, "agent:dev"))
	h.run35()
	id := h.entry(7).QitemID
	h.rig.mu.Lock()
	h.rig.rows[id].State = "done"
	h.rig.rows[id].ClosureReason = "handed_off_to"
	h.rig.mu.Unlock()
	h.run35() // track sees done
	h.gh.close(7, t35(30), "not_planned", "u")
	h.run35()
	pm := h.pmRows()
	if len(pm) != 1 || !strings.Contains(pm[0].Body, "not_planned") || !strings.Contains(pm[0].Body, "열린 row: 없음") {
		t.Fatalf("PM row: %+v", pm)
	}
	if h.sendCount() != 0 {
		t.Fatalf("no open row, no seat line: %v", h.rig.sends)
	}
	if got := h.entry(7).ClosedReason; got != "not_planned" {
		t.Fatalf("reason %q", got)
	}
}

func TestClosedIssueWithReadyAndRoleLabelGetsNoRound(t *testing.T) {
	h := newHarness(t)
	// never dispatched, closed while still carrying READY + agent:pm: not tracked, no row of any kind
	h.gh.set("acme/board", issue(8, nil, "agent:pm"))
	h.gh.close(8, t35(5), "completed", "u")
	h.run35()
	if h.rig.rowCount() != 0 || h.entry(8) != nil {
		t.Fatalf("closed issue must not be dispatched: rows=%d", h.rig.rowCount())
	}
	// a list that still reports a closed issue (race): the state guard skips it
	iss := issue(9, nil, "agent:dev")
	iss.State = "closed"
	h.gh.set("acme/board", iss)
	h.run35()
	if h.rig.rowCount() != 0 {
		t.Fatalf("state=closed in the list must not create a row")
	}
}

func TestClosedListFailureRetriesAndPMCreateFailureKeepsOneRow(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(10, nil, "agent:dev"))
	h.run35()
	h.gh.close(10, t35(40), "completed", "u")
	h.gh.closedErr = errors.New("github: HTTP 502")
	if rep := h.run35(); rep.Closures != 0 {
		t.Fatalf("listing failed: no notice expected")
	}
	h.gh.closedErr = nil
	h.rig.refuseCode = "daemon_busy"
	h.run35()
	if e := h.entry(10); !e.NotifiedClosedAt.IsZero() {
		t.Fatalf("a refused PM create must not count as notified")
	}
	h.rig.refuseCode = ""
	h.run35()
	h.run35()
	if len(h.pmRows()) != 1 || h.sendCount() != 1 {
		t.Fatalf("after retry: rows=%d sends=%d", len(h.pmRows()), h.sendCount())
	}
}

func TestClosureOffWithoutLister(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(11, nil, "agent:dev"))
	h.runOnce() // harness orch(): Closed nil
	h.gh.close(11, t35(50), "completed", "u")
	h.runOnce()
	if len(h.pmRows()) != 0 || h.gh.closedCalls != 0 {
		t.Fatalf("Closed=nil must keep the old behavior")
	}
}

func TestOldClosureBeforeDeployIsBaselineNotNotice(t *testing.T) {
	h := newHarness(t)
	// dispatched and closed under a build without #35 (Closed nil) — like the 17 issues in the live state
	h.gh.set("acme/board", issue(12, nil, "agent:dev"), issue(13, nil, "agent:dev"))
	h.runOnce()
	// closed after dispatch but before the first #35 poll (watching starts then)
	old := time.Now().UTC().Add(-30 * time.Second)
	h.gh.close(12, old, "completed", "u")
	h.gh.close(13, old.Add(time.Second), "not_planned", "u")
	h.runOnce()
	h.runOnce()
	// first poll of the #35 build: baseline only
	if rep := h.run35(); rep.Closures != 0 || len(h.pmRows()) != 0 || h.sendCount() != 0 {
		t.Fatalf("old closures must not be announced: closures=%d rows=%d sends=%d", rep.Closures, len(h.pmRows()), h.sendCount())
	}
	e := h.entry(13)
	if !e.NotifiedClosedAt.Equal(old.Add(time.Second)) || e.ClosedReason != "not_planned" || e.ClosureWatchSince.IsZero() {
		t.Fatalf("baseline not recorded: %+v", e)
	}
	h.run35()
	if len(h.pmRows()) != 0 {
		t.Fatalf("baseline re-polled into a notice")
	}
	// a later reopen + close is a real new closure
	h.gh.reopen(12)
	h.run35()
	h.gh.close(12, t35(5), "completed", "u")
	h.run35()
	if pm := h.pmRows(); len(pm) != 1 || pm[0].ID != ClosedQitemID("acme", "board", 12, t35(5)) {
		t.Fatalf("new closure after deploy must be announced once: %+v", pm)
	}
}

func TestPMCreateUnknownButCommittedIsConfirmedByShow(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(14, nil, "agent:dev"))
	h.run35()
	h.gh.close(14, t35(7), "completed", "u")
	h.rig.loseAfterCommit = 1 // the PM row is created but the answer is lost
	h.run35()
	if e := h.entry(14); e.NotifiedClosedAt.IsZero() || e.ClosedNoticeID == "" {
		t.Fatalf("committed notice should be confirmed by show: %+v", e)
	}
	h.run35()
	if len(h.pmRows()) != 1 || h.sendCount() != 1 {
		t.Fatalf("one row, one line: rows=%d sends=%d", len(h.pmRows()), h.sendCount())
	}
}
