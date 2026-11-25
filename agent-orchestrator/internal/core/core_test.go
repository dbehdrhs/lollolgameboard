package core

import (
	"bufio"
	"context"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"testing"
	"time"

	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/lock"
	"lollolfc.local/agent-orchestrator/internal/store"
)

var idRe = regexp.MustCompile(`^qitem-gh-[a-z0-9-]+$`)

func TestQitemIDShapeAndLength(t *testing.T) {
	cases := [][2]string{{"acme", "board"}, {"Acme.Inc", "my_repo.js"}, {strings.Repeat("o", 39), strings.Repeat("r", 100)}, {"한글", "레포"}}
	for _, c := range cases {
		for _, gen := range []int{0, 3} {
			id := QitemID(c[0], c[1], 123456, gen)
			if !idRe.MatchString(id) || strings.Contains(id, "--") {
				t.Errorf("bad chars: %q", id)
			}
			if len(id) > MaxIDLen {
				t.Errorf("too long (%d): %q", len(id), id)
			}
			if !strings.HasSuffix(id, "-123456") && gen == 0 {
				t.Errorf("number suffix missing: %q", id)
			}
			if gen == 3 && !strings.HasSuffix(id, "-123456-r3") {
				t.Errorf("generation suffix missing: %q", id)
			}
			if id != QitemID(c[0], c[1], 123456, gen) {
				t.Errorf("not deterministic: %q", id)
			}
		}
	}
	if QitemID("Acme", "Board", 1, 0) != QitemID("acme", "board", 1, 0) {
		t.Error("GitHub names are case-insensitive; ids must match")
	}
}

func TestQitemIDNoCollisionAcrossOwnerRepoBoundary(t *testing.T) {
	pairs := [][4]string{
		{"match-dev", "application", "match", "dev-application"},
		{"a.b", "c", "a-b", "c"},
		{"a_b", "c", "a.b", "c"},
		{strings.Repeat("x", 90) + "1", "r", strings.Repeat("x", 90) + "2", "r"},
	}
	for _, p := range pairs {
		a, b := QitemID(p[0], p[1], 3, 0), QitemID(p[2], p[3], 3, 0)
		if a == b {
			t.Errorf("collision %s/%s vs %s/%s → %s", p[0], p[1], p[2], p[3], a)
		}
	}
	if QitemID("acme", "board", 1, 0) == QitemID("acme", "board", 1, 1) {
		t.Error("redispatch generation must change id")
	}
}

func TestRoutingUnroutedCasesNeverDispatch(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board",
		issue(1, nil),                                 // no assignee
		issue(2, []string{"stranger"}),                // unmapped
		issue(3, []string{"dev-gh", "rev-gh"}),        // two seats
		issue(4, []string{"dev-gh"}, "P0", "P1"),      // priority conflict
		issue(5, []string{"dev-gh", "stranger"}),      // partially unmapped
		issue(6, []string{"dev-gh", "dev-alt"}, "P1"), // two logins, same seat → ok
	)
	rep := h.runOnce()
	if rep.Unrouted != 5 {
		t.Fatalf("unrouted=%d want 5", rep.Unrouted)
	}
	for n := 1; n <= 5; n++ {
		e := h.entry(n)
		if e.State != store.Unrouted || e.Reason == "" || e.QitemID != "" {
			t.Errorf("#%d: %+v", n, e)
		}
	}
	if got := h.rig.createCalls; len(got) != 1 || got[0] != QitemID("acme", "board", 6, 0) {
		t.Fatalf("creates=%v", got)
	}
	if e := h.entry(6); e.Seat != "dev-developer@lollolfc" || e.Priority != "urgent" {
		t.Fatalf("#6 %+v", e)
	}
}

func TestPriorityMapping(t *testing.T) {
	h := newHarness(t)
	want := map[string]string{"P0": "critical", "P1": "urgent", "P2": "routine", "": "routine", "p0": "critical"}
	for label, p := range want {
		var labels []string
		if label != "" {
			labels = append(labels, label)
		}
		d := Route(h.cfg, issue(1, []string{"dev-gh"}, labels...))
		if d.Reason != "" || d.Priority != p {
			t.Errorf("%q → %+v want %s", label, d, p)
		}
	}
	if d := Route(h.cfg, issue(1, []string{"dev-gh"})); d.Seat != "dev-developer@lollolfc" {
		t.Errorf("seat %+v", d)
	}
}

