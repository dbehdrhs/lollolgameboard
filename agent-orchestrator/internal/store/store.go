// Package store persists per-issue orchestrator state in one JSON file,
// written atomically (temp file + fsync + rename). A file that exists but
// cannot be parsed is reported as ErrCorrupt and is never overwritten.
package store

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"time"

	"lollolfc.local/agent-orchestrator/internal/rigq"
)

// Issue states.
const (
	Unrouted    = "unrouted"
	Held        = "held" // READY but carries needs-user; re-evaluated each poll
	Pending     = "pending"
	Dispatching = "dispatching"
	Dispatched  = "dispatched"
	Failed      = "failed"
)

// SchemaVersion of the state file.
const SchemaVersion = 1

// FileName inside the state dir.
const FileName = "state.json"

// ErrCorrupt means the state file exists but is unreadable.
var ErrCorrupt = errors.New("state file is corrupt; refusing to run (file left untouched)")

// Entry is the state of one issue, keyed by idempotency key gh:owner/repo#N.
type Entry struct {
	Key        string   `json:"key"`
	Owner      string   `json:"owner"`
	Repo       string   `json:"repo"`
	Number     int      `json:"number"`
	Title      string   `json:"title,omitempty"`
	URL        string   `json:"url,omitempty"`
	State      string   `json:"state"`
	Reason     string   `json:"reason,omitempty"` // why unrouted / failed
	Seat       string   `json:"seat,omitempty"`
	Priority   string   `json:"priority,omitempty"`
	QitemID    string   `json:"qitem_id,omitempty"`
	Generation int      `json:"generation"` // 0 = first dispatch; n => -r{n}
	Attempts   int      `json:"attempts"`
	LastError  string   `json:"last_error,omitempty"`
	Labels     []string `json:"labels,omitempty"`
	Assignees  []string `json:"assignees,omitempty"`

	// Payload is persisted before the first create and reused verbatim on
	// every retry of the same generation.
	Payload *rigq.CreateRequest `json:"payload,omitempty"`

	QueueState    string `json:"queue_state,omitempty"`
	ClosureReason string `json:"closure_reason,omitempty"`
	// Overdue: not terminal after work_timeout, or past the row's own
	// closureRequiredAt. Display/log only; never triggers a new row.
	Overdue           bool     `json:"overdue,omitempty"`
	ClosureRequiredAt string   `json:"closure_required_at,omitempty"`
	PrevQitemIDs      []string `json:"prev_qitem_ids,omitempty"`

	// Rounds lists every dispatch of this issue in order (initial, auto
	// handoff rounds, manual redispatch). The last one is the current round.
	Rounds []Round `json:"rounds,omitempty"`
	// HandoffSeenID: handoff comments with id <= this are consumed.
	HandoffSeenID int64 `json:"handoff_seen_id,omitempty"`
	// HandoffMarked = Generation+1 once HandoffSeenID is final for the
	// current generation (set by id, never by time). 0 = written by an older
	// binary: converted once from the time fields below.
	HandoffMarked int `json:"handoff_marked,omitempty"`
	// BaselineSkipped: a handoff consumed only by the upgrade/redispatch
	// cut-off (shown in status so the operator can redispatch by hand).
	BaselineSkipped int64 `json:"baseline_skipped,omitempty"`
	// HandoffBaselineAt (legacy, migration only): handoff comments created at or before this are
	// consumed. Set once for entries dispatched before round tracking existed.
	HandoffBaselineAt time.Time `json:"handoff_baseline_at,omitempty"`
	// EventSeenID (#24): label events (labeled/unlabeled) with id <= this
	// are consumed. Event ids are their own number space; never compared
	// with comment ids.
	EventSeenID int64 `json:"event_seen_id,omitempty"`
	// EventMarked = Generation+1 once EventSeenID is final for the current
	// generation. 0 = state from before #24: on the first poll of the new
	// binary every event so far is consumed (baseline).
	EventMarked int `json:"event_marked,omitempty"`
	// SignalCut (#24): GitHub server time (created_at) of the newest comment
	// or event seen when the current round was created or the watermarks
	// were set. A signal that becomes visible later but was created at or
	// before this time is consumed. Only GitHub times are compared to it.
	SignalCut time.Time `json:"signal_cut,omitempty"`
	// AnswerFloor (#24): set by the event baseline (first poll of a #24
	// binary for an entry that already had a row). Changes (label events,
	// plain comments) at or before it are consumed. Used as the cut while
	// SignalCut is unset (entries dispatched by older binaries).
	AnswerFloor time.Time `json:"answer_floor,omitempty"`
	// EventCutPending (#24): the first dispatch could not read events; the
	// later event baseline consumes only events created at or before this
	// GitHub time (issue updated_at at that poll).
	EventCutPending time.Time `json:"event_cut_pending,omitempty"`
	// PendingReady (#24 v4/v4.1): a trigger without a role label decision
	// (READY and/or needs-user removal only) seen in the previous poll;
	// the round is made when the next poll sees the same newest trigger.
	PendingReady int64 `json:"pending_ready,omitempty"`
	// Wait explains why a dispatched issue gets no next round yet.
	Wait string `json:"wait,omitempty"`

	// #35 closure notice. ClosedAt/Reason/By describe the current closure
	// (cleared when the issue is seen open+READY again). NotifiedClosedAt is
	// the closed_at already noticed (once per closure); ClosedNoticeID is the
	// PM row of that notice.
	ClosedAt         time.Time `json:"closed_at,omitempty"`
	ClosedReason     string    `json:"closed_reason,omitempty"`
	ClosedBy         string    `json:"closed_by,omitempty"`
	NotifiedClosedAt time.Time `json:"notified_closed_at,omitempty"`
	ClosedNotifiedAt time.Time `json:"closed_notified_at,omitempty"`
	ClosedNoticeID   string    `json:"closed_notice_id,omitempty"`
	// ClosureWatchSince: when closure notices started for this entry (first
	// poll of a #35 build that saw it). Closures before it are recorded as a
	// baseline without a notice, so a deployment does not announce old closures.
	ClosureWatchSince time.Time `json:"closure_watch_since,omitempty"`

	FirstSeen    time.Time `json:"first_seen"`
	UpdatedAt    time.Time `json:"updated_at"`
	DispatchedAt time.Time `json:"dispatched_at,omitempty"`
	CheckedAt    time.Time `json:"checked_at,omitempty"`
}

