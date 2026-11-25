package lock

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestExclusiveAndRelease(t *testing.T) {
	dir := t.TempDir()
	if d := os.Getenv("ORCH_LOCK_TEST_DIR"); d != "" { // e.g. a /mnt/c path to probe drvfs
		dir = d
	}
	p := filepath.Join(dir, "x.lock")
	a, err := TryAcquire(p)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := TryAcquire(p); !errors.Is(err, ErrBusy) {
		t.Fatalf("second acquire: %v", err)
	}
	a.Release()
	b, err := TryAcquire(p)
	if err != nil {
		t.Fatalf("after release: %v", err)
	}
	b.Release()
	_ = os.Remove(p)
}