func TestUnroutedThenFixedIsDispatched(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(7, nil))
	h.runOnce()
	h.gh.set("acme/board", issue(7, []string{"dev-gh"}))
	h.runOnce()
	if e := h.entry(7); e.State != store.Dispatched || h.rig.rowCount() != 1 {
		t.Fatalf("%+v rows=%d", e, h.rig.rowCount())
	}
}

func TestRunTwiceOneRowAndEditDoesNotRedispatch(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}, "P1"))
	h.runOnce()
	h.runOnce()
	edited := issue(1, []string{"dev-gh"}, "P1")
	edited.Title, edited.Body, edited.UpdatedAt = "edited", "new body", time.Now()
	h.gh.set("acme/board", edited)
	h.runOnce()
	// READY removed and re-added: still no automatic re-dispatch.
	h.gh.set("acme/board")
	h.runOnce()
	h.gh.set("acme/board", edited)
	h.runOnce()
	if h.rig.rowCount() != 1 || h.rig.inserts != 1 || len(h.rig.createCalls) != 1 {
		t.Fatalf("rows=%d inserts=%d creates=%v", h.rig.rowCount(), h.rig.inserts, h.rig.createCalls)
	}
	e := h.entry(1)
	if e.State != store.Dispatched || e.QitemID != QitemID("acme", "board", 1, 0) || e.QueueState != "pending" {
		t.Fatalf("%+v", e)
	}
	body := h.rig.rows[e.QitemID].Body
	for _, want := range []string{"https://github.com/acme/board/issues/1", "gh:acme/board#1", "issue 1", "READY, P1", "spec body"} {
		if !strings.Contains(body, want) {
			t.Errorf("body missing %q:\n%s", want, body)
		}
	}
}

func TestStateFileDeletedResendsSameIDOnly(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	h.runOnce()
	if err := os.Remove(filepath.Join(h.cfg.StateDir, store.FileName)); err != nil {
		t.Fatal(err)
	}
	h.runOnce()
	id := QitemID("acme", "board", 1, 0)
	if h.rig.rowCount() != 1 || h.rig.inserts != 1 {
		t.Fatalf("rows=%d inserts=%d", h.rig.rowCount(), h.rig.inserts)
	}
	for _, c := range h.rig.createCalls {
		if c != id {
			t.Fatalf("create with other id %q", c)
		}
	}
	if len(h.rig.createCalls) != 2 || h.entry(1).State != store.Dispatched {
		t.Fatalf("calls=%v %+v", h.rig.createCalls, h.entry(1))
	}
}

func TestResponseLostReconciledWithoutSecondRow(t *testing.T) {
	h := newHarness(t)
	h.rig.loseAfterCommit = 1
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	h.runOnce()
	e := h.entry(1)
	if e.State != store.Dispatched || h.rig.rowCount() != 1 || len(h.rig.createCalls) != 1 {
		t.Fatalf("%+v rows=%d calls=%v", e, h.rig.rowCount(), h.rig.createCalls)
	}
}

func TestCrashAfterSendRestartReconcilesByShow(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	// Response lost AND show unavailable: entry stays "dispatching".
	h.rig.loseAfterCommit = 1
	h.rig.showUnknown = true
	h.cfg.MaxAttempts = 1
	h.runOnce()
	if e := h.entry(1); e.State != store.Failed && e.State != store.Dispatching {
		t.Fatalf("unexpected %+v", e)
	}
	// Simulate a process killed mid-dispatch: force the persisted state.
	st := h.state()
	st.Issues[Key("acme", "board", 1)].State = store.Dispatching
	st.Issues[Key("acme", "board", 1)].Attempts = 0
	if err := (store.Store{Dir: h.cfg.StateDir}).Save(st); err != nil {
		t.Fatal(err)
	}
	h.rig.showUnknown = false
	h.cfg.MaxAttempts = 3
	calls := len(h.rig.createCalls)
	h.runOnce()
	if e := h.entry(1); e.State != store.Dispatched {
		t.Fatalf("%+v", e)
	}
	if len(h.rig.createCalls) != calls || h.rig.rowCount() != 1 {
		t.Fatalf("restart re-created: calls=%v rows=%d", h.rig.createCalls, h.rig.rowCount())
	}
}

