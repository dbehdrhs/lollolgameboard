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
	if c.InProgressLabel != "progress" || c.WriteTokenEnv != "" {
		t.Fatalf("in-progress defaults: %+v", c)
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
		"empty role seats": `{"repos":["a/b"],"source_session":"s","role_label_seats":{}}`,
		"role empty seat":  `{` + base + `,"role_label_seats":{"agent:dev":" "}}`,
		"role dup fold":    `{` + base + `,"role_label_seats":{"agent:dev":"a@r","Agent:Dev ":"b@r"}}`,
		"role is ready":    `{` + base + `,"role_label_seats":{"ready":"a@r"}}`,
		"role is hold":     `{` + base + `,"role_label_seats":{"needs-user":"a@r"}}`,
		"role is prio":     `{` + base + `,"role_label_seats":{"p1":"a@r"}}`,
		"wtoken value":     `{` + base + `,"write_token_env":"ghp_x y"}`,
		"inprog is ready":  `{` + base + `,"in_progress_label":" ready "}`,
		"inprog is hold":   `{` + base + `,"in_progress_label":"needs-user"}`,
		"inprog is role":   `{` + base + `,"role_label_seats":{"agent:dev":"a@r"},"in_progress_label":"Agent:Dev"}`,
		"inprog is prio":   `{` + base + `,"in_progress_label":"P2"}`,
	} {
		if _, err := Load(write(t, body)); err == nil {
			t.Errorf("%s: accepted", name)
		} else if strings.Contains(err.Error(), "secret") {
			t.Errorf("%s: error echoes value", name)
		}
	}
}

func TestRoleLabelSeatsAloneIsEnough(t *testing.T) {
	c, err := Load(write(t, `{"repos":["a/b"],"source_session":"s","role_label_seats":{"agent:dev":"dev-developer@lollolfc"}}`))
	if err != nil {
		t.Fatal(err)
	}
	if len(c.AssigneeSeats) != 0 || c.RoleLabelSeats["agent:dev"] != "dev-developer@lollolfc" {
		t.Fatalf("%+v", c)
	}
}

func TestExampleConfigLoads(t *testing.T) {
	c, err := Load("../../config.example.json")
	if err != nil {
		t.Fatal(err)
	}
	if c.WriteTokenEnv != "ORCH_GITHUB_WRITE_TOKEN" || c.InProgressLabel != "progress" {
		t.Fatalf("write_token_env=%q in_progress_label=%q", c.WriteTokenEnv, c.InProgressLabel)
	}
	if c.RoleLabelSeats["agent:dev"] != "dev-developer@lollolfc" || c.RoleLabelSeats["agent:reviewer"] != "product-reviewer@lollolfc" || c.RoleLabelSeats["agent:pm"] != "pm-lead@lollolfc" {
		t.Fatalf("role_label_seats=%v", c.RoleLabelSeats)
	}
}
