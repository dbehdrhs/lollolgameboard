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

	FirstSeen    time.Time `json:"first_seen"`
	UpdatedAt    time.Time `json:"updated_at"`
	DispatchedAt time.Time `json:"dispatched_at,omitempty"`
	CheckedAt    time.Time `json:"checked_at,omitempty"`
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