func leaveDispatching(h *harness) {
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	h.rig.alwaysUnknown, h.rig.showUnknown = true, true
	h.cfg.MaxAttempts = 1
	h.runOnce()
	st := h.state()
	e := st.Issues[Key("acme", "board", 1)]
	e.State, e.Attempts = store.Dispatching, 0
	_ = store.Store{Dir: h.cfg.StateDir}.Save(st)
	h.rig.alwaysUnknown, h.rig.showUnknown = false, false
	h.cfg.MaxAttempts = 3
}

func TestLeftoverNotReadyIsShowOnlyNoCreate(t *testing.T) {
	h := newHarness(t)
	leaveDispatching(h)
	calls := len(h.rig.createCalls)
	h.gh.set("acme/board") // READY withdrawn
	h.runOnce()
	if e := h.entry(1); e.State != store.Dispatching || len(h.rig.createCalls) != calls || h.rig.rowCount() != 0 {
		t.Fatalf("%+v calls=%d rows=%d", e, len(h.rig.createCalls), h.rig.rowCount())
	}
	// Row actually committed earlier: show finds it even while not READY.
	h.rig.rows[QitemID("acme", "board", 1, 0)] = &fakeRow{ID: QitemID("acme", "board", 1, 0), Source: h.cfg.SourceSession, Dest: "dev-developer@lollolfc", State: "pending"}
	h.runOnce()
	if e := h.entry(1); e.State != store.Dispatched || len(h.rig.createCalls) != calls {
		t.Fatalf("%+v", e)
	}
}

func TestLeftoverGitHubFailureIsShowOnly(t *testing.T) {
	h := newHarness(t)
	leaveDispatching(h)
	calls := len(h.rig.createCalls)
	h.gh.err = errors.New("github down")
	_, _ = h.orch().RunOnce(context.Background(), false)
	if e := h.entry(1); e.State != store.Dispatching || len(h.rig.createCalls) != calls {
		t.Fatalf("%+v calls=%d", e, len(h.rig.createCalls))
	}
}

func TestLeftoverRoutingChangedIsWithheld(t *testing.T) {
	h := newHarness(t)
	leaveDispatching(h)
	calls := len(h.rig.createCalls)
	h.gh.set("acme/board", issue(1, []string{"rev-gh"}))
	h.runOnce()
	e := h.entry(1)
	if e.State != store.Dispatching || len(h.rig.createCalls) != calls || !strings.Contains(e.Reason, "routing changed") {
		t.Fatalf("%+v", e)
	}
}

func TestLeftoverStillReadyResendsSameID(t *testing.T) {
	h := newHarness(t)
	leaveDispatching(h)
	h.runOnce()
	if e := h.entry(1); e.State != store.Dispatched || h.rig.rowCount() != 1 {
		t.Fatalf("%+v", e)
	}
	for _, c := range h.rig.createCalls {
		if c != QitemID("acme", "board", 1, 0) {
			t.Fatal(c)
		}
	}
}

func TestTimeoutRetryThenSuccess(t *testing.T) {
	h := newHarness(t)
	h.rig.createDelay = time.Second // > RigTimeout (200ms)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	o := h.orch()
	go func() { time.Sleep(300 * time.Millisecond); h.rig.mu.Lock(); h.rig.createDelay = 0; h.rig.mu.Unlock() }()
	o.Sleep = func(ctx context.Context, d time.Duration) error { time.Sleep(250 * time.Millisecond); return nil }
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	e := h.entry(1)
	if e.State != store.Dispatched || e.Attempts < 2 || h.rig.rowCount() != 1 {
		t.Fatalf("%+v rows=%d", e, h.rig.rowCount())
	}
}

func TestMaxAttemptsFailsAndStops(t *testing.T) {
	h := newHarness(t)
	h.rig.dropBeforeCommit = 100
	var sleeps []time.Duration
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	o := h.orch()
	o.Sleep = func(ctx context.Context, d time.Duration) error { sleeps = append(sleeps, d); return nil }
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	e := h.entry(1)
	if e.State != store.Failed || e.Attempts != 3 || len(h.rig.createCalls) != 3 {
		t.Fatalf("%+v calls=%d", e, len(h.rig.createCalls))
	}
	if len(sleeps) != 2 || sleeps[1] <= sleeps[0] {
		t.Fatalf("expected exponential backoff, got %v", sleeps)
	}
	h.runOnce() // failed is not retried automatically
	if len(h.rig.createCalls) != 3 {
		t.Fatalf("auto-retried failed: %d", len(h.rig.createCalls))
	}
	// Operator retry: same id, same payload.
	h.rig.dropBeforeCommit = 0
	if _, err := h.orch().Retry("1"); err != nil {
		t.Fatal(err)
	}
	h.runOnce()
	e = h.entry(1)
	if e.State != store.Dispatched || h.rig.rowCount() != 1 {
		t.Fatalf("%+v", e)
	}
	for _, c := range h.rig.createCalls {
		if c != QitemID("acme", "board", 1, 0) {
			t.Fatalf("retry used other id %q", c)
		}
	}
}

