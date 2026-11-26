package core

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"

	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// Round-trip tests for issue #19 with a fake GitHub (issues, comments,
// labels) and the fake rig.

const (
	seatDev = "dev-developer@lollolfc"
	seatRev = "product-reviewer@lollolfc"
)

// fakeLabels applies label writes to the fake GitHub issue list.
type fakeLabels struct {
	mu         sync.Mutex
	gh         *fakeGH
	ensured    int
	adds       []string
	removes    []string
	failRemove int
	// onChange (#24) records label events for the orchestrator's own writes.
	onChange func(n int, before, after []string)
}

func (f *fakeLabels) mutate(n int, fn func([]string) []string) {
	f.gh.mu.Lock()
	var before, after []string
	list := f.gh.issues["acme/board"]
	for i := range list {
		if list[i].Number == n {
			before = append([]string(nil), list[i].Labels...)
			list[i].Labels = fn(list[i].Labels)
			after = append([]string(nil), list[i].Labels...)
		}
	}
	f.gh.mu.Unlock()
	if f.onChange != nil {
		f.onChange(n, before, after)
	}
}

func (f *fakeLabels) AddLabels(ctx context.Context, owner, repo string, n int, labels []string) error {
	f.mu.Lock()
	f.adds = append(f.adds, fmt.Sprintf("#%d+%s", n, strings.Join(labels, ",")))
	f.mu.Unlock()
	f.mutate(n, func(cur []string) []string {
		for _, l := range labels {
			if !hasLabel(cur, l) {
				cur = append(cur, l)
			}
		}
		return cur
	})
	return nil
}

func (f *fakeLabels) RemoveLabel(ctx context.Context, owner, repo string, n int, label string) error {
	f.mu.Lock()
	if f.failRemove > 0 {
		f.failRemove--
		f.mu.Unlock()
		return errors.New("github: HTTP 502")
	}
	f.removes = append(f.removes, fmt.Sprintf("#%d-%s", n, label))
	f.mu.Unlock()
	f.mutate(n, func(cur []string) []string { return withoutLabel(cur, label) })
	return nil
}

func (f *fakeLabels) EnsureLabel(ctx context.Context, owner, repo, name, color, desc string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.ensured++
	return nil
}

func withoutLabel(cur []string, label string) []string {
	var out []string
	for _, l := range cur {
		if !LabelEq(l, label) {
			out = append(out, l)
		}
	}
	return out
}

type roundHarness struct {
	*harness
	t0     time.Time
	tick   time.Duration
	mu     sync.Mutex
	labels *fakeLabels
	nextID int64
	ghSkew time.Duration // GitHub clock minus local clock (created_at of new comments)
}

func newRoundHarness(t *testing.T) *roundHarness {
	h := &roundHarness{harness: newHarness(t), t0: time.Date(2026, 11, 25, 15, 0, 0, 0, time.UTC), nextID: 7000}
	h.gh.comments = map[int][]ghclient.Comment{}
	h.labels = &fakeLabels{gh: h.gh}
	return h
}

// now advances one second per call, so every event has a distinct time.
func (h *roundHarness) now() time.Time {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.tick += time.Second
	return h.t0.Add(h.tick)
}

func (h *roundHarness) orchR(withLabels bool) *Orchestrator {
	o := h.orch()
	o.Comments, o.Now = h.gh, h.now
	if withLabels {
		o.Labels = h.labels
	}
	return o
}

func (h *roundHarness) run(withLabels bool) Report {
	h.t.Helper()
	rep, err := h.orchR(withLabels).RunOnce(context.Background(), false)
	if err != nil {
		h.t.Fatalf("RunOnce: %v", err)
	}
	return rep
}

func (h *roundHarness) setIssue(n int, labels ...string) {
	iss := issue(n, nil)
	iss.Labels = labels
	h.gh.mu.Lock()
	defer h.gh.mu.Unlock()
	list := h.gh.issues["acme/board"]
	for i := range list {
		if list[i].Number == n {
			list[i].Labels = labels
			return
		}
	}
	h.gh.issues["acme/board"] = append(list, iss)
}

