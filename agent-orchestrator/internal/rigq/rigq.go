// Package rigq wraps the OpenRig CLI queue verbs the orchestrator needs:
// `rig queue create --id ... --full --json` and `rig queue show <id> --json`.
// Interface facts are documented in docs/rig-interface.md.
package rigq

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
)

// Runner executes the rig binary. Tests replace it with a fake.
type Runner interface {
	Run(ctx context.Context, args []string, stdin []byte) (stdout, stderr []byte, exitCode int, err error)
}

// ExecRunner runs a real binary. Seat identity variables
// (OPENRIG_SESSION_NAME) are passed through unchanged: the orchestrator never
// disguises a managed seat as an external sender. The core refuses to
// dispatch when that identity differs from source_session (see
// core.CheckSeatIdentity). DropEnv names variables the child must not see,
// e.g. the GitHub token env; the rig CLI has no use for them.
type ExecRunner struct {
	Bin     string
	DropEnv []string
}

// SeatEnvVars are the rig 0.7.7 managed-seat identity variables; the CLI
// uses them as the source in preference to --source.
var SeatEnvVars = []string{"OPENRIG_SESSION_NAME", "RIGGED_SESSION_NAME"}

func (r ExecRunner) Run(ctx context.Context, args []string, stdin []byte) ([]byte, []byte, int, error) {
	cmd := exec.CommandContext(ctx, r.Bin, args...)
	cmd.Env = FilterEnv(os.Environ(), r.DropEnv)
	if stdin != nil {
		cmd.Stdin = bytes.NewReader(stdin)
	}
	var out, errb bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &errb
	err := cmd.Run()
	code := 0
	var ee *exec.ExitError
	if errors.As(err, &ee) {
		code = ee.ExitCode()
		err = nil
	}
	if ctx.Err() != nil {
		return out.Bytes(), errb.Bytes(), -1, ctx.Err()
	}
	return out.Bytes(), errb.Bytes(), code, err
}

// FilterEnv returns env without the named variables.
func FilterEnv(env []string, drop []string) []string {
	out := make([]string, 0, len(env))
outer:
	for _, kv := range env {
		for _, d := range drop {
			if d != "" && strings.HasPrefix(kv, d+"=") {
				continue outer
			}
		}
		out = append(out, kv)
	}
	return out
}

// CreateRequest holds every create field. It is persisted before the first
// send so a retry after a lost response reuses identical fields.
type CreateRequest struct {
	QitemID     string   `json:"qitem_id"`
	Source      string   `json:"source"`
	Destination string   `json:"destination"`
	Priority    string   `json:"priority"`
	Summary     string   `json:"summary"`
	Body        string   `json:"body"`
	Tags        []string `json:"tags,omitempty"`
	Mission     string   `json:"mission,omitempty"`
}

// Args builds the CLI argument list (body goes via stdin).
func (r CreateRequest) Args() []string {
	a := []string{"queue", "create",
		"--id", r.QitemID,
		"--source", r.Source,
		"--destination", r.Destination,
		"--priority", r.Priority,
		"--summary", r.Summary,
		"--body-file", "-",
	}
	if len(r.Tags) > 0 {
		a = append(a, "--tags", strings.Join(r.Tags, ","))
	}
	if r.Mission != "" {
		a = append(a, "--mission", r.Mission)
	}
	return append(a, "--full", "--json")
}

// Row is the subset of a queue row we track.
type Row struct {
	QitemID            string `json:"qitemId"`
	State              string `json:"state"`
	ClosureReason      string `json:"closureReason"`
	DestinationSession string `json:"destinationSession"`
	ClosureRequiredAt  string `json:"closureRequiredAt"`
}

// Terminal reports rig 0.7.7 TERMINAL_QUEUE_STATES (done, handed-off):
// the work was completed or passed on.
func Terminal(state string) bool { return state == "done" || state == "handed-off" }

// Closed reports rig QUEUE_STATES that end the row WITHOUT completion
// (canceled, denied, failed). Nothing more will happen on such a row.
func Closed(state string) bool { return state == "canceled" || state == "denied" || state == "failed" }