func TestRedispatchAfterClosedRow(t *testing.T) {
	for _, closed := range []string{"canceled", "denied", "failed"} {
		t.Run(closed, func(t *testing.T) {
			h := newHarness(t)
			h.cfg.WorkTimeout.Duration = time.Hour
			now := time.Date(2026, 11, 24, 10, 0, 0, 0, time.UTC)
			o := h.orch()
			o.Now = func() time.Time { return now }
			h.gh.set("acme/board", issue(6, []string{"dev-gh"}))
			if _, err := o.RunOnce(context.Background(), false); err != nil {
				t.Fatal(err)
			}
			id0 := QitemID("acme", "board", 6, 0)
			h.rig.rows[id0].State = closed
			now = now.Add(3 * time.Hour)
			if _, err := o.RunOnce(context.Background(), false); err != nil {
				t.Fatal(err)
			}
			e := h.entry(6)
			if e.QueueState != closed || e.Overdue {
				t.Fatalf("closed row tracked as overdue: %+v", e)
			}
			// Finished rows are no longer polled.
			h.rig.showUnknown = true
			if _, err := o.RunOnce(context.Background(), false); err != nil {
				t.Fatal(err)
			}
			h.rig.showUnknown = false
			if _, err := o.Redispatch("6"); err != nil {
				t.Fatalf("redispatch after %s: %v", closed, err)
			}
			if _, err := o.RunOnce(context.Background(), false); err != nil {
				t.Fatal(err)
			}
			if e := h.entry(6); e.QitemID != QitemID("acme", "board", 6, 1) || e.State != store.Dispatched || h.rig.rowCount() != 2 {
				t.Fatalf("%+v rows=%d", e, h.rig.rowCount())
			}
		})
	}
}

func TestRedispatchRefusedWhileRowOpen(t *testing.T) {
	for _, open := range []string{"pending", "in-progress", "blocked", "parked", "working", "needs-input"} {
		t.Run(open, func(t *testing.T) {
			h := newHarness(t)
			h.gh.set("acme/board", issue(6, []string{"dev-gh"}))
			h.runOnce()
			h.rig.rows[QitemID("acme", "board", 6, 0)].State = open
			if _, err := h.orch().Redispatch("6"); err == nil {
				t.Fatalf("redispatch allowed while %s", open)
			}
			if e := h.entry(6); e.Generation != 0 || h.rig.rowCount() != 1 {
				t.Fatalf("%+v", e)
			}
		})
	}
}

func TestRedispatchOfFailedUnknownRowRequiresRetry(t *testing.T) {
	h := newHarness(t)
	h.rig.dropBeforeCommit = 100
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	h.runOnce()
	if h.entry(1).State != store.Failed {
		t.Fatal("setup")
	}
	if _, err := h.orch().Redispatch("1"); err == nil || !strings.Contains(err.Error(), "retry") {
		t.Fatalf("err=%v", err)
	}
	if e := h.entry(1); e.Generation != 0 || e.QitemID != QitemID("acme", "board", 1, 0) {
		t.Fatalf("%+v", e)
	}
}

func TestPermanentRefusalFailsImmediately(t *testing.T) {
	h := newHarness(t)
	h.rig.refuseCode = "qitem_id_reuse"
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	h.runOnce()
	if e := h.entry(1); e.State != store.Failed || e.Attempts != 1 || !strings.Contains(e.Reason, "qitem_id_reuse") {
		t.Fatalf("%+v", e)
	}
}

