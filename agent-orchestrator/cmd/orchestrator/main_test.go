package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// TestMain doubles as a fake `rig` executable when FAKE_RIG_DIR is set, so
// the CLI is exercised end to end through os/exec (real argv, stdin, exit
// codes, environment). Rows are files in FAKE_RIG_DIR; create uses O_EXCL
// and returns the existing row for a same-id retry, like rig 0.7.7.
func TestMain(m *testing.M) {
	if dir := os.Getenv("FAKE_RIG_DIR"); dir != "" {
		os.Exit(fakeRig(dir, os.Args[1:]))
	}
	os.Exit(m.Run())
}

func fakeRig(dir string, args []string) int {
	logArgs, _ := os.OpenFile(filepath.Join(dir, "calls.log"), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	fmt.Fprintf(logArgs, "%s token_env_present=%v seat=%s\n", strings.Join(args, " "), os.Getenv("ORCH_TEST_TOKEN") != "", os.Getenv("OPENRIG_SESSION_NAME"))
	logArgs.Close()
	flags := map[string]string{}
	for i := 2; i < len(args); i++ {
		if strings.HasPrefix(args[i], "--") && i+1 < len(args) && !strings.HasPrefix(args[i+1], "--") {
			flags[args[i][2:]] = args[i+1]
			i++
		}
	}
	switch args[1] {
	case "create":
		id := flags["id"]
		body, _ := readAll(os.Stdin)
		row, _ := json.Marshal(map[string]any{"qitemId": id, "state": "pending", "destinationSession": flags["destination"], "sourceSession": flags["source"], "body": body})
		f, err := os.OpenFile(filepath.Join(dir, id+".json"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		if err != nil {
			b, _ := os.ReadFile(filepath.Join(dir, id+".json"))
			fmt.Println(string(b))
			return 0
		}
		f.Write(row)
		f.Close()
		fmt.Println(string(row))
		return 0
	case "show":
		b, err := os.ReadFile(filepath.Join(dir, args[2]+".json"))
		if err != nil {
			fmt.Println(`{"error":"qitem_not_found","hint":"x"}`)
			return 1
		}
		fmt.Println(string(b))
		return 0
	}
	return 1
}

func readAll(f *os.File) (string, error) {
	var b bytes.Buffer
	_, err := b.ReadFrom(f)
	return b.String(), err
}

const token = "ghp_" + "E2ETOKEN0123456789abcdefABCDEF" // split so secret scanners do not flag this fake test token

func setup(t *testing.T) (cfgPath, rigDir string, gh *httptest.Server) {
	t.Helper()
	dir := t.TempDir()
	rigDir = filepath.Join(dir, "rig")
	_ = os.MkdirAll(rigDir, 0o700)
	// The test binary itself is the fake rig: the child sees FAKE_RIG_DIR
	// (inherited env) and TestMain dispatches to fakeRig.
	script, _ := os.Executable()
	t.Setenv("FAKE_RIG_DIR", rigDir)
	gh = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+token {
			w.WriteHeader(401)
			return
		}
		fmt.Fprint(w, `[{"number":5,"title":"작전판 색","body":"완료 기준","html_url":"https://github.com/acme/board/issues/5","labels":[{"name":"READY"},{"name":"P1"}],"assignees":[{"login":"dev-gh"}]},
		{"number":6,"title":"no owner","labels":[{"name":"READY"}],"assignees":[]}]`)
	}))
	t.Cleanup(gh.Close)
	cfg := map[string]any{
		"repos": []string{"acme/board"}, "github_api": gh.URL, "token_env": "ORCH_TEST_TOKEN",
		"assignee_seats": map[string]string{"dev-gh": "dev-developer@lollolfc"},
		"source_session": "orchestrator@lollolfc", "rig_bin": script,
		"backoff_base": "1ms", "backoff_max": "2ms",
	}
	b, _ := json.Marshal(cfg)
	cfgPath = filepath.Join(dir, "config.json")
	os.WriteFile(cfgPath, b, 0o600)
	t.Setenv("ORCH_TEST_TOKEN", token)
	t.Setenv("OPENRIG_SESSION_NAME", "")
	t.Setenv("RIGGED_SESSION_NAME", "")
	return cfgPath, rigDir, gh
}

func cli(t *testing.T, args ...string) (int, string, string) {
	var out, errb bytes.Buffer
	code := run(args, &out, &errb)
	return code, out.String(), errb.String()
}