func (h *roundHarness) labelsOf(n int) []string {
	h.gh.mu.Lock()
	defer h.gh.mu.Unlock()
	for _, iss := range h.gh.issues["acme/board"] {
		if iss.Number == n {
			return append([]string(nil), iss.Labels...)
		}
	}
	return nil
}

// comment adds an issue comment; handoff=true writes the pm handoff v2 marker.
func (h *roundHarness) comment(n int, to string, handoff bool) int64 {
	h.mu.Lock()
	h.nextID++
	id := h.nextID
	h.mu.Unlock()
	body := "일반 댓글"
	if handoff {
		// identical reason every time: same role + same reason must still be a new round
		body = fmt.Sprintf("**인계** → %s\n\n사유 동일\n\n<!-- pm-handoff: v2 to=%s key=0123456789abcdef -->\n", to, to)
	}
	c := ghclient.Comment{ID: id, Body: body, CreatedAt: h.now().Add(h.ghSkew)}
	h.gh.mu.Lock()
	h.gh.comments[n] = append(h.gh.comments[n], c)
	h.gh.mu.Unlock()
	return id
}

// handoff mimics `bin/pm handoff`: comment, role label, in-progress → READY.
func (h *roundHarness) handoff(n int, to string) int64 {
	id := h.comment(n, to, true)
	cur := h.labelsOf(n)
	var next []string
	for _, l := range cur {
		if !strings.HasPrefix(l, "agent:") && l != "progress" && l != "READY" {
			next = append(next, l)
		}
	}
	h.setIssue(n, append(next, to, "READY")...)
	return id
}

func (h *roundHarness) rowState(id, state string) {
	h.rig.mu.Lock()
	defer h.rig.mu.Unlock()
	r, ok := h.rig.rows[id]
	if !ok {
		h.t.Fatalf("row %s not found", id)
	}
	r.State = state
}

func (h *roundHarness) rowIDs() []string {
	h.rig.mu.Lock()
	defer h.rig.mu.Unlock()
	var ids []string
	seen := map[string]bool{}
	for _, id := range h.rig.createCalls {
		if _, ok := h.rig.rows[id]; ok && !seen[id] {
			seen[id] = true
			ids = append(ids, id)
		}
	}
	return ids
}

// TestFourRoundTripWithoutRedispatch: dev → reviewer → dev → reviewer from
// one issue creates four distinct rows in order, with READY ↔ progress label
// transitions in every round, and no manual redispatch.
func TestFourRoundTripWithoutRedispatch(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(40, "READY", "agent:dev")
	h.run(true)
	ids := h.rowIDs()
	if len(ids) != 1 || ids[0] != QitemID("acme", "board", 40, 0) {
		t.Fatalf("round 1 rows: %v", ids)
	}
	wantDest := []string{seatDev, seatRev, seatDev, seatRev}
	roles := []string{"agent:dev", "agent:reviewer", "agent:dev", "agent:reviewer"}
	for round := 0; round < 4; round++ {
		id := ids[round]
		if got := h.rig.rows[id].Dest; got != wantDest[round] {
			t.Fatalf("round %d dest %s, want %s", round+1, got, wantDest[round])
		}
		// pending: READY stays
		h.run(true)
		if l := h.labelsOf(40); !hasLabel(l, "READY") || hasLabel(l, "progress") {
			t.Fatalf("round %d pending: labels %v (want READY, no progress)", round+1, l)
		}
		// claim → in-progress: READY → progress, role label kept
		h.rowState(id, "in-progress")
		h.run(true)
		if l := h.labelsOf(40); hasLabel(l, "READY") || !hasLabel(l, "progress") || !hasLabel(l, roles[round]) {
			t.Fatalf("round %d claimed: labels %v (want progress + %s)", round+1, l, roles[round])
		}
		// still tracked although no longer in the READY list
		h.rowState(id, "done")
		h.run(true)
		if e := h.entry(40); e.QueueState != "done" || !e.Rounds[len(e.Rounds)-1].Started {
			t.Fatalf("round %d: not tracked after READY left: %+v", round+1, e.Rounds)
		}
		if round == 3 {
			break
		}
		cid := h.handoff(40, roles[round+1])
		if l := h.labelsOf(40); !hasLabel(l, "READY") || hasLabel(l, "progress") {
			t.Fatalf("handoff did not restore READY: %v", l)
		}
		rep := h.run(true)
		ids = h.rowIDs()
		if len(ids) != round+2 || rep.Rounds != 1 {
			t.Fatalf("after handoff %d: rows %v, report rounds %d", round+1, ids, rep.Rounds)
		}
		if want := HandoffQitemID("acme", "board", 40, cid); ids[round+1] != want {
			t.Fatalf("round %d id %s, want %s", round+2, ids[round+1], want)
		}
	}
	e := h.entry(40)
	if len(ids) != 4 || len(e.Rounds) != 4 {
		t.Fatalf("rows %v rounds %d", ids, len(e.Rounds))
	}
	for i, r := range e.Rounds {
		if r.N != i+1 || r.Seat != wantDest[i] || r.QitemID != ids[i] || !r.Started || r.LabelSync != "done" {
			t.Errorf("round %d: %+v", i+1, r)
		}
		if i > 0 && (r.Prev != ids[i-1] || r.PrevSeat != wantDest[i-1] || r.Via != "handoff" || r.CommentID == 0) {
			t.Errorf("round %d link: %+v", i+1, r)
		}
	}
	// re-polling the same comments creates nothing more
	h.run(true)
	h.run(true)
	if n := h.rig.rowCount(); n != 4 {
		t.Fatalf("rows after re-poll: %d", n)
	}
	if !strings.Contains(h.rig.rows[ids[3]].Body, "회차 4") {
		t.Errorf("round body lacks round info:\n%s", h.rig.rows[ids[3]].Body)
	}
}