func TestRetryPayloadIsReusedVerbatim(t *testing.T) {
	h := newHarness(t)
	h.rig.dropBeforeCommit = 100
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}, "P1"))
	h.runOnce()
	// Issue changes (title, priority) before the operator retries; same seat.
	changed := issue(1, []string{"dev-gh"}, "P0")
	changed.Title = "renamed"
	h.gh.set("acme/board", changed)
	h.rig.dropBeforeCommit = 0
	if _, err := h.orch().Retry("acme/board#1"); err != nil {
		t.Fatal(err)
	}
	h.runOnce()
	r := h.rig.rows[QitemID("acme", "board", 1, 0)]
	if r == nil || r.Dest != "dev-developer@lollolfc" || r.Priority != "urgent" || !strings.Contains(r.Body, "issue 1") {
		t.Fatalf("payload not reused: %+v", r)
	}
}

func TestRedispatchCreatesNewGenerationRow(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	h.runOnce()
	id0 := QitemID("acme", "board", 1, 0)
	h.rig.rows[id0].State = "in-progress"
	if _, err := h.orch().Redispatch("#1"); err == nil {
		t.Fatal("redispatch allowed while old row active")
	}
	h.rig.rows[id0].State = "done"
	if _, err := h.orch().Redispatch("#1"); err != nil {
		t.Fatal(err)
	}
	h.runOnce()
	h.runOnce()
	e := h.entry(1)
	if e.QitemID != QitemID("acme", "board", 1, 1) || e.State != store.Dispatched || h.rig.rowCount() != 2 {
		t.Fatalf("%+v rows=%d", e, h.rig.rowCount())
	}
	if len(e.PrevQitemIDs) != 1 || e.PrevQitemIDs[0] != QitemID("acme", "board", 1, 0) {
		t.Fatalf("prev ids %v", e.PrevQitemIDs)
	}
}

func TestTrackingQueueStateAndOverdue(t *testing.T) {
	h := newHarness(t)
	h.cfg.WorkTimeout.Duration = time.Hour
	now := time.Date(2026, 11, 24, 10, 0, 0, 0, time.UTC)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	o := h.orch()
	o.Now = func() time.Time { return now }
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	id := QitemID("acme", "board", 1, 0)
	h.rig.rows[id].State = "in-progress"
	now = now.Add(2 * time.Hour)
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	e := h.entry(1)
	if e.QueueState != "in-progress" || !e.Overdue || h.rig.rowCount() != 1 || len(h.rig.createCalls) != 1 {
		t.Fatalf("%+v rows=%d", e, h.rig.rowCount())
	}
	h.rig.rows[id].State, h.rig.rows[id].ClosureReason = "done", "handed_off_to"
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	e = h.entry(1)
	if e.QueueState != "done" || e.ClosureReason != "handed_off_to" || e.Overdue {
		t.Fatalf("%+v", e)
	}
}

func TestCorruptStateStopsWithoutOverwrite(t *testing.T) {
	h := newHarness(t)
	_ = os.MkdirAll(h.cfg.StateDir, 0o700)
	p := filepath.Join(h.cfg.StateDir, store.FileName)
	garbage := []byte(`{"version":1,"issues":{"gh:acme/board#1":{` /* truncated */)
	_ = os.WriteFile(p, garbage, 0o600)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	_, err := h.orch().RunOnce(context.Background(), false)
	if !errors.Is(err, store.ErrCorrupt) {
		t.Fatalf("err=%v", err)
	}
	got, _ := os.ReadFile(p)
	if string(got) != string(garbage) || len(h.rig.createCalls) != 0 || h.gh.calls != 0 {
		t.Fatalf("state touched or work done: calls=%d gh=%d", len(h.rig.createCalls), h.gh.calls)
	}
}

func TestSeatIdentityMismatchRefusesDispatch(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	o := h.orch()
	o.SeatIdentity = "dev-developer@lollolfc"
	if _, err := o.RunOnce(context.Background(), false); !errors.Is(err, ErrSeatIdentity) {
		t.Fatalf("err=%v", err)
	}
	if len(h.rig.createCalls) != 0 {
		t.Fatal("dispatched despite identity mismatch")
	}
	o.SeatIdentity = h.cfg.SourceSession // seat that IS the configured source
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
}

func TestDryRunChangesNothing(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}), issue(2, nil))
	rep, err := h.orch().RunOnce(context.Background(), true)
	if err != nil {
		t.Fatal(err)
	}
	if len(rep.Plans) != 2 || len(h.rig.createCalls) != 0 {
		t.Fatalf("%+v", rep)
	}
	if _, err := os.Stat(filepath.Join(h.cfg.StateDir, store.FileName)); !os.IsNotExist(err) {
		t.Fatal("dry-run wrote state")
	}
}

