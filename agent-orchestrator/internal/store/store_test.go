package store

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestRoundTripAtomicNoTempLeft(t *testing.T) {
	s := Store{Dir: t.TempDir()}
	st, err := s.Load()
	if err != nil || len(st.Issues) != 0 {
		t.Fatal(err)
	}
	st.Issues["k"] = &Entry{Key: "k", State: Pending}
	if err := s.Save(st); err != nil {
		t.Fatal(err)
	}
	got, err := s.Load()
	if err != nil || got.Issues["k"].State != Pending {
		t.Fatal(err)
	}
	files, _ := filepath.Glob(filepath.Join(s.Dir, ".state-*"))
	if len(files) != 0 {
		t.Fatalf("temp files left: %v", files)
	}
	// drvfs (/mnt/c without metadata) ignores chmod; assert only where honored.
	probe := filepath.Join(s.Dir, "probe")
	_ = os.WriteFile(probe, nil, 0o600)
	if pi, _ := os.Stat(probe); pi.Mode().Perm() == 0o600 {
		if fi, _ := os.Stat(s.Path()); fi.Mode().Perm() != 0o600 {
			t.Fatalf("perm %v", fi.Mode())
		}
	} else {
		t.Log("filesystem ignores permissions; perm check skipped")
	}
}

func TestCorruptDetected(t *testing.T) {
	s := Store{Dir: t.TempDir()}
	for _, body := range []string{"", "{", `{"version":99,"issues":{}}`, "null x"} {
		_ = os.WriteFile(s.Path(), []byte(body), 0o600)
		if _, err := s.Load(); !errors.Is(err, ErrCorrupt) {
			t.Errorf("%q: err=%v", body, err)
		}
	}
}
