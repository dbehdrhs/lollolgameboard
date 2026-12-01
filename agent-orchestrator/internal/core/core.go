// Package core runs one orchestration cycle: list READY issues, route them,
// create queue rows exactly once (stable --id), and track their state.
//
// Duplicate prevention layers (SPEC §5):
//  1. Deterministic qitem id passed as `rig queue create --id`; the rig daemon
//     absorbs a same-id create with the same source/destination and returns
//     the existing row (docs/rig-interface.md).
//  2. flock on state/orchestrator.lock; a busy lock skips the cycle, never
//     takes over.
//  3. "dispatching" is persisted before each send; leftovers and unknown
//     outcomes are reconciled with `rig queue show` and resent with the same id
//     and the persisted payload.
package core

import (
	"context"
	"errors"
	"fmt"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"lollolfc.local/agent-orchestrator/internal/config"
	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/lock"
	"lollolfc.local/agent-orchestrator/internal/logx"
	"lollolfc.local/agent-orchestrator/internal/rigq"
	"lollolfc.local/agent-orchestrator/internal/store"
)

// LockFile inside the state dir.
const LockFile = "orchestrator.lock"

// Orchestrator wires dependencies. All are injectable for tests.
type Orchestrator struct {
	Cfg   *config.Config
	GH    ghclient.Lister
	Rig   rigq.Client
	Store store.Store
	Log   *logx.Logger
	Now   func() time.Time
	Sleep func(ctx context.Context, d time.Duration) error
	// SeatIdentity is the managed-seat identity of the calling shell
	// (OPENRIG_SESSION_NAME), empty in an external shell.
	SeatIdentity string

	// Comments lists handoff comments for automatic rounds (#19). nil turns
	// automatic rounds off (manual redispatch only).
	Comments ghclient.CommentLister
	// Events lists label events for label / needs-user rounds (#24). nil
	// turns those two signals off (handoff comments only, as in #19).
	Events ghclient.EventLister
	// Issues re-reads one issue to confirm its labels before a round is
	// made (#24 v4). nil = use the labels of this poll's list.
	Issues ghclient.IssueGetter
	// SignalGrace: GitHub-time window after a round's trigger that belongs to
	// the same burst of edits (0 = DefaultSignalGrace). #24 mode only.
	SignalGrace time.Duration
	// Labels writes READY → in-progress label swaps. nil = label sync off
	// (no write token configured).
	Labels     ghclient.LabelWriter
	labelReady bool
	// Closed lists closed issues for the closure notice (#35). nil = off.
	Closed ghclient.ClosedLister
}

// ErrSeatIdentity: running inside a managed seat whose identity differs
// from source_session. rig would record the seat as source, so the same
// --id would conflict (qitem_id_reuse) with rows created from the
// configured source, and the provenance would be wrong. Refuse instead.
var ErrSeatIdentity = errors.New("seat identity mismatch")

// CheckSeatIdentity enforces that rows are created only under the configured
// source: from an external shell, or from the seat named in source_session.
func CheckSeatIdentity(seat, source string) error {
	if seat == "" || seat == source {
		return nil
	}
	return fmt.Errorf("%w: this shell is managed seat %q but source_session is %q; "+
		"run from an external (non-seat) shell, or set source_session to %q for every run", ErrSeatIdentity, seat, source, seat)
}

// Report summarizes a cycle.
type Report struct {
	Skipped    bool // lock busy
	Fetched    int
	Dispatched int
	Unrouted   int
	Held       int
	Failed     int
	Rounds     int    // automatic handoff rounds created this cycle
	LabelSync  int    // READY → in-progress swaps this cycle
	Closures   int    // closure notices sent this cycle (#35)
	Plans      []Plan // dry-run decisions
}

// Plan is one dry-run decision.
type Plan struct {
	Key, QitemID, Seat, Priority, Reason, Current string
	Held                                          bool
}

