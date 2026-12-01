package core

import (
	"context"
	"encoding/json"
	"fmt"
	"sync"
	"testing"
	"time"

	"lollolfc.local/agent-orchestrator/internal/config"
	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/logx"
	"lollolfc.local/agent-orchestrator/internal/rigq"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// fakeRig mimics rig 0.7.7 create/show semantics through the Runner
// interface, so argument construction is exercised too:
//   - create with an existing id and the same source+destination returns the
//     existing row (no second row); different source/destination → 409
//     qitem_id_reuse (exit 1).
//   - show of a missing id → qitem_not_found (exit 1).
type fakeRow struct {
	ID, Source, Dest, Body, Priority, State, ClosureReason, ClosureRequiredAt string
}

type fakeRig struct {
	mu          sync.Mutex
	rows        map[string]*fakeRow
	createCalls []string // ids, in call order
	inserts     int
	sends       []string // #35: "session|message" for rig send
	sendFail    bool
	// behaviors (consumed per create call)
	dropBeforeCommit int           // return timeout-like unknown, NOT committed
	loseAfterCommit  int           // commit, then return unknown
	refuseCode       string        // structured refusal on every create
	createDelay      time.Duration // sleep (ctx-aware) before handling create
	showUnknown      bool
	alwaysUnknown    bool
}

func newFakeRig() *fakeRig { return &fakeRig{rows: map[string]*fakeRow{}} }

func flagMap(args []string) map[string]string {
	m := map[string]string{}
	for i := 0; i < len(args); i++ {
		if len(args[i]) > 2 && args[i][:2] == "--" {
			if i+1 < len(args) && (len(args[i+1]) < 2 || args[i+1][:2] != "--") {
				m[args[i][2:]] = args[i+1]
				i++
			} else {
				m[args[i][2:]] = "true"
			}
		}
	}
	return m
}

func (f *fakeRig) Run(ctx context.Context, args []string, stdin []byte) ([]byte, []byte, int, error) {
	if len(args) == 3 && args[0] == "send" { // #35
		f.mu.Lock()
		defer f.mu.Unlock()
		if f.sendFail {
			return nil, []byte("session not found"), 1, nil
		}
		f.sends = append(f.sends, args[1]+"|"+args[2])
		return []byte("sent"), nil, 0, nil
	}
	if len(args) < 2 || args[0] != "queue" {
		return nil, []byte("bad args"), 1, nil
	}
	switch args[1] {
	case "create":
		if f.createDelay > 0 {
			select {
			case <-ctx.Done():
				return nil, nil, -1, ctx.Err()
			case <-time.After(f.createDelay):
			}
		}
		f.mu.Lock()
		defer f.mu.Unlock()
		fl := flagMap(args[2:])
		id := fl["id"]
		f.createCalls = append(f.createCalls, id)
		if id == "" || fl["body-file"] != "-" || fl["json"] != "true" || fl["full"] != "true" {
			return []byte(`{"error":"test_bad_args"}`), nil, 1, nil
		}
		if f.alwaysUnknown {
			return nil, []byte("daemon unreachable"), 1, nil
		}
		if f.dropBeforeCommit > 0 {
			f.dropBeforeCommit--
			return nil, nil, -1, context.DeadlineExceeded
		}
		if f.refuseCode != "" {
			return []byte(fmt.Sprintf(`{"error":%q}`, f.refuseCode)), nil, 1, nil
		}
		if ex, ok := f.rows[id]; ok {
			if ex.Source != fl["source"] || ex.Dest != fl["destination"] {
				return []byte(`{"error":"qitem_id_reuse"}`), nil, 1, nil
			}
			return f.rowJSON(ex), nil, 0, nil
		}
		r := &fakeRow{ID: id, Source: fl["source"], Dest: fl["destination"], Body: string(stdin), Priority: fl["priority"], State: "pending"}
		f.rows[id] = r
		f.inserts++
		if f.loseAfterCommit > 0 {
			f.loseAfterCommit--
			return nil, []byte("socket hang up"), 1, nil
		}
		return f.rowJSON(r), nil, 0, nil
	case "show":
		f.mu.Lock()
		defer f.mu.Unlock()
		if f.showUnknown {
			return nil, []byte("timeout"), 1, nil
		}
		r, ok := f.rows[args[2]]
		if !ok {
			return []byte(`{"error":"qitem_not_found","hint":"x"}`), nil, 1, nil
		}
		return f.rowJSON(r), nil, 0, nil
	}
	return nil, nil, 1, nil
}

func (f *fakeRig) rowJSON(r *fakeRow) []byte {
	b, _ := json.Marshal(map[string]any{"qitemId": r.ID, "state": r.State, "destinationSession": r.Dest,
		"sourceSession": r.Source, "closureReason": nilIfEmpty(r.ClosureReason), "closureRequiredAt": nilIfEmpty(r.ClosureRequiredAt)})
	return b
}

func nilIfEmpty(s string) any {
	if s == "" {
		return nil
	}
	return s
}

func (f *fakeRig) rowCount() int { f.mu.Lock(); defer f.mu.Unlock(); return len(f.rows) }

// fakeGH serves a fixed issue list per repo, plus per-issue comments.
type fakeGH struct {
	mu           sync.Mutex
	issues       map[string][]ghclient.Issue
	err          error
	calls        int
	comments     map[int][]ghclient.Comment
	commentCalls int
	commentErr   error

	// #24: label events, API lag (hidden ids per id space) and page failures.
	events         map[int][]ghclient.Event
	eventCalls     int
	eventErr       error
	eventFailNext  int // the next N event listings fail (e.g. page 2 error)
	hiddenComments map[int64]bool
	hiddenEvents   map[int64]bool
	staleList      map[int][]string // #24 v4: the list shows old labels (list → events race)

	// #35: closed issues (keep their labels; ListReady skips them like GitHub's state=open).
	closed      map[int]ghclient.Issue
	closedCalls int
	closedErr   error
}

// close marks issue n closed (labels kept) at t with reason/by.
func (g *fakeGH) close(n int, t time.Time, reason, by string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.closed == nil {
		g.closed = map[int]ghclient.Issue{}
	}
	for _, iss := range g.issues["acme/board"] {
		if iss.Number == n {
			iss.State, iss.ClosedAt, iss.StateReason, iss.ClosedBy, iss.UpdatedAt = "closed", t, reason, by, t
			g.closed[n] = iss
		}
	}
}

// reopen removes the closure.
func (g *fakeGH) reopen(n int) { g.mu.Lock(); defer g.mu.Unlock(); delete(g.closed, n) }

// ListClosed: closed issues updated since (no closed_by, like the list API).
func (g *fakeGH) ListClosed(ctx context.Context, owner, repo string, since time.Time) ([]ghclient.Issue, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.closedCalls++
	if g.closedErr != nil {
		return nil, g.closedErr
	}
	var out []ghclient.Issue
	for _, iss := range g.closed {
		if iss.Owner+"/"+iss.Repo == owner+"/"+repo && !iss.UpdatedAt.Before(since) {
			iss.ClosedBy = ""
			out = append(out, iss)
		}
	}
	return out, nil
}

// GetIssue returns the current issue (any labels), like GET /issues/N.
func (g *fakeGH) GetIssue(ctx context.Context, owner, repo string, number int) (ghclient.Issue, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if c, ok := g.closed[number]; ok {
		return c, nil
	}
	for _, iss := range g.issues[owner+"/"+repo] {
		if iss.Number == number {
			iss.Labels = append([]string(nil), iss.Labels...)
			iss.State = "open"
			return iss, nil
		}
	}
	return ghclient.Issue{}, fmt.Errorf("github: HTTP 404: not found")
}

func (g *fakeGH) ListEvents(ctx context.Context, owner, repo string, number int) ([]ghclient.Event, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.eventCalls++
	if g.eventErr != nil {
		return nil, g.eventErr
	}
	if g.eventFailNext > 0 {
		g.eventFailNext--
		return nil, fmt.Errorf("github: HTTP 502: events page 2")
	}
	var out []ghclient.Event
	for _, ev := range g.events[number] {
		if !g.hiddenEvents[ev.ID] {
			out = append(out, ev)
		}
	}
	return out, nil
}

func (g *fakeGH) ListComments(ctx context.Context, owner, repo string, number int, since time.Time) ([]ghclient.Comment, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.commentCalls++
	if g.commentErr != nil {
		return nil, g.commentErr
	}
	var out []ghclient.Comment
	for _, c := range g.comments[number] {
		if g.hiddenComments[c.ID] {
			continue
		}
		if since.IsZero() || !c.CreatedAt.Before(since) {
			out = append(out, c)
		}
	}
	return out, nil
}

func (g *fakeGH) ListReady(ctx context.Context, owner, repo, label string) ([]ghclient.Issue, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.calls++
	if g.err != nil {
		return nil, g.err
	}
	var out []ghclient.Issue
	for _, iss := range g.issues[owner+"/"+repo] {
		if _, closed := g.closed[iss.Number]; closed {
			continue // GitHub's state=open
		}
		if st, ok := g.staleList[iss.Number]; ok {
			iss.Labels = st
		}
		if hasLabel(iss.Labels, label) { // like GitHub's labels= filter
			iss.Labels = append([]string(nil), iss.Labels...)
			out = append(out, iss)
		}
	}
	return out, nil
}

func (g *fakeGH) set(repo string, iss ...ghclient.Issue) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.issues[repo] = iss
}