// Plain comments, the old marker and label-only edits never open a round.
func TestNoRoundWithoutExplicitHandoff(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(41, "READY", "agent:dev")
	h.run(false)
	h.rowState(QitemID("acme", "board", 41, 0), "done")
	h.comment(41, "agent:reviewer", false)
	h.gh.mu.Lock()
	h.gh.comments[41] = append(h.gh.comments[41], ghclient.Comment{ID: 9999, Body: "<!-- pm-handoff: 0123456789abcdef -->", CreatedAt: h.now()})
	h.gh.mu.Unlock()
	h.setIssue(41, "READY", "agent:reviewer") // label edit only
	for i := 0; i < 3; i++ {
		h.run(false)
	}
	if n := h.rig.rowCount(); n != 1 {
		t.Fatalf("rows %d, want 1", n)
	}
	if e := h.entry(41); e.Wait != waitNoHand {
		t.Fatalf("wait %q", e.Wait)
	}
}

// Order independence: comment before the row closes, and label after the comment.
func TestArrivalOrderDoesNotMatter(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(42, "READY", "agent:dev")
	h.run(false)
	id0 := QitemID("acme", "board", 42, 0)
	h.rowState(id0, "in-progress")
	h.run(false)

	// 1) handoff comment arrives while the row is still in progress
	cid := h.comment(42, "agent:reviewer", true)
	h.run(false)
	if e := h.entry(42); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitRunning) {
		t.Fatalf("running: rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	// 2) row closes, but the label still says dev → wait (to≠label)
	h.rowState(id0, "handed-off")
	h.run(false)
	if e := h.entry(42); h.rig.rowCount() != 1 || !strings.HasPrefix(e.Wait, waitMismatch) {
		t.Fatalf("mismatch: rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	// 3) label arrives last → created in this poll
	h.setIssue(42, "READY", "agent:reviewer")
	h.run(false)
	ids := h.rowIDs()
	if len(ids) != 2 || ids[1] != HandoffQitemID("acme", "board", 42, cid) || h.rig.rows[ids[1]].Dest != seatRev {
		t.Fatalf("rows %v", ids)
	}
}

// needs-user, READY withdrawn and a closed issue all wait / are excluded.
func TestRoundWaitsAndExclusions(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(43, "READY", "agent:dev")
	h.run(false)
	h.rowState(QitemID("acme", "board", 43, 0), "done")
	h.handoff(43, "agent:reviewer")

	h.setIssue(43, "READY", "agent:reviewer", "needs-user")
	h.run(false)
	if e := h.entry(43); h.rig.rowCount() != 1 || e.Wait != waitHeld {
		t.Fatalf("held: rows %d wait %q", h.rig.rowCount(), e.Wait)
	}
	h.setIssue(43, "agent:reviewer") // READY withdrawn
	h.run(false)
	if h.rig.rowCount() != 1 {
		t.Fatal("created without READY")
	}
	h.gh.set("acme/board") // closed: no longer listed at all
	h.run(false)
	if h.rig.rowCount() != 1 {
		t.Fatal("created for a closed issue")
	}
	// re-opened with READY: the pending handoff is still honored exactly once
	h.setIssue(43, "READY", "agent:reviewer")
	h.run(false)
	h.run(false)
	if h.rig.rowCount() != 2 {
		t.Fatalf("rows %d, want 2", h.rig.rowCount())
	}
}

// Lost create response, restart and re-reading the same handoff reuse one id.
func TestRoundRecoveryNoDuplicate(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(44, "READY", "agent:dev")
	h.run(false)
	h.rowState(QitemID("acme", "board", 44, 0), "done")
	cid := h.handoff(44, "agent:reviewer")
	h.rig.loseAfterCommit = 1 // committed, response lost
	h.run(false)
	h.run(false) // a fresh Orchestrator per run == process restart
	h.run(false)
	want := HandoffQitemID("acme", "board", 44, cid)
	if n := h.rig.rowCount(); n != 2 || h.rig.rows[want] == nil {
		t.Fatalf("rows %d (want 2 incl. %s)", n, want)
	}
	e := h.entry(44)
	if e.State != store.Dispatched || e.QitemID != want || len(e.Rounds) != 2 || e.HandoffSeenID != cid {
		t.Fatalf("entry %+v", e)
	}
	// crash after the round was prepared but before the send
	h.rowState(want, "done")
	cid2 := h.handoff(44, "agent:dev")
	h.rig.dropBeforeCommit = 10 // every create fails, not committed
	h.cfg.MaxAttempts = 1
	h.run(false)
	h.rig.dropBeforeCommit = 0
	if e := h.entry(44); e.State != store.Failed || e.QitemID != HandoffQitemID("acme", "board", 44, cid2) {
		t.Fatalf("expected failed round with fixed id: %+v", e)
	}
	if _, err := h.orchR(false).Retry("44"); err != nil {
		t.Fatal(err)
	}
	h.run(false)
	if n := h.rig.rowCount(); n != 3 || h.entry(44).State != store.Dispatched {
		t.Fatalf("rows %d state %s", n, h.entry(44).State)
	}
}

// Manual redispatch consumes the handoff, so auto + manual never both create.
func TestRedispatchConsumesHandoff(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(45, "READY", "agent:dev")
	h.run(false)
	h.rowState(QitemID("acme", "board", 45, 0), "done")
	cid := h.handoff(45, "agent:reviewer")
	// operator redispatches before the next poll
	h.rig.mu.Lock()
	h.rig.mu.Unlock()
	o := h.orchR(false)
	if _, err := o.RedispatchCtx(context.Background(), "45"); err != nil {
		t.Fatal(err)
	}
	h.run(false)
	h.run(false)
	ids := h.rowIDs()
	if len(ids) != 2 || ids[1] != QitemID("acme", "board", 45, 1) {
		t.Fatalf("rows %v", ids)
	}
	if h.rig.rows[HandoffQitemID("acme", "board", 45, cid)] != nil {
		t.Fatal("auto round created for a handoff already redispatched")
	}
	// the reverse: auto first, then redispatch is refused while that row is open
	h.rowState(ids[1], "done")
	h.handoff(45, "agent:dev")
	h.run(false)
	if h.rig.rowCount() != 3 {
		t.Fatalf("rows %d", h.rig.rowCount())
	}
	if _, err := h.orchR(false).RedispatchCtx(context.Background(), "45"); err == nil || !strings.Contains(err.Error(), "still open") {
		t.Fatalf("redispatch over an open auto round: %v", err)
	}
}

// Entries dispatched before rounds existed (#17) never replay old handoffs.
func TestLegacyBaselineDoesNotReplay(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(17, "READY", "agent:reviewer")
	// legacy run: no Comments wired → behaves like the previous binary
	o := h.orch()
	o.Now = h.now
	if _, err := o.RunOnce(context.Background(), false); err != nil {
		t.Fatal(err)
	}
	st := h.state()
	e := st.Issues[Key("acme", "board", 17)]
	e.Rounds = nil // written by an older binary: no round records
	if err := (store.Store{Dir: h.cfg.StateDir}).Save(st); err != nil {
		t.Fatal(err)
	}
	h.rowState(e.QitemID, "done")
	h.comment(17, "agent:reviewer", true) // handled manually long ago... but newer than dispatch
	h.run(false)
	h.run(false)
	if n := h.rig.rowCount(); n != 1 {
		t.Fatalf("legacy handoff replayed: rows %d", n)
	}
	e = h.entry(17)
	if len(e.Rounds) != 1 || e.Rounds[0].Via != "legacy" || !e.Rounds[0].Started || e.HandoffBaselineAt.IsZero() {
		t.Fatalf("baseline %+v", e.Rounds)
	}
	if !strings.Contains(e.Wait, "기준선으로 소비됨") {
		t.Fatalf("wait does not explain the consumed handoff: %q", e.Wait)
	}
	// a handoff made after the upgrade is honored
	h.handoff(17, "agent:dev")
	h.run(false)
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("post-upgrade handoff: rows %d", n)
	}
}

// A late/old round state must not overwrite the next round's READY; a done
// sync is not repeated after restart; a failed remove is retried.
func TestLabelSyncGuards(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(46, "READY", "agent:dev")
	h.run(false) // label sync off (no write token)
	id0 := QitemID("acme", "board", 46, 0)
	h.rowState(id0, "in-progress")
	h.run(false)
	if l := h.labelsOf(46); !hasLabel(l, "READY") {
		t.Fatalf("sync off but labels changed: %v", l)
	}
	if st := h.entry(46).Rounds[0].LabelSync; st != "" {
		t.Fatalf("sync off recorded %q", st)
	}
	// dev hands off while its row is still in-progress (row closed later);
	// now a write token appears. The old round must not take READY away
	// from the reviewer's pending turn.
	h.handoff(46, "agent:reviewer")
	h.run(true)
	if l := h.labelsOf(46); !hasLabel(l, "READY") || hasLabel(l, "progress") {
		t.Fatalf("old round overwrote READY: %v", l)
	}
	if st := h.entry(46).Rounds[0].LabelSync; !strings.HasPrefix(st, "skipped:") {
		t.Fatalf("label sync %q", st)
	}
	h.rowState(id0, "done")
	h.run(true)
	ids := h.rowIDs()
	if len(ids) != 2 {
		t.Fatalf("rows %v", ids)
	}
	// reviewer claims; first remove fails, next poll retries
	h.rowState(ids[1], "in-progress")
	h.labels.failRemove = 1
	h.run(true)
	if l := h.labelsOf(46); !hasLabel(l, "READY") {
		t.Fatalf("remove failed but READY gone: %v", l)
	}
	h.run(true)
	if l := h.labelsOf(46); hasLabel(l, "READY") || !hasLabel(l, "progress") {
		t.Fatalf("retry: %v", l)
	}
	// someone puts READY back by hand with the same role: no re-swap (once per round)
	h.setIssue(46, "READY", "agent:reviewer")
	h.run(true)
	h.run(true)
	if l := h.labelsOf(46); !hasLabel(l, "READY") {
		t.Fatalf("re-synced a finished round: %v", l)
	}
	// one per process (each run is a fresh process here) that actually synced:
	// the failed-remove run and its retry; never on runs with nothing to do
	if h.labels.ensured != 2 {
		t.Errorf("EnsureLabel calls %d, want 2", h.labels.ensured)
	}
}

// Manual `pm start` already swapped the labels: the orchestrator skips.
func TestLabelSyncSkipsManualStart(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(47, "READY", "agent:dev")
	h.run(true)
	h.rowState(QitemID("acme", "board", 47, 0), "in-progress")
	h.setIssue(47, "progress", "agent:dev")
	h.run(true)
	if len(h.labels.adds)+len(h.labels.removes) != 0 {
		t.Fatalf("writes after manual start: %v %v", h.labels.adds, h.labels.removes)
	}
}

// Comments are fetched only for visible issues whose current row is terminal.
func TestCommentsFetchedOnlyWhenDue(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(48, "READY", "agent:dev")
	h.run(false) // one fetch: the watermark recorded when the round is prepared
	if h.gh.commentCalls != 1 {
		t.Fatalf("comment calls at initial dispatch: %d, want 1", h.gh.commentCalls)
	}
	h.run(false)
	h.rowState(QitemID("acme", "board", 48, 0), "in-progress")
	h.run(false)
	if h.gh.commentCalls != 1 {
		t.Fatalf("comment calls while running: %d", h.gh.commentCalls-1)
	}
	h.rowState(QitemID("acme", "board", 48, 0), "done")
	h.gh.commentErr = errors.New("boom")
	h.run(false)
	if e := h.entry(48); !strings.HasPrefix(e.Wait, waitCommErr) {
		t.Fatalf("wait %q", e.Wait)
	}
}

func TestHandoffQitemIDDeterministicAndBounded(t *testing.T) {
	a := HandoffQitemID("dbehdrhs", "lollolgameboard", 19, 7165332220)
	if a != HandoffQitemID("DBEHDRHS", "lollolgameboard", 19, 7165332220) {
		t.Fatal("not case-insensitive")
	}
	if !strings.HasSuffix(a, "-19-h7165332220") || a == QitemID("dbehdrhs", "lollolgameboard", 19, 1) {
		t.Fatalf("id %s", a)
	}
	long := HandoffQitemID(strings.Repeat("o", 80), strings.Repeat("r", 80), 123456, 99999999999)
	if len(long) > MaxIDLen || !strings.HasSuffix(long, "-123456-h99999999999") {
		t.Fatalf("long id %d %s", len(long), long)
	}
	if h, ok := ParseHandoff(ghclient.Comment{ID: 1, Body: "x <!-- pm-handoff: v2 to=agent:dev key=bdad77eba370ea46 -->"}); !ok || h.To != "agent:dev" {
		t.Fatalf("parse v2: %+v %v", h, ok)
	}
	if _, ok := ParseHandoff(ghclient.Comment{ID: 1, Body: "<!-- pm-handoff: bdad77eba370ea46 -->"}); ok {
		t.Fatal("old marker accepted")
	}
}

// Review of #19: consumption must not depend on clock agreement between this
// host and GitHub. GitHub 30s AHEAD + redispatch right after the handoff must
// not create a second row for the same handoff (was rev→rev duplicate).
func TestClockSkewRedispatchNoDuplicate(t *testing.T) {
	for _, fetchFails := range []bool{false, true} {
		t.Run(fmt.Sprintf("redispatchFetchFails=%v", fetchFails), func(t *testing.T) {
			h := newRoundHarness(t)
			h.ghSkew = 30 * time.Second
			h.setIssue(60, "READY", "agent:dev")
			h.run(false)
			h.rowState(QitemID("acme", "board", 60, 0), "done")
			cid := h.handoff(60, "agent:reviewer")
			if fetchFails {
				h.gh.commentErr = errors.New("github 503")
			}
			msg, err := h.orchR(false).RedispatchCtx(context.Background(), "60")
			if err != nil {
				t.Fatal(err)
			}
			h.gh.commentErr = nil
			h.run(false)
			ids := h.rowIDs()
			if len(ids) != 2 || h.rig.rows[ids[1]].Dest != seatRev {
				t.Fatalf("rows %v (msg %q)", ids, msg)
			}
			h.rowState(ids[1], "done") // reviewer done without any new handoff
			for i := 0; i < 3; i++ {
				h.run(false)
			}
			if n := h.rig.rowCount(); n != 2 || h.rig.rows[HandoffQitemID("acme", "board", 60, cid)] != nil {
				t.Fatalf("duplicate round for an already redispatched handoff: rows %v", h.rowIDs())
			}
			if e := h.entry(60); e.HandoffSeenID != cid || e.Wait != waitNoHand {
				t.Fatalf("seen %d wait %q", e.HandoffSeenID, e.Wait)
			}
		})
	}
}

// GitHub 30s BEHIND: a handoff posted right after the dispatch has a
// created_at earlier than the local dispatch time; it must still count.
func TestClockSkewFastHandoffNotMissed(t *testing.T) {
	h := newRoundHarness(t)
	h.ghSkew = -30 * time.Second
	h.setIssue(61, "READY", "agent:dev")
	h.run(false)
	id0 := QitemID("acme", "board", 61, 0)
	cid := h.handoff(61, "agent:reviewer") // created_at < DispatchedAt (local)
	h.rowState(id0, "done")
	h.run(false)
	if ids := h.rowIDs(); len(ids) != 2 || ids[1] != HandoffQitemID("acme", "board", 61, cid) {
		t.Fatalf("fast handoff missed: rows %v wait %q", ids, h.entry(61).Wait)
	}
	// and the auto round itself is watermarked by id: one more poll, no more rows
	h.rowState(HandoffQitemID("acme", "board", 61, cid), "done")
	h.run(false)
	if n := h.rig.rowCount(); n != 2 {
		t.Fatalf("rows %d", n)
	}
}

// State written by the previous (time-based) binary converts once to an id
// watermark, keeps already-consumed handoffs consumed, and round numbers
// continue from the legacy round (no 3 → 2).
func TestTimeBasedStateMigratesToWatermark(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(62, "READY", "agent:reviewer")
	h.run(false)
	h.rowState(QitemID("acme", "board", 62, 0), "done")
	old := h.handoff(62, "agent:reviewer") // made before the "upgrade"
	st := h.state()
	e := st.Issues[Key("acme", "board", 62)]
	// what the time-based binary left: a legacy round N=3, baseline time, no id mark
	e.PrevQitemIDs = []string{"qitem-old-a", "qitem-old-b"}
	e.Rounds = []store.Round{{N: 3, Via: "legacy", Seat: seatRev, QitemID: e.QitemID, At: e.DispatchedAt, QueueState: "done", Started: true}}
	e.HandoffBaselineAt, e.HandoffMarked, e.HandoffSeenID = h.now(), 0, 0
	if err := (store.Store{Dir: h.cfg.StateDir}).Save(st); err != nil {
		t.Fatal(err)
	}
	h.run(false)
	e = h.entry(62)
	if h.rig.rowCount() != 1 || e.HandoffSeenID != old || !marked(e) || !strings.Contains(e.Wait, "기준선으로 소비됨") {
		t.Fatalf("migration: rows %d seen %d marked %v wait %q", h.rig.rowCount(), e.HandoffSeenID, marked(e), e.Wait)
	}
	h.handoff(62, "agent:dev")
	h.run(false)
	e = h.entry(62)
	if h.rig.rowCount() != 2 || len(e.Rounds) != 2 || e.Rounds[1].N != 4 {
		t.Fatalf("after migration: rows %d rounds %+v", h.rig.rowCount(), e.Rounds)
	}
}

// A failed watermark fetch delays the initial dispatch instead of guessing.
func TestInitialDispatchWaitsForWatermark(t *testing.T) {
	h := newRoundHarness(t)
	h.setIssue(63, "READY", "agent:dev")
	h.gh.commentErr = errors.New("github 503")
	h.run(false)
	if e := h.entry(63); h.rig.rowCount() != 0 || e.State != store.Pending || !strings.Contains(e.Reason, "댓글 조회 실패") {
		t.Fatalf("rows %d state %s reason %q", h.rig.rowCount(), e.State, e.Reason)
	}
	h.gh.commentErr = nil
	h.run(false)
	if h.rig.rowCount() != 1 {
		t.Fatalf("rows %d after recovery", h.rig.rowCount())
	}
}
