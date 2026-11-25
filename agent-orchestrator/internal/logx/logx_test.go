package logx

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestRedaction(t *testing.T) {
	r := NewRedactor("s3cr3t-literal")
	in := "Authorization: Bearer abcdefghijklmnop token ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345 github_pat_11ABCDEFGHIJKLMNOPQRSTUV_xyz and s3cr3t-literal"
	out := r.Redact(in)
	for _, bad := range []string{"abcdefghijklmnop", "ghp_ABCDEF", "github_pat_11", "s3cr3t-literal"} {
		if strings.Contains(out, bad) {
			t.Errorf("leak %q in %q", bad, out)
		}
	}
}

func TestLogAndFilter(t *testing.T) {
	dir := t.TempDir()
	l, err := New(dir, NewRedactor("tok-value-123"))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 11, 24, 0, 0, 0, 0, time.UTC)
	l.Now = func() time.Time { return now }
	l.Log(Info, "a", "gh:acme/board#1", "hello tok-value-123", map[string]string{"h": "Authorization: Bearer zzzzzzzzzzzz"})
	now = now.Add(2 * time.Hour)
	l.Log(Error, "b", "gh:acme/board#12", "bad", nil)
	l.Log(Warn, "c", "", "", nil)
	raw, _ := os.ReadFile(filepath.Join(dir, FileName))
	if strings.Contains(string(raw), "tok-value-123") || strings.Contains(string(raw), "zzzzzzzzzzzz") {
		t.Fatal("secret in log file")
	}
	if es, _, _ := Read(dir, Filter{Issue: "1"}); len(es) != 1 || es[0].Event != "a" {
		t.Fatalf("issue filter: %+v", es)
	}
	if es, _, _ := Read(dir, Filter{MinLevel: Warn}); len(es) != 2 {
		t.Fatalf("level filter: %+v", es)
	}
	if es, _, _ := Read(dir, Filter{Since: now.Add(-time.Hour)}); len(es) != 2 {
		t.Fatalf("since filter: %+v", es)
	}
}
