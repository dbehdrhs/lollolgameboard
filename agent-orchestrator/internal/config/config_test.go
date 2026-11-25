package config

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func write(t *testing.T, s string) string {
	p := filepath.Join(t.TempDir(), "c.json")
	if err := os.WriteFile(p, []byte(s), 0o600); err != nil {
		t.Fatal(err)
	}
	return p
}

const base = `"repos":["acme/board"],"source_session":"orchestrator@lollolfc","assignee_seats":{"dev-gh":"dev-developer@lollolfc"}`

func TestLoadDefaultsAndRelativeDirs(t *testing.T) {
	p := write(t, `{`+base+`,"token_env":"ORCH_GH_TOKEN"}`)
	c, err := Load(p)
	if err != nil {
		t.Fatal(err)
	}
	if c.ReadyLabel != "READY" || c.PriorityLabels["P0"] != "critical" || c.MaxAttempts != 5 || c.StateDir != filepath.Join(filepath.Dir(p), "state") {
		t.Fatalf("%+v", c)
	}
}

func TestRejects(t *testing.T) {
	for name, body := range map[string]string{
		"negative timeout": `{` + base + `,"rig_timeout":"-5s"}`,
		"negative work":    `{` + base + `,"work_timeout":"-1h"}`,
		"backoff order":    `{` + base + `,"backoff_base":"10s","backoff_max":"1s"}`,
		"bad priority":     `{` + base + `,"priority_labels":{"P0":"asap"}}`,
		"token value":      `{` + base + `,"token_env":"ghp_x y"}`,
		"unknown field":    `{` + base + `,"token":"secret"}`,
		"bad repo":         `{"repos":["acme"],"source_session":"s","assignee_seats":{"a":"b"}}`,
		"no source":        `{"repos":["a/b"],"assignee_seats":{"a":"b"}}`,
		"no seats":         `{"repos":["a/b"],"source_session":"s"}`,
	} {
		if _, err := Load(write(t, body)); err == nil {
			t.Errorf("%s: accepted", name)
		} else if strings.Contains(err.Error(), "secret") {
			t.Errorf("%s: error echoes value", name)
		}
	}
}