func testConfig(dir string) *config.Config {
	c := &config.Config{
		Repos:          []string{"acme/board"},
		SourceSession:  "orchestrator@lollolfc",
		AssigneeSeats:  map[string]string{"dev-gh": "dev-developer@lollolfc", "rev-gh": "product-reviewer@lollolfc", "dev-alt": "dev-developer@lollolfc"},
		RoleLabelSeats: map[string]string{"agent:dev": "dev-developer@lollolfc", "agent:reviewer": "product-reviewer@lollolfc", "agent:pm": "pm-lead@lollolfc"},
		StateDir:       dir + "/state",
		LogDir:         dir + "/logs",
		MaxAttempts:    3,
	}
	c.Defaults()
	c.RigTimeout.Duration = 200 * time.Millisecond
	c.BackoffBase.Duration = time.Millisecond
	c.BackoffMax.Duration = 4 * time.Millisecond
	return c
}

func issue(n int, assignees []string, labels ...string) ghclient.Issue {
	return ghclient.Issue{Owner: "acme", Repo: "board", Number: n, Title: fmt.Sprintf("issue %d", n),
		Body: "spec body", HTMLURL: fmt.Sprintf("https://github.com/acme/board/issues/%d", n),
		Labels: append([]string{"READY"}, labels...), Assignees: assignees, UpdatedAt: time.Unix(1700000000, 0)}
}

