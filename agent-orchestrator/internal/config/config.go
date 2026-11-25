// Package config loads and validates the orchestrator JSON configuration.
// The GitHub token is never stored here: only the NAME of the environment
// variable that holds it (token_env).
package config

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// Duration is a time.Duration that unmarshals from a Go duration string ("30s").
type Duration struct{ time.Duration }

func (d *Duration) UnmarshalJSON(b []byte) error {
	var s string
	if err := json.Unmarshal(b, &s); err != nil {
		return fmt.Errorf("duration must be a string like \"30s\": %w", err)
	}
	v, err := time.ParseDuration(s)
	if err != nil {
		return err
	}
	d.Duration = v
	return nil
}

func (d Duration) MarshalJSON() ([]byte, error) { return json.Marshal(d.String()) }

// Config is the on-disk configuration.
type Config struct {
	Repos      []string `json:"repos"`       // "owner/repo"
	GitHubAPI  string   `json:"github_api"`  // default https://api.github.com
	TokenEnv   string   `json:"token_env"`   // env var NAME; value is never persisted
	ReadyLabel string   `json:"ready_label"` // default READY

	// WriteTokenEnv names the env var holding a token with Issues write
	// permission. Empty or unset at runtime => label sync is off; routing and
	// round dispatch still work with the read token.
	WriteTokenEnv string `json:"write_token_env"`
	// InProgressLabel replaces ReadyLabel once the round's seat claims its row
	// (default "progress"). Handoff restores ReadyLabel.
	InProgressLabel string `json:"in_progress_label"`

	// AssigneeSeats maps a GitHub login to an OpenRig seat (session name).
	AssigneeSeats map[string]string `json:"assignee_seats"`
	// RoleLabelSeats maps a role label (e.g. "agent:dev") to an OpenRig seat.
	// At least one of AssigneeSeats / RoleLabelSeats must be set.
	RoleLabelSeats map[string]string `json:"role_label_seats"`
	// PriorityLabels maps an issue label to a queue priority.
	PriorityLabels map[string]string `json:"priority_labels"`

	SourceSession string   `json:"source_session"` // fixed --source for every create
	RigBin        string   `json:"rig_bin"`
	Mission       string   `json:"mission"`
	Tags          []string `json:"tags"`

	StateDir string `json:"state_dir"`
	LogDir   string `json:"log_dir"`

	GitHubTimeout Duration `json:"github_timeout"`
	RigTimeout    Duration `json:"rig_timeout"`
	MaxAttempts   int      `json:"max_attempts"`
	BackoffBase   Duration `json:"backoff_base"`
	BackoffMax    Duration `json:"backoff_max"`
	MaxPages      int      `json:"max_pages"`
	// WorkTimeout: a dispatched row that is not terminal this long after
	// dispatch is flagged "overdue" in status/logs. No new row is created.
	WorkTimeout Duration `json:"work_timeout"`
}

var validPriorities = map[string]bool{"routine": true, "urgent": true, "critical": true}

// Defaults fills unset fields.
func (c *Config) Defaults() {
	if c.GitHubAPI == "" {
		c.GitHubAPI = "https://api.github.com"
	}
	if c.ReadyLabel == "" {
		c.ReadyLabel = "READY"
	}
	if c.InProgressLabel == "" {
		c.InProgressLabel = "progress"
	}
	if c.PriorityLabels == nil {
		c.PriorityLabels = map[string]string{"P0": "critical", "P1": "urgent", "P2": "routine"}
	}
	if c.RigBin == "" {
		c.RigBin = "rig"
	}
	if c.StateDir == "" {
		c.StateDir = "state"
	}
	if c.LogDir == "" {
		c.LogDir = "logs"
	}
	if c.GitHubTimeout.Duration == 0 {
		c.GitHubTimeout.Duration = 20 * time.Second
	}
	if c.RigTimeout.Duration == 0 {
		c.RigTimeout.Duration = 30 * time.Second
	}
	if c.MaxAttempts == 0 {
		c.MaxAttempts = 5
	}
	if c.BackoffBase.Duration == 0 {
		c.BackoffBase.Duration = 2 * time.Second
	}
	if c.BackoffMax.Duration == 0 {
		c.BackoffMax.Duration = time.Minute
	}
	if c.WorkTimeout.Duration == 0 {
		c.WorkTimeout.Duration = 72 * time.Hour
	}
	if c.MaxPages == 0 {
		c.MaxPages = 50
	}
}

