// Package logx writes JSON Lines logs with secret redaction and reads them
// back with filters for the `logs` CLI.
package logx

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
)

// Levels in increasing severity.
const (
	Info  = "info"
	Warn  = "warn"
	Error = "error"
)

var levelRank = map[string]int{Info: 0, Warn: 1, Error: 2}

// Entry is one log line.
type Entry struct {
	Time   time.Time         `json:"time"`
	Level  string            `json:"level"`
	Event  string            `json:"event"`
	Issue  string            `json:"issue,omitempty"` // idempotency key gh:owner/repo#N
	Msg    string            `json:"msg,omitempty"`
	Fields map[string]string `json:"fields,omitempty"`
}

var secretPatterns = []*regexp.Regexp{
	regexp.MustCompile(`(?i)(authorization\s*[:=]\s*)("?)[^\s",]+(\s+[^\s",]+)?`),
	regexp.MustCompile(`(?i)\b(bearer|token)\s+[A-Za-z0-9_\-\.=]{8,}`),
	regexp.MustCompile(`\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}`),
	regexp.MustCompile(`\bgithub_pat_[A-Za-z0-9_]{20,}`),
}

// Redactor removes known secret values and secret-shaped strings.
type Redactor struct{ secrets []string }

// NewRedactor redacts each non-empty literal secret plus generic patterns.
func NewRedactor(secrets ...string) *Redactor {
	r := &Redactor{}
	for _, s := range secrets {
		if len(s) >= 4 {
			r.secrets = append(r.secrets, s)
		}
	}
	return r
}

// Redact returns s with secrets replaced by [REDACTED].
func (r *Redactor) Redact(s string) string {
	if r != nil {
		for _, sec := range r.secrets {
			s = strings.ReplaceAll(s, sec, "[REDACTED]")
		}
	}
	for i, p := range secretPatterns {
		if i == 0 {
			s = p.ReplaceAllString(s, "${1}${2}[REDACTED]")
			continue
		}
		s = p.ReplaceAllString(s, "[REDACTED]")
	}
	return s
}

// Logger appends redacted entries to dir/orchestrator.jsonl and optionally
// mirrors a short line to Echo (stderr in the CLI).
type Logger struct {
	mu   sync.Mutex
	path string
	red  *Redactor
	Echo io.Writer
	Now  func() time.Time
}

// FileName is the log file name inside the log dir.
const FileName = "orchestrator.jsonl"

// New creates the log dir if needed.
func New(dir string, red *Redactor) (*Logger, error) {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	return &Logger{path: filepath.Join(dir, FileName), red: red, Now: time.Now}, nil
}

// Log writes one entry. Errors writing the log are reported to Echo only.
func (l *Logger) Log(level, event, issue, msg string, fields map[string]string) {
	if l == nil {
		return
	}
	e := Entry{Time: l.Now().UTC(), Level: level, Event: event, Issue: issue, Msg: l.red.Redact(msg)}
	if len(fields) > 0 {
		e.Fields = make(map[string]string, len(fields))
		for k, v := range fields {
			e.Fields[k] = l.red.Redact(v)
		}
	}
	b, _ := json.Marshal(e)
	l.mu.Lock()
	defer l.mu.Unlock()
	f, err := os.OpenFile(l.path, os.O_WRONLY|os.O_APPEND|os.O_CREATE, 0o600)
	if err == nil {
		_, err = f.Write(append(b, '\n'))
		f.Close()
	}
	if l.Echo != nil {
		line := fmt.Sprintf("%s %-5s %s", e.Time.Format(time.RFC3339), level, event)
		if issue != "" {
			line += " " + issue
		}
		if e.Msg != "" {
			line += " " + e.Msg
		}
		if err != nil {
			line += " (log write failed: " + err.Error() + ")"
		}
		fmt.Fprintln(l.Echo, line)
	}
}

// Filter selects entries for the logs CLI.
type Filter struct {
	Issue    string // matches full key or trailing "#N" / "N"
	Since    time.Time
	MinLevel string
}

func (f Filter) match(e Entry) bool {
	if !f.Since.IsZero() && e.Time.Before(f.Since) {
		return false
	}
	if f.MinLevel != "" && levelRank[e.Level] < levelRank[f.MinLevel] {
		return false
	}
	if f.Issue != "" {
		if e.Issue == "" {
			return false
		}
		want := f.Issue
		if e.Issue != want && !strings.HasSuffix(e.Issue, "#"+strings.TrimPrefix(want, "#")) {
			return false
		}
	}
	return true
}

// ValidLevel reports whether s is a known level.
func ValidLevel(s string) bool { _, ok := levelRank[s]; return ok }

// Read returns matching entries in time order. Unparseable lines are skipped
// and counted.
func Read(dir string, f Filter) ([]Entry, int, error) {
	file, err := os.Open(filepath.Join(dir, FileName))
	if os.IsNotExist(err) {
		return nil, 0, nil
	}
	if err != nil {
		return nil, 0, err
	}
	defer file.Close()
	var out []Entry
	bad := 0
	sc := bufio.NewScanner(file)
	sc.Buffer(make([]byte, 64*1024), 4*1024*1024)
	for sc.Scan() {
		var e Entry
		if json.Unmarshal(sc.Bytes(), &e) != nil {
			bad++
			continue
		}
		if f.match(e) {
			out = append(out, e)
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].Time.Before(out[j].Time) })
	return out, bad, sc.Err()
}