// Finished is Terminal or Closed: stop tracking, never overdue, and an
// explicit redispatch may create a new row.
func Finished(state string) bool { return Terminal(state) || Closed(state) }

// Outcome classifies a CLI call.
type Outcome int

const (
	// OK: the daemon answered with a row.
	OK Outcome = iota
	// Unknown: timeout, crash, unreadable output — the create may have committed.
	Unknown
	// Refused: the daemon answered with a structured error.
	Refused
	// NotFound: show answered qitem_not_found.
	NotFound
)

// Result of a create or show.
type Result struct {
	Outcome   Outcome
	Row       Row
	ErrorCode string // daemon error code when Refused/NotFound
	Detail    string // short diagnostic (stderr/stdout snippet)
}

// permanentCodes are refusals that a retry with the same fields cannot fix.
var permanentCodes = map[string]bool{
	"qitem_id_reuse":          true,
	"unknown_destination_rig": true,
	"invalid_state":           true,
}

// Permanent reports whether a refusal should stop retries immediately.
func (r Result) Permanent() bool {
	return r.Outcome == Refused && (permanentCodes[r.ErrorCode] || strings.HasPrefix(r.ErrorCode, "invalid_"))
}

// Client issues queue verbs through a Runner.
type Client struct{ Runner Runner }

// Create sends a create with the request's fixed --id.
func (c Client) Create(ctx context.Context, req CreateRequest) Result {
	out, errb, code, err := c.Runner.Run(ctx, req.Args(), []byte(req.Body))
	return classify(out, errb, code, err)
}

// Show reads a row by id.
func (c Client) Show(ctx context.Context, id string) Result {
	out, errb, code, err := c.Runner.Run(ctx, []string{"queue", "show", id, "--json"}, nil)
	return classify(out, errb, code, err)
}

// Send types one line into a seat's terminal (`rig send <session> <message>`,
// #35 closure notice). It is not a queue verb: success is exit code 0.
func (c Client) Send(ctx context.Context, session, message string) (bool, string) {
	out, errb, code, err := c.Runner.Run(ctx, []string{"send", session, message}, nil)
	if err == nil && code == 0 {
		return true, ""
	}
	d := snippet(errb, out)
	if err != nil {
		d = err.Error() + " " + d
	}
	return false, strings.TrimSpace(d)
}

func classify(out, errb []byte, code int, err error) Result {
	detail := snippet(errb, out)
	if err != nil {
		return Result{Outcome: Unknown, Detail: err.Error() + "; " + detail}
	}
	var probe struct {
		Error   string `json:"error"`
		QitemID string `json:"qitemId"`
	}
	if jerr := json.Unmarshal(bytes.TrimSpace(out), &probe); jerr != nil {
		return Result{Outcome: Unknown, Detail: fmt.Sprintf("exit %d, unparseable output; %s", code, detail)}
	}
	if probe.Error != "" {
		if probe.Error == "qitem_not_found" {
			return Result{Outcome: NotFound, ErrorCode: probe.Error, Detail: detail}
		}
		// exit 2 = daemon 5xx: outcome may be unknown; treat as Unknown so the
		// caller reconciles by id before resending.
		if code >= 2 || strings.Contains(probe.Error, "indeterminate") || strings.Contains(probe.Error, "timeout") {
			return Result{Outcome: Unknown, ErrorCode: probe.Error, Detail: detail}
		}
		return Result{Outcome: Refused, ErrorCode: probe.Error, Detail: detail}
	}
	if code != 0 || probe.QitemID == "" {
		return Result{Outcome: Unknown, Detail: fmt.Sprintf("exit %d without row; %s", code, detail)}
	}
	var row Row
	_ = json.Unmarshal(bytes.TrimSpace(out), &row)
	return Result{Outcome: OK, Row: row}
}

func snippet(parts ...[]byte) string {
	var s []string
	for _, p := range parts {
		t := strings.TrimSpace(string(p))
		if t != "" {
			s = append(s, t)
		}
	}
	j := strings.Join(s, " | ")
	if len(j) > 400 {
		j = j[:400] + "…"
	}
	return j
}