func TestConcurrentOrchestratorsDispatchOnce(t *testing.T) {
	h := newHarness(t)
	h.rig.createDelay = 100 * time.Millisecond
	h.cfg.RigTimeout.Duration = 2 * time.Second
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}), issue(2, []string{"rev-gh"}))
	var wg sync.WaitGroup
	reps := make([]Report, 2)
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			r, err := h.orch().RunOnce(context.Background(), false)
			if err != nil {
				t.Error(err)
			}
			reps[i] = r
		}(i)
	}
	wg.Wait()
	if reps[0].Skipped == reps[1].Skipped {
		t.Fatalf("exactly one should skip: %+v", reps)
	}
	if h.rig.rowCount() != 2 || len(h.rig.createCalls) != 2 {
		t.Fatalf("rows=%d calls=%v", h.rig.rowCount(), h.rig.createCalls)
	}
}

// TestHelperHoldLock is executed as a separate OS process by
// TestOtherProcessLockIsNeverTakenOver.
func TestHelperHoldLock(t *testing.T) {
	p := os.Getenv("ORCH_HELPER_LOCK")
	if p == "" {
		t.Skip("helper process only")
	}
	lk, err := lock.TryAcquire(p)
	if err != nil {
		os.Stdout.WriteString("error " + err.Error() + "\n")
		os.Exit(1)
	}
	os.Stdout.WriteString("locked\n")
	_, _ = bufio.NewReader(os.Stdin).ReadString('\n') // hold until parent says so
	lk.Release()
	os.Exit(0)
}

func TestOtherProcessLockIsNeverTakenOver(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	_ = os.MkdirAll(h.cfg.StateDir, 0o700)
	cmd := exec.Command(os.Args[0], "-test.run=^TestHelperHoldLock$")
	cmd.Env = append(os.Environ(), "ORCH_HELPER_LOCK="+filepath.Join(h.cfg.StateDir, LockFile))
	stdin, _ := cmd.StdinPipe()
	stdout, _ := cmd.StdoutPipe()
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	line, _ := bufio.NewReader(stdout).ReadString('\n')
	if strings.TrimSpace(line) != "locked" {
		t.Fatalf("helper: %q", line)
	}
	for i := 0; i < 3; i++ { // a slow holder stays the holder
		if rep := h.runOnce(); !rep.Skipped {
			t.Fatal("lock taken over from a live process")
		}
		time.Sleep(500 * time.Millisecond)
	}
	if len(h.rig.createCalls) != 0 {
		t.Fatal("dispatched while lock held")
	}
	stdin.Write([]byte("release\n"))
	_ = cmd.Wait()
	if rep := h.runOnce(); rep.Skipped || h.rig.rowCount() != 1 {
		t.Fatalf("after release: %+v rows=%d", rep, h.rig.rowCount())
	}
}

func TestKilledHolderReleasesLock(t *testing.T) {
	h := newHarness(t)
	_ = os.MkdirAll(h.cfg.StateDir, 0o700)
	cmd := exec.Command(os.Args[0], "-test.run=^TestHelperHoldLock$")
	cmd.Env = append(os.Environ(), "ORCH_HELPER_LOCK="+filepath.Join(h.cfg.StateDir, LockFile))
	_, _ = cmd.StdinPipe()
	stdout, _ := cmd.StdoutPipe()
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	_, _ = bufio.NewReader(stdout).ReadString('\n')
	_ = cmd.Process.Kill()
	_ = cmd.Wait()
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	if rep := h.runOnce(); rep.Skipped {
		t.Fatal("lock not released by kernel after holder died")
	}
}

func TestResolveKey(t *testing.T) {
	st := &store.State{Issues: map[string]*store.Entry{
		Key("a", "x", 1): {Owner: "a", Repo: "x", Number: 1},
		Key("a", "y", 1): {Owner: "a", Repo: "y", Number: 1},
		Key("a", "y", 2): {Owner: "a", Repo: "y", Number: 2},
	}}
	if k, err := ResolveKey(st, "2"); err != nil || k != Key("a", "y", 2) {
		t.Fatal(k, err)
	}
	if _, err := ResolveKey(st, "#1"); err == nil {
		t.Fatal("ambiguous should error")
	}
	if k, err := ResolveKey(st, "gh:a/x#1"); err != nil || k != Key("a", "x", 1) {
		t.Fatal(k, err)
	}
}