type harness struct {
	t   *testing.T
	dir string
	cfg *config.Config
	gh  *fakeGH
	rig *fakeRig
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	dir := t.TempDir()
	return &harness{t: t, dir: dir, cfg: testConfig(dir), gh: &fakeGH{issues: map[string][]ghclient.Issue{}}, rig: newFakeRig()}
}

func (h *harness) orch() *Orchestrator {
	lg, err := logx.New(h.cfg.LogDir, logx.NewRedactor())
	if err != nil {
		h.t.Fatal(err)
	}
	return &Orchestrator{Cfg: h.cfg, GH: h.gh, Rig: rigq.Client{Runner: h.rig}, Store: store.Store{Dir: h.cfg.StateDir}, Log: lg,
		Sleep: func(ctx context.Context, d time.Duration) error { return ctx.Err() }}
}

func (h *harness) runOnce() Report {
	h.t.Helper()
	rep, err := h.orch().RunOnce(context.Background(), false)
	if err != nil {
		h.t.Fatalf("RunOnce: %v", err)
	}
	return rep
}

func (h *harness) state() *store.State {
	h.t.Helper()
	st, err := store.Store{Dir: h.cfg.StateDir}.Load()
	if err != nil {
		h.t.Fatal(err)
	}
	return st
}

func (h *harness) entry(n int) *store.Entry {
	return h.state().Issues[Key("acme", "board", n)]
}