// Round is one dispatch of an issue to a seat.
type Round struct {
	N          int       `json:"n"`                    // 1-based
	Prev       string    `json:"prev,omitempty"`       // previous round's qitem id
	PrevSeat   string    `json:"prev_seat,omitempty"`  // previous round's seat
	Via        string    `json:"via"`                  // initial | handoff | label | resume | redispatch | legacy
	CommentID  int64     `json:"comment_id,omitempty"` // handoff comment that opened it
	EventID    int64     `json:"event_id,omitempty"`   // label event that opened it (#24)
	SignalAt   time.Time `json:"signal_at,omitempty"`  // GitHub created_at of that comment/event
	To         string    `json:"to,omitempty"`         // role label named by the handoff / label
	Seat       string    `json:"seat"`
	QitemID    string    `json:"qitem_id"`
	At         time.Time `json:"at"`
	QueueState string    `json:"queue_state,omitempty"`
	Started    bool      `json:"started,omitempty"`    // row seen in-progress or later
	LabelSync  string    `json:"label_sync,omitempty"` // "" | done | skipped:<why>
}

// State is the whole file.
type State struct {
	Version int               `json:"version"`
	Issues  map[string]*Entry `json:"issues"`
}

// Store reads and writes the state file.
type Store struct{ Dir string }

// Path returns the state file path.
func (s Store) Path() string { return filepath.Join(s.Dir, FileName) }

// Load returns an empty state if the file does not exist yet.
func (s Store) Load() (*State, error) {
	b, err := os.ReadFile(s.Path())
	if os.IsNotExist(err) {
		return &State{Version: SchemaVersion, Issues: map[string]*Entry{}}, nil
	}
	if err != nil {
		return nil, err
	}
	var st State
	if err := json.Unmarshal(b, &st); err != nil {
		return nil, fmt.Errorf("%w: %s: %v", ErrCorrupt, s.Path(), err)
	}
	if st.Version != SchemaVersion {
		return nil, fmt.Errorf("%w: %s: unsupported version %d", ErrCorrupt, s.Path(), st.Version)
	}
	if st.Issues == nil {
		st.Issues = map[string]*Entry{}
	}
	return &st, nil
}

// Save writes atomically.
func (s Store) Save(st *State) error {
	if err := os.MkdirAll(s.Dir, 0o700); err != nil {
		return err
	}
	st.Version = SchemaVersion
	b, err := json.MarshalIndent(st, "", "  ")
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(s.Dir, ".state-*.tmp")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName) // no-op after a successful rename
	if _, err := tmp.Write(append(b, '\n')); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Chmod(tmpName, 0o600); err != nil {
		return err
	}
	if err := os.Rename(tmpName, s.Path()); err != nil {
		return err
	}
	if d, err := os.Open(s.Dir); err == nil {
		_ = d.Sync()
		d.Close()
	}
	return nil
}

// Sorted returns entries ordered by repo then number.
func (st *State) Sorted() []*Entry {
	out := make([]*Entry, 0, len(st.Issues))
	for _, e := range st.Issues {
		out = append(out, e)
	}
	sort.Slice(out, func(i, j int) bool {
		a, b := out[i], out[j]
		if a.Owner+"/"+a.Repo != b.Owner+"/"+b.Repo {
			return a.Owner+"/"+a.Repo < b.Owner+"/"+b.Repo
		}
		return a.Number < b.Number
	})
	return out
}