func TestLeftoverCtxCancelKeepsDispatching(t *testing.T) {
	h := newHarness(t)
	h.rig.dropBeforeCommit = 100
	h.gh.set("acme/board", issue(1, []string{"dev-gh"}))
	o := h.orch()
	ctx, cancel := context.WithCancel(context.Background())
	o.Sleep = func(c context.Context, d time.Duration) error { cancel(); return context.Canceled }
	_, _ = o.RunOnce(ctx, false)
	if e := h.entry(1); e.State != store.Dispatching {
		t.Fatalf("want dispatching after cancel, got %+v", e)
	}
}

func TestRoleLabelRouting(t *testing.T) {
	h := newHarness(t)
	type want struct{ seat, reason string }
	cases := []struct {
		name string
		iss  ghclientIssue
		want want
	}{
		{"role only", mk(nil, "agent:dev"), want{seat: "dev-developer@lollolfc"}},
		{"role only reviewer", mk(nil, "agent:reviewer"), want{seat: "product-reviewer@lollolfc"}},
		{"role only pm", mk(nil, "agent:pm"), want{seat: "pm-lead@lollolfc"}},
		{"assignee only", mk([]string{"rev-gh"}), want{seat: "product-reviewer@lollolfc"}},
		{"role and assignee agree", mk([]string{"dev-gh"}, "agent:dev"), want{seat: "dev-developer@lollolfc"}},
		{"role and assignee conflict", mk([]string{"rev-gh"}, "agent:dev"), want{reason: "role/assignee conflict"}},
		{"role + one agreeing + one conflicting assignee", mk([]string{"dev-gh", "rev-gh"}, "agent:dev"), want{reason: "role/assignee conflict"}},
		{"role + unmapped human assignee", mk([]string{"some-human"}, "agent:pm"), want{seat: "pm-lead@lollolfc"}},
		{"two role labels", mk(nil, "agent:dev", "agent:reviewer"), want{reason: "multiple role labels"}},
		{"two role labels even with assignee", mk([]string{"dev-gh"}, "agent:dev", "agent:pm"), want{reason: "multiple role labels"}},
		{"same role label twice (case)", mk(nil, "agent:dev", "Agent:Dev"), want{seat: "dev-developer@lollolfc"}},
		{"case folded", mk(nil, "AGENT:DEV"), want{seat: "dev-developer@lollolfc"}},
		{"surrounding spaces trimmed", mk(nil, " agent:reviewer "), want{seat: "product-reviewer@lollolfc"}},
		{"inner space is a different label", mk(nil, "agent: dev"), want{reason: "no role label or assignee"}},
		{"different separator is a different label", mk(nil, "agent-dev"), want{reason: "no role label or assignee"}},
		{"neither", mk(nil), want{reason: "no role label or assignee"}},
		{"no role, unmapped assignee", mk([]string{"stranger"}), want{reason: "assignee not in assignee_seats"}},
		{"role but priority conflict", mk(nil, "agent:dev", "P0", "P1"), want{reason: "multiple priority labels"}},
	}
	for _, c := range cases {
		d := Route(h.cfg, c.iss)
		if c.want.seat != "" && (d.Reason != "" || d.Seat != c.want.seat) {
			t.Errorf("%s: %+v want seat %s", c.name, d, c.want.seat)
		}
		if c.want.reason != "" && (d.Seat != "" || d.Held || !strings.Contains(d.Reason, c.want.reason)) {
			t.Errorf("%s: %+v want reason containing %q", c.name, d, c.want.reason)
		}
	}
	// READY is still required, role label or not.
	noReady := mk(nil, "agent:dev")
	noReady.Labels = []string{"agent:dev"}
	if d := Route(h.cfg, noReady); d.Seat != "" || !strings.Contains(d.Reason, "READY missing") {
		t.Errorf("no READY: %+v", d)
	}
	// READY matching follows the same rule (case/space-insensitive).
	sp := mk(nil, "agent:dev")
	sp.Labels = []string{" ready ", "agent:dev"}
	if d := Route(h.cfg, sp); d.Seat != "dev-developer@lollolfc" {
		t.Errorf("ready fold: %+v", d)
	}
}