func (o *Orchestrator) now() time.Time {
	if o.Now != nil {
		return o.Now().UTC()
	}
	return time.Now().UTC()
}

func (o *Orchestrator) sleep(ctx context.Context, d time.Duration) error {
	if o.Sleep != nil {
		return o.Sleep(ctx, d)
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

func (o *Orchestrator) backoff(attempt int) time.Duration {
	d := o.Cfg.BackoffBase.Duration
	for i := 1; i < attempt && d < o.Cfg.BackoffMax.Duration; i++ {
		d *= 2
	}
	if d > o.Cfg.BackoffMax.Duration {
		d = o.Cfg.BackoffMax.Duration
	}
	return d
}

func (o *Orchestrator) lockPath() string { return filepath.Join(o.Store.Dir, LockFile) }

// withLock runs fn holding the flock. busy=true when another holder has it.
func (o *Orchestrator) withLock(fn func() error) (busy bool, err error) {
	if err := mkdir(o.Store.Dir); err != nil {
		return false, err
	}
	lk, err := lock.TryAcquire(o.lockPath())
	if errors.Is(err, lock.ErrBusy) {
		return true, nil
	}
	if err != nil {
		return false, err
	}
	defer lk.Release()
	return false, fn()
}

// fetchAll lists READY issues for every repo with bounded retries.
// A repo that keeps failing is logged and skipped for this cycle.
func (o *Orchestrator) fetchAll(ctx context.Context) ([]ghclient.Issue, error) {
	var all []ghclient.Issue
	var firstErr error
	for _, r := range o.Cfg.Repos {
		owner, repo, _ := config.SplitRepo(r)
		var issues []ghclient.Issue
		var err error
		for attempt := 1; ; attempt++ {
			cctx, cancel := context.WithTimeout(ctx, o.Cfg.GitHubTimeout.Duration)
			issues, err = o.GH.ListReady(cctx, owner, repo, o.Cfg.ReadyLabel)
			cancel()
			if err == nil || !ghclient.IsTransient(err) || attempt >= o.Cfg.MaxAttempts || ctx.Err() != nil {
				break
			}
			o.Log.Log(logx.Warn, "github_retry", "", err.Error(), map[string]string{"repo": r, "attempt": strconv.Itoa(attempt)})
			if serr := o.sleep(ctx, o.backoff(attempt)); serr != nil {
				err = serr
				break
			}
		}
		if err != nil {
			o.Log.Log(logx.Error, "github_list_failed", "", err.Error(), map[string]string{"repo": r})
			if firstErr == nil {
				firstErr = fmt.Errorf("list %s: %w", r, err)
			}
			continue
		}
		o.Log.Log(logx.Info, "github_listed", "", "", map[string]string{"repo": r, "count": strconv.Itoa(len(issues))})
		all = append(all, issues...)
	}
	return all, firstErr
}

// RunOnce performs one cycle. dryRun lists and routes only: no lock, no
// queue calls, no state writes.
func (o *Orchestrator) RunOnce(ctx context.Context, dryRun bool) (Report, error) {
	if dryRun {
		return o.dryRun(ctx)
	}
	var rep Report
	busy, err := o.withLock(func() error {
		var e error
		rep, e = o.cycle(ctx)
		return e
	})
	if busy {
		o.Log.Log(logx.Warn, "lock_busy", "", "another orchestrator holds the lock; skipping this cycle", nil)
		return Report{Skipped: true}, nil
	}
	return rep, err
}

func (o *Orchestrator) dryRun(ctx context.Context) (Report, error) {
	st, err := o.Store.Load()
	if err != nil {
		return Report{}, err
	}
	issues, ferr := o.fetchAll(ctx)
	rep := Report{Fetched: len(issues)}
	for _, iss := range issues {
		key := Key(iss.Owner, iss.Repo, iss.Number)
		p := Plan{Key: key}
		if e := st.Issues[key]; e != nil {
			p.Current = e.State
			p.QitemID = e.QitemID
		}
		d := Route(o.Cfg, iss)
		p.Seat, p.Priority, p.Reason, p.Held = d.Seat, d.Priority, d.Reason, d.Held
		if p.QitemID == "" && d.Reason == "" {
			p.QitemID = QitemID(iss.Owner, iss.Repo, iss.Number, 0)
		}
		rep.Plans = append(rep.Plans, p)
	}
	return rep, ferr
}

func (o *Orchestrator) cycle(ctx context.Context) (Report, error) {
	var rep Report
	if err := CheckSeatIdentity(o.SeatIdentity, o.Cfg.SourceSession); err != nil {
		o.Log.Log(logx.Error, "seat_identity_refused", "", err.Error(), nil)
		return rep, err
	}
	st, err := o.Store.Load()
	if err != nil {
		o.Log.Log(logx.Error, "state_load_failed", "", err.Error(), nil)
		return rep, err
	}
	save := func() error {
		if err := o.Store.Save(st); err != nil {
			o.Log.Log(logx.Error, "state_save_failed", "", err.Error(), nil)
			return err
		}
		return nil
	}

	issues, ferr := o.fetchAll(ctx)
	rep.Fetched = len(issues)
	// visible: issues confirmed open+READY in THIS poll, with their current
	// routing. Only these may receive a create.
	visible := map[string]Decision{}
	visIss := map[string]ghclient.Issue{}
	for _, e := range st.Issues {
		o.baseline(e)
	}
	// #24: the first poll of the new binary consumes all label events so far
	// for every entry that already has a row (retried until it succeeds).
	o.baselineEventsAll(ctx, st)

	for _, iss := range issues {
		if ctx.Err() != nil {
			break
		}
		key := Key(iss.Owner, iss.Repo, iss.Number)
		if _, dup := visible[key]; dup {
			continue
		}
		if iss.State == "closed" { // #35: a closed issue never gets a round, whatever its labels
			continue
		}
		d := Route(o.Cfg, iss)
		visible[key] = d
		visIss[key] = iss
		e := st.Issues[key]
		now := o.now()
		if e == nil {
			e = &store.Entry{Key: key, Owner: iss.Owner, Repo: iss.Repo, Number: iss.Number, FirstSeen: now}
			st.Issues[key] = e
		}
		e.Title, e.URL, e.Labels, e.Assignees = iss.Title, iss.HTMLURL, iss.Labels, iss.Assignees

		switch {
		case e.State == store.Dispatched || e.State == store.Failed:
			// Dispatched: tracked below; never re-created on edit or re-label.
			// Failed: waits for an explicit `retry`.
			continue
		case e.State == store.Dispatching || (e.State == store.Pending && e.Payload != nil):
			continue // resumed in the pass below, with guards
		}
		if d.Held {
			if e.State != store.Held {
				o.Log.Log(logx.Info, "held", key, "label "+d.Reason+" present; waiting for removal", nil)
			}
			e.State, e.Reason, e.UpdatedAt = store.Held, "held:"+d.Reason, now
			rep.Held++
			continue
		}
		if d.Reason != "" {
			if e.State != store.Unrouted || e.Reason != d.Reason {
				o.Log.Log(logx.Warn, "unrouted", key, d.Reason, nil)
			}
			e.State, e.Reason, e.UpdatedAt = store.Unrouted, d.Reason, now
			rep.Unrouted++
			continue
		}
		// Every handoff comment and label event that exists before this round
		// is prepared is consumed (by id). Without both watermarks the round is
		// not sent yet.
		// Comments are required. Events are only needed for rounds after a
		// row exists: if they fail here the round is still sent and the
		// event baseline is taken on a later poll (baselineEventsAll).
		if o.Comments != nil && !o.fullyMarked(e) {
			comments, cerr := o.fetchComments(ctx, iss.Owner, iss.Repo, iss.Number)
			if cerr != nil {
				o.Log.Log(logx.Warn, "signals_failed", key, "comments: "+cerr.Error(), nil)
				e.State, e.Reason, e.UpdatedAt = store.Pending, "댓글 조회 실패(인계 기준점); 다음 폴링에서 배정", now
				continue
			}
			sig, evOK := signals{comments: comments}, true
			if o.Events != nil {
				evs, eerr := o.fetchEvents(ctx, iss.Owner, iss.Repo, iss.Number)
				if eerr != nil {
					o.Log.Log(logx.Warn, "events_failed", key, "first dispatch continues; baseline later: "+eerr.Error(), nil)
					evOK = false
				}
				sig.events = evs
			}
			o.consume(e, sig, evOK, time.Time{})
			if !evOK {
				// GitHub's updated_at (server time, from this poll's issue
				// list) bounds every label event so far; the later baseline
				// consumes only events up to it, so changes made after this
				// poll still count.
				cut := horizon(signals{comments: comments})
				if iss.UpdatedAt.After(cut) {
					cut = iss.UpdatedAt
				}
				e.EventCutPending = cut
			}
			o.Log.Log(logx.Info, "handoff_watermark", key, "round prepared", map[string]string{
				"seen_id": strconv.FormatInt(e.HandoffSeenID, 10), "event_seen_id": strconv.FormatInt(e.EventSeenID, 10)})
		}
		id := QitemID(iss.Owner, iss.Repo, iss.Number, e.Generation)
		e.Seat, e.Priority, e.QitemID, e.Reason, e.Wait = d.Seat, d.Priority, id, "", ""
		e.Payload = o.payload(iss, e, d, id)
		via := "initial"
		if e.Generation > 0 {
			via = "redispatch"
		}
		recordRound(e, via, now)
		e.State, e.Attempts, e.UpdatedAt = store.Pending, 0, now
		if err := save(); err != nil {
			return rep, err
		}
		if err := o.dispatch(ctx, e, save); err != nil {
			return rep, err
		}
	}

	// Resume pass: "dispatching" leftovers (crash, timeout, cancel, retry) and
	// prepared payloads. A row may already exist, so always look first. A new
	// create is sent only when the issue is READY in this poll AND still routes
	// to the payload's seat; otherwise the entry waits (show-only).
	for _, e := range st.Sorted() {
		if ctx.Err() != nil {
			break
		}
		if e.State != store.Dispatching && !(e.State == store.Pending && e.Payload != nil) {
			continue
		}
		if err := o.resume(ctx, e, visible, save); err != nil {
			return rep, err
		}
	}

	o.track(ctx, st)
	// #35: closed tracked issues → one PM row (+ one line to the seat holding an open row).
	rep.Closures = o.closures(ctx, st, visible, save)

	// Rounds (#19): label sync for claimed rounds, then the next round for
	// finished ones. Both only for dispatched entries.
	for _, e := range st.Sorted() {
		if ctx.Err() != nil || e.State != store.Dispatched {
			continue
		}
		d, vis := visible[e.Key]
		if ferr == nil { // a failed listing must not look like "READY removed"
			rep.LabelSync += o.syncLabels(ctx, e, visIss[e.Key], vis, d)
		}
		if !vis {
			e.Wait = ""
			continue
		}
		before := len(e.Rounds)
		if err := o.nextRound(ctx, visIss[e.Key], e, d, save); err != nil {
			return rep, err
		}
		if len(e.Rounds) > before {
			rep.Rounds++
		}
	}
	for _, e := range st.Issues {
		switch e.State {
		case store.Dispatched:
			if !e.DispatchedAt.IsZero() && !e.DispatchedAt.Before(o.cycleStart(ctx)) {
				rep.Dispatched++
			}
		case store.Failed:
			rep.Failed++
		}
	}
	if err := save(); err != nil {
		return rep, err
	}
	if ferr != nil {
		return rep, ferr
	}
	return rep, ctx.Err()
}

// payload builds the create request for one round.
func (o *Orchestrator) payload(iss ghclient.Issue, e *store.Entry, d Decision, id string) *rigq.CreateRequest {
	tags := append([]string{}, o.Cfg.Tags...)
	tags = append(tags, "source:agent-orchestrator")
	return &rigq.CreateRequest{
		QitemID: id, Source: o.Cfg.SourceSession, Destination: d.Seat, Priority: d.Priority,
		Summary: Summary(iss), Body: BuildBody(iss, e.Key, id, e.Generation),
		Tags: tags, Mission: o.Cfg.Mission,
	}
}

type cycleStartKey struct{}

// WithCycleStart annotates ctx so the report counts only this cycle's dispatches.
func WithCycleStart(ctx context.Context, t time.Time) context.Context {
	return context.WithValue(ctx, cycleStartKey{}, t)
}

func (o *Orchestrator) cycleStart(ctx context.Context) time.Time {
	if t, ok := ctx.Value(cycleStartKey{}).(time.Time); ok {
		return t
	}
	return time.Time{}
}

func (o *Orchestrator) resume(ctx context.Context, e *store.Entry, visible map[string]Decision, save func() error) error {
	if e.QitemID != "" {
		if r := o.show(ctx, e.QitemID); r.Outcome == rigq.OK {
			o.markDispatched(e, r.Row, "reconcile")
			return save()
		}
	}
	d, ok := visible[e.Key]
	hold := ""
	switch {
	case !ok:
		hold = "not READY/visible in this poll; create withheld (show-only)"
	case d.Held:
		hold = "now held:" + d.Reason + "; create withheld until the label is removed"
	case d.Reason != "":
		hold = "now unrouted (" + d.Reason + "); create withheld"
	case e.Payload == nil:
		hold = "no persisted payload"
	case d.Seat != e.Payload.Destination:
		hold = "routing changed (" + e.Payload.Destination + " → " + d.Seat + "); create withheld — the same id cannot change seat; inspect, then redispatch"
	}
	if hold != "" {
		if e.Reason != hold {
			o.Log.Log(logx.Warn, "resume_withheld", e.Key, hold, map[string]string{"qitem_id": e.QitemID})
		}
		e.Reason = hold
		return save()
	}
	e.Reason = ""
	return o.dispatchSend(ctx, e, save)
}

func (o *Orchestrator) markDispatched(e *store.Entry, row rigq.Row, via string) {
	now := o.now()
	e.State, e.Reason, e.LastError = store.Dispatched, "", ""
	e.DispatchedAt, e.CheckedAt, e.UpdatedAt = now, now, now
	e.QueueState, e.ClosureReason, e.ClosureRequiredAt = row.State, row.ClosureReason, row.ClosureRequiredAt
	noteRound(e)
	f := map[string]string{"qitem_id": e.QitemID, "seat": e.Seat, "priority": e.Priority, "via": via, "attempts": strconv.Itoa(e.Attempts)}
	if row.DestinationSession != "" && e.Seat != "" && row.DestinationSession != e.Seat {
		o.Log.Log(logx.Warn, "destination_mismatch", e.Key, "row destination differs from routed seat", map[string]string{"row": row.DestinationSession, "seat": e.Seat})
	}
	o.Log.Log(logx.Info, "dispatched", e.Key, "", f)
}

// dispatch sends the persisted payload with its fixed id until success,
// permanent refusal, or max_attempts.
func (o *Orchestrator) dispatch(ctx context.Context, e *store.Entry, save func() error) error {
	if e.Payload == nil || e.QitemID == "" {
		e.State, e.Reason = store.Failed, "internal: no payload persisted"
		o.Log.Log(logx.Error, "dispatch_failed", e.Key, e.Reason, nil)
		return save()
	}
	return o.dispatchSend(ctx, e, save)
}

// dispatchSend is the send/retry loop; callers have already reconciled.
func (o *Orchestrator) dispatchSend(ctx context.Context, e *store.Entry, save func() error) error {
	for {
		if e.Attempts >= o.Cfg.MaxAttempts {
			e.State = store.Failed
			e.Reason = fmt.Sprintf("max_attempts (%d) reached; last error: %s", o.Cfg.MaxAttempts, e.LastError)
			e.UpdatedAt = o.now()
			o.Log.Log(logx.Error, "dispatch_failed", e.Key, e.Reason, map[string]string{"qitem_id": e.QitemID})
			return save()
		}
		if ctx.Err() != nil {
			return save()
		}
		e.State = store.Dispatching
		e.Attempts++
		e.UpdatedAt = o.now()
		// Durable before the external call: a crash after this point is
		// reconciled by id on the next run.
		if err := save(); err != nil {
			return err
		}
		cctx, cancel := context.WithTimeout(ctx, o.Cfg.RigTimeout.Duration)
		r := o.Rig.Create(cctx, *e.Payload)
		cancel()
		switch {
		case r.Outcome == rigq.OK:
			o.markDispatched(e, r.Row, "create")
			return save()
		case r.Permanent():
			e.State = store.Failed
			e.LastError = r.ErrorCode + ": " + r.Detail
			e.Reason = "refused by rig: " + r.ErrorCode
			e.UpdatedAt = o.now()
			o.Log.Log(logx.Error, "dispatch_refused", e.Key, e.LastError, map[string]string{"qitem_id": e.QitemID})
			return save()
		}
		e.LastError = describe(r)
		o.Log.Log(logx.Warn, "dispatch_retry", e.Key, e.LastError, map[string]string{"qitem_id": e.QitemID, "attempt": strconv.Itoa(e.Attempts)})
		if r.Outcome == rigq.Unknown {
			if s := o.show(ctx, e.QitemID); s.Outcome == rigq.OK {
				o.markDispatched(e, s.Row, "reconcile")
				return save()
			}
		}
		if err := save(); err != nil {
			return err
		}
		if e.Attempts >= o.Cfg.MaxAttempts {
			continue // marks failed at loop top
		}
		if err := o.sleep(ctx, o.backoff(e.Attempts)); err != nil {
			return save() // stays "dispatching"; next run reconciles
		}
	}
}

func describe(r rigq.Result) string {
	kind := map[rigq.Outcome]string{rigq.Unknown: "unknown outcome", rigq.Refused: "refused", rigq.NotFound: "not found"}[r.Outcome]
	s := kind
	if r.ErrorCode != "" {
		s += " " + r.ErrorCode
	}
	if r.Detail != "" {
		s += ": " + r.Detail
	}
	return s
}

func (o *Orchestrator) show(ctx context.Context, id string) rigq.Result {
	cctx, cancel := context.WithTimeout(ctx, o.Cfg.RigTimeout.Duration)
	defer cancel()
	return o.Rig.Show(cctx, id)
}

// track refreshes queue state for dispatched, non-terminal rows and flags
// overdue work. It never creates rows.
func (o *Orchestrator) track(ctx context.Context, st *store.State) {
	for _, e := range st.Sorted() {
		if ctx.Err() != nil {
			return
		}
		if e.State != store.Dispatched || rigq.Finished(e.QueueState) {
			continue
		}
		r := o.show(ctx, e.QitemID)
		now := o.now()
		switch r.Outcome {
		case rigq.OK:
			if r.Row.State != e.QueueState {
				o.Log.Log(logx.Info, "queue_state", e.Key, e.QueueState+" -> "+r.Row.State, map[string]string{"qitem_id": e.QitemID, "closure_reason": r.Row.ClosureReason})
			}
			e.QueueState, e.ClosureReason, e.ClosureRequiredAt = r.Row.State, r.Row.ClosureReason, r.Row.ClosureRequiredAt
			e.CheckedAt = now
			noteRound(e)
		case rigq.NotFound:
			if e.QueueState != "missing" {
				o.Log.Log(logx.Warn, "queue_row_missing", e.Key, "dispatched row not found by rig queue show", map[string]string{"qitem_id": e.QitemID})
			}
			e.QueueState, e.CheckedAt = "missing", now
		default:
			o.Log.Log(logx.Warn, "queue_show_failed", e.Key, describe(r), map[string]string{"qitem_id": e.QitemID})
		}
		overdue := false
		if !rigq.Finished(e.QueueState) {
			if o.Cfg.WorkTimeout.Duration > 0 && !e.DispatchedAt.IsZero() && now.Sub(e.DispatchedAt) > o.Cfg.WorkTimeout.Duration {
				overdue = true
			}
			if t, err := time.Parse(time.RFC3339, e.ClosureRequiredAt); err == nil && now.After(t) {
				overdue = true
			}
		}
		if overdue && !e.Overdue {
			o.Log.Log(logx.Warn, "overdue", e.Key, "row not terminal past deadline; no new row created — inspect, then redispatch only if needed",
				map[string]string{"qitem_id": e.QitemID, "queue_state": e.QueueState})
		}
		e.Overdue = overdue
	}
}

// noteRound mirrors the queue state onto the current round and records
// whether the seat actually started (claimed) it.
func noteRound(e *store.Entry) {
	r := currentRound(e)
	if r == nil {
		return
	}
	r.QueueState = e.QueueState
	if e.QueueState == "in-progress" || rigq.Terminal(e.QueueState) {
		r.Started = true
	}
}

// ResolveKey finds the entry for an operator argument: "gh:o/r#N",
// "o/r#N", "#N" or "N" (the last two must be unambiguous).
func ResolveKey(st *store.State, arg string) (string, error) {
	a := strings.TrimSpace(arg)
	if strings.HasPrefix(a, "gh:") {
		a = a[3:]
	}
	if strings.Contains(a, "/") {
		i := strings.LastIndex(a, "#")
		if i < 0 {
			return "", fmt.Errorf("issue %q: want owner/repo#N", arg)
		}
		n, err := strconv.Atoi(a[i+1:])
		if err != nil {
			return "", fmt.Errorf("issue %q: bad number", arg)
		}
		owner, repo, err := config.SplitRepo(a[:i])
		if err != nil {
			return "", err
		}
		k := Key(owner, repo, n)
		if st.Issues[k] == nil {
			return "", fmt.Errorf("issue %s not in state", k)
		}
		return k, nil
	}
	n, err := strconv.Atoi(strings.TrimPrefix(a, "#"))
	if err != nil {
		return "", fmt.Errorf("issue %q: want N, #N or owner/repo#N", arg)
	}
	var found []string
	for k, e := range st.Issues {
		if e.Number == n {
			found = append(found, k)
		}
	}
	switch len(found) {
	case 0:
		return "", fmt.Errorf("issue #%d not in state", n)
	case 1:
		return found[0], nil
	}
	return "", fmt.Errorf("issue #%d is ambiguous (%s); use owner/repo#N", n, strings.Join(found, ", "))
}

// Retry resets a failed issue to resend with the SAME id and payload on the
// next run.
func (o *Orchestrator) Retry(arg string) (string, error) {
	var msg string
	busy, err := o.withLock(func() error {
		st, err := o.Store.Load()
		if err != nil {
			return err
		}
		k, err := ResolveKey(st, arg)
		if err != nil {
			return err
		}
		e := st.Issues[k]
		if e.State != store.Failed {
			return fmt.Errorf("%s is %s; retry applies to failed only", k, e.State)
		}
		if e.Payload == nil {
			e.State, e.Reason = store.Pending, ""
		} else {
			// Dispatching => the next run reconciles by id before resending.
			e.State, e.Reason = store.Dispatching, ""
		}
		e.Attempts, e.UpdatedAt = 0, o.now()
		o.Log.Log(logx.Info, "retry_requested", k, "", map[string]string{"qitem_id": e.QitemID})
		msg = fmt.Sprintf("%s: 다음 run에서 같은 ID %s로 재시도", k, e.QitemID)
		return o.Store.Save(st)
	})
	if busy {
		return "", lock.ErrBusy
	}
	return msg, err
}

// Redispatch creates a NEW row for the same issue on the next run
// (generation+1 → -r{n}). The previous id is kept in prev_qitem_ids.
//
// Allowed only when `rig queue show` confirms the current row finished:
// completed (done/handed-off) or closed (canceled/denied/failed). A failed entry whose row is absent or unknown may
// still have committed, so it must use `retry` (same id) instead.
func (o *Orchestrator) Redispatch(arg string) (string, error) {
	return o.RedispatchCtx(context.Background(), arg)
}

// RedispatchCtx is Redispatch with a context for the show call.
func (o *Orchestrator) RedispatchCtx(ctx context.Context, arg string) (string, error) {
	var msg string
	busy, err := o.withLock(func() error {
		st, err := o.Store.Load()
		if err != nil {
			return err
		}
		k, err := ResolveKey(st, arg)
		if err != nil {
			return err
		}
		e := st.Issues[k]
		if e.State != store.Dispatched && e.State != store.Failed {
			return fmt.Errorf("%s is %s; redispatch applies to dispatched or failed", k, e.State)
		}
		if e.QitemID == "" {
			return fmt.Errorf("%s has no qitem id", k)
		}
		r := o.show(ctx, e.QitemID)
		switch {
		case r.Outcome == rigq.OK && rigq.Finished(r.Row.State):
			// ok: previous row completed (done/handed-off) or closed (canceled/denied/failed)
		case r.Outcome == rigq.OK:
			return fmt.Errorf("%s: row %s is %s (still open); close it in the queue first, then redispatch", k, e.QitemID, r.Row.State)
		case e.State == store.Failed:
			return fmt.Errorf("%s: row %s not confirmed (%s); a lost response may have committed it — use `retry` (same id)", k, e.QitemID, describe(r))
		default:
			return fmt.Errorf("%s: cannot confirm row %s is terminal (%s); not redispatching", k, e.QitemID, describe(r))
		}
		if e.QitemID != "" {
			e.PrevQitemIDs = append(e.PrevQitemIDs, e.QitemID)
		}
		e.Generation++
		// Manual and automatic dispatch must not both act on the same
		// handoff: every handoff existing now is consumed, by comment id.
		// If GitHub cannot be read now, the next poll records it before
		// preparing this round.
		e.Wait = ""
		mark := "다음 run에서 인계 기준점 기록"
		if o.Comments != nil {
			if sig, cerr := o.fetchSignals(ctx, e.Owner, e.Repo, e.Number); cerr == nil {
				o.markAll(e, sig, "redispatch")
				mark = fmt.Sprintf("인계 댓글 %d, 사건 %d까지 소비", e.HandoffSeenID, e.EventSeenID)
			} else {
				o.Log.Log(logx.Warn, "signals_failed", k, cerr.Error(), nil)
			}
		}
		e.State, e.Reason, e.Payload, e.QitemID = store.Pending, "", nil, ""
		e.Attempts, e.LastError, e.QueueState, e.ClosureReason, e.ClosureRequiredAt, e.Overdue = 0, "", "", "", "", false
		e.DispatchedAt, e.UpdatedAt = time.Time{}, o.now()
		next := QitemID(e.Owner, e.Repo, e.Number, e.Generation)
		o.Log.Log(logx.Info, "redispatch_requested", k, "", map[string]string{"next_qitem_id": next})
		msg = fmt.Sprintf("%s: 다음 run에서 이슈가 READY이면 새 ID %s로 배정 (%s)", k, next, mark)
		return o.Store.Save(st)
	})
	if busy {
		return "", lock.ErrBusy
	}
	return msg, err
}