func TestEndToEndRunStatusLogsAndNoTokenLeak(t *testing.T) {
	cfg, rigDir, _ := setup(t)
	if code, out, errs := cli(t, "-config", cfg, "run", "--dry-run"); code != 0 || !strings.Contains(out, "dispatch") || !strings.Contains(out, "no role label or assignee") {
		t.Fatalf("dry-run %d\n%s\n%s", code, out, errs)
	}
	if _, err := os.Stat(filepath.Join(rigDir, "calls.log")); err == nil {
		t.Fatal("dry-run called rig")
	}
	for i := 0; i < 2; i++ {
		if code, out, errs := cli(t, "-config", cfg, "run", "--once"); code != 0 {
			t.Fatalf("run %d\n%s\n%s", code, out, errs)
		}
	}
	rows, _ := filepath.Glob(filepath.Join(rigDir, "qitem-gh-*.json"))
	if len(rows) != 1 {
		t.Fatalf("rows=%v", rows)
	}
	calls, _ := os.ReadFile(filepath.Join(rigDir, "calls.log"))
	if strings.Count(string(calls), "queue create") != 1 || strings.Contains(string(calls), "token_env_present=true") {
		t.Fatalf("calls:\n%s", calls)
	}
	code, out, _ := cli(t, "-config", cfg, "status")
	if code != 0 || !strings.Contains(out, "dispatched") || !strings.Contains(out, "unrouted") || !strings.Contains(out, "urgent") {
		t.Fatalf("status:\n%s", out)
	}
	code, out, _ = cli(t, "-config", cfg, "logs", "--issue", "5")
	if code != 0 || !strings.Contains(out, "dispatched") {
		t.Fatalf("logs:\n%s", out)
	}
	if code, _, errs := cli(t, "-config", cfg, "redispatch", "5"); code == 0 {
		t.Fatalf("redispatch of active row allowed: %s", errs)
	}
	// No token anywhere on disk the orchestrator writes.
	base := filepath.Dir(cfg)
	filepath.Walk(base, func(p string, info os.FileInfo, err error) error {
		if err == nil && !info.IsDir() && !strings.HasSuffix(p, "config.json") {
			b, _ := os.ReadFile(p)
			if bytes.Contains(b, []byte(token)) {
				t.Errorf("token found in %s", p)
			}
		}
		return nil
	})
}

func TestManagedSeatMismatchRefused(t *testing.T) {
	cfg, rigDir, _ := setup(t)
	t.Setenv("OPENRIG_SESSION_NAME", "dev-developer@lollolfc")
	code, _, errs := cli(t, "-config", cfg, "run", "--once")
	if code != 4 || !strings.Contains(errs, "seat identity mismatch") {
		t.Fatalf("code=%d %s", code, errs)
	}
	if _, err := os.Stat(filepath.Join(rigDir, "calls.log")); err == nil {
		t.Fatal("rig called")
	}
}

func TestCorruptStateExitCode(t *testing.T) {
	cfg, _, _ := setup(t)
	sd := filepath.Join(filepath.Dir(cfg), "state")
	os.MkdirAll(sd, 0o700)
	os.WriteFile(filepath.Join(sd, "state.json"), []byte("{oops"), 0o600)
	if code, _, _ := cli(t, "-config", cfg, "run", "--once"); code != 4 {
		t.Fatalf("code=%d", code)
	}
	if code, _, _ := cli(t, "-config", cfg, "status"); code != 4 {
		t.Fatalf("status code=%d", code)
	}
	b, _ := os.ReadFile(filepath.Join(sd, "state.json"))
	if string(b) != "{oops" {
		t.Fatal("corrupt state overwritten")
	}
}

func TestGitHubErrorTokenRedactedInLogs(t *testing.T) {
	cfg, _, _ := setup(t)
	t.Setenv("ORCH_TEST_TOKEN", "wrong-"+token) // server answers 401
	code, _, errs := cli(t, "-config", cfg, "run", "--once")
	if code == 0 {
		t.Fatal("expected failure")
	}
	if strings.Contains(errs, token) {
		t.Fatal("token on stderr")
	}
	b, _ := os.ReadFile(filepath.Join(filepath.Dir(cfg), "logs", "orchestrator.jsonl"))
	if bytes.Contains(b, []byte(token)) || !bytes.Contains(b, []byte("github_list_failed")) {
		t.Fatalf("log:\n%s", b)
	}
}

func TestIntervalValidation(t *testing.T) {
	cfg, _, _ := setup(t)
	if code, _, _ := cli(t, "-config", cfg, "run", "--interval", "1s"); code != 2 {
		t.Fatal("short interval accepted")
	}
	if code, _, _ := cli(t, "-config", cfg, "run", "--once", "--interval", "5m"); code != 2 {
		t.Fatal("--once with --interval accepted")
	}
}