func TestRoleOnlyConfigWithoutAssigneeSeats(t *testing.T) {
	h := newHarness(t)
	h.cfg.AssigneeSeats = nil
	if d := Route(h.cfg, mk([]string{"owner-human"}, "agent:dev")); d.Seat != "dev-developer@lollolfc" {
		t.Fatalf("%+v", d)
	}
	if d := Route(h.cfg, mk([]string{"owner-human"})); d.Seat != "" {
		t.Fatalf("assignee without mapping must not route: %+v", d)
	}
}

func TestRoleRoutingDispatchesEndToEnd(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board",
		mk2(1, nil, "agent:dev"),
		mk2(2, []string{"dev-gh"}, "agent:reviewer"),
		mk2(3, nil, "agent:dev", "agent:pm"),
	)
	rep := h.runOnce()
	if rep.Dispatched != 1 || rep.Unrouted != 2 {
		t.Fatalf("%+v", rep)
	}
	if e := h.entry(1); e.State != store.Dispatched || e.Seat != "dev-developer@lollolfc" || e.Payload.Destination != "dev-developer@lollolfc" {
		t.Fatalf("#1 %+v", e)
	}
	for _, n := range []int{2, 3} {
		if e := h.entry(n); e.State != store.Unrouted || e.QitemID != "" {
			t.Fatalf("#%d %+v", n, e)
		}
	}
}

func TestNeedsUserHeldThenReleased(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", mk2(1, nil, "agent:dev", "needs-user"), mk2(2, []string{"dev-gh"}, "Needs-User "))
	rep := h.runOnce()
	if rep.Held != 2 || rep.Dispatched != 0 || rep.Unrouted != 0 || h.rig.rowCount() != 0 {
		t.Fatalf("held run: %+v rows=%d", rep, h.rig.rowCount())
	}
	for _, n := range []int{1, 2} {
		if e := h.entry(n); e.State != store.Held || e.Reason != "held:needs-user" || e.QitemID != "" {
			t.Fatalf("#%d %+v", n, e)
		}
	}
	// Still held on the next poll: nothing created.
	if rep := h.runOnce(); rep.Held != 2 || h.rig.rowCount() != 0 {
		t.Fatalf("second held run: %+v", rep)
	}
	// Label removed on #1 only → dispatched next poll, exactly once.
	h.gh.set("acme/board", mk2(1, nil, "agent:dev"), mk2(2, []string{"dev-gh"}, "needs-user"))
	rep = h.runOnce()
	if rep.Dispatched != 1 || rep.Held != 1 || h.rig.rowCount() != 1 {
		t.Fatalf("release run: %+v rows=%d", rep, h.rig.rowCount())
	}
	if e := h.entry(1); e.State != store.Dispatched || e.Reason != "" || e.Seat != "dev-developer@lollolfc" {
		t.Fatalf("#1 %+v", e)
	}
	h.runOnce()
	if h.rig.rowCount() != 1 {
		t.Fatalf("re-created: rows=%d", h.rig.rowCount())
	}
}

func TestNeedsUserOrRelabelAfterDispatchNeverRedispatches(t *testing.T) {
	h := newHarness(t)
	h.gh.set("acme/board", mk2(1, nil, "agent:dev"))
	h.runOnce()
	first := h.entry(1)
	// Re-labelled to another role, then also needs-user: stays dispatched, no new row.
	for _, labels := range [][]string{{"agent:reviewer"}, {"agent:reviewer", "needs-user"}, {"agent:dev", "agent:pm"}} {
		h.gh.set("acme/board", mk2(1, nil, labels...))
		h.runOnce()
		e := h.entry(1)
		if e.State != store.Dispatched || e.QitemID != first.QitemID || e.Seat != "dev-developer@lollolfc" || h.rig.rowCount() != 1 {
			t.Fatalf("labels %v: %+v rows=%d", labels, e, h.rig.rowCount())
		}
	}
	if len(h.rig.createCalls) != 1 {
		t.Fatalf("creates=%v", h.rig.createCalls)
	}
}

type ghclientIssue = ghclient.Issue

func mk(assignees []string, labels ...string) ghclient.Issue { return issue(1, assignees, labels...) }
func mk2(n int, assignees []string, labels ...string) ghclient.Issue {
	return issue(n, assignees, labels...)
}