// Validate checks required fields and value ranges.
func (c *Config) Validate() error {
	var errs []string
	if len(c.Repos) == 0 {
		errs = append(errs, "repos: at least one owner/repo is required")
	}
	for _, r := range c.Repos {
		if _, _, err := SplitRepo(r); err != nil {
			errs = append(errs, err.Error())
		}
	}
	if c.SourceSession == "" {
		errs = append(errs, "source_session is required (fixed --source keeps --id retries idempotent)")
	}
	if len(c.AssigneeSeats) == 0 && len(c.RoleLabelSeats) == 0 {
		errs = append(errs, "assignee_seats or role_label_seats: at least one mapping is required")
	}
	seenRole := map[string]string{}
	for label, seat := range c.RoleLabelSeats {
		l := strings.ToLower(strings.TrimSpace(label))
		switch {
		case l == "" || strings.TrimSpace(seat) == "":
			errs = append(errs, "role_label_seats: empty label or seat")
		case l == strings.ToLower(strings.TrimSpace(c.ReadyLabel)) || l == "needs-user":
			errs = append(errs, fmt.Sprintf("role_label_seats[%s]: must not be the ready or needs-user label", label))
		case seenRole[l] != "":
			errs = append(errs, fmt.Sprintf("role_label_seats: %q and %q are the same label (case/space-insensitive)", seenRole[l], label))
		}
		if l != "" {
			seenRole[l] = label
		}
		for pl := range c.PriorityLabels {
			if l != "" && strings.EqualFold(strings.TrimSpace(pl), l) {
				errs = append(errs, fmt.Sprintf("role_label_seats[%s]: also a priority label", label))
			}
		}
	}
	for login, seat := range c.AssigneeSeats {
		if strings.TrimSpace(login) == "" || strings.TrimSpace(seat) == "" {
			errs = append(errs, "assignee_seats: empty login or seat")
		}
	}
	for label, p := range c.PriorityLabels {
		if !validPriorities[p] {
			errs = append(errs, fmt.Sprintf("priority_labels[%s]=%q: must be routine|urgent|critical", label, p))
		}
	}
	for name, d := range map[string]Duration{"github_timeout": c.GitHubTimeout, "rig_timeout": c.RigTimeout,
		"backoff_base": c.BackoffBase, "backoff_max": c.BackoffMax, "work_timeout": c.WorkTimeout} {
		if d.Duration < 0 {
			errs = append(errs, name+" must not be negative")
		}
	}
	if c.BackoffMax.Duration < c.BackoffBase.Duration {
		errs = append(errs, "backoff_max must be >= backoff_base")
	}
	if c.MaxAttempts < 1 {
		errs = append(errs, "max_attempts must be >= 1")
	}
	if c.TokenEnv != "" && strings.ContainsAny(c.TokenEnv, " =") {
		errs = append(errs, "token_env must be an environment variable NAME, not a value")
	}
	if c.WriteTokenEnv != "" && strings.ContainsAny(c.WriteTokenEnv, " =") {
		errs = append(errs, "write_token_env must be an environment variable NAME, not a value")
	}
	ip := strings.ToLower(strings.TrimSpace(c.InProgressLabel))
	switch {
	case ip == strings.ToLower(strings.TrimSpace(c.ReadyLabel)) || ip == "needs-user":
		errs = append(errs, "in_progress_label must differ from the ready and needs-user labels")
	case seenRole[ip] != "":
		errs = append(errs, "in_progress_label must not be a role label")
	}
	for pl := range c.PriorityLabels {
		if strings.EqualFold(strings.TrimSpace(pl), ip) {
			errs = append(errs, "in_progress_label must not be a priority label")
		}
	}
	if len(errs) > 0 {
		return errors.New(strings.Join(errs, "; "))
	}
	return nil
}

// SplitRepo splits "owner/repo".
func SplitRepo(r string) (owner, repo string, err error) {
	parts := strings.Split(r, "/")
	if len(parts) != 2 || parts[0] == "" || parts[1] == "" {
		return "", "", fmt.Errorf("repo %q: want owner/repo", r)
	}
	return parts[0], parts[1], nil
}

// Load reads, defaults and validates a config file. Relative state_dir and
// log_dir resolve against the config file's directory.
func Load(path string) (*Config, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	dec := json.NewDecoder(bytes.NewReader(b))
	dec.DisallowUnknownFields()
	var c Config
	if err := dec.Decode(&c); err != nil {
		return nil, fmt.Errorf("parse %s: %w", path, err)
	}
	c.Defaults()
	base := filepath.Dir(path)
	if !filepath.IsAbs(c.StateDir) {
		c.StateDir = filepath.Join(base, c.StateDir)
	}
	if !filepath.IsAbs(c.LogDir) {
		c.LogDir = filepath.Join(base, c.LogDir)
	}
	if err := c.Validate(); err != nil {
		return nil, fmt.Errorf("config %s: %w", path, err)
	}
	return &c, nil
}
